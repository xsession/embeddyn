// An FPGA design next to a microcontroller: its SPI pins hang on the controller this peripheral is registered
// at, its other pins are reachable as GPIO lines and through a window on the system bus.
//
// The design is a native library with the pin interface of the FPGA emulation runner (fpga_create, fpga_advance,
// fpga_drive, fpga_outputs). Input lanes 0, 1 and 2 are SCLK, MOSI and chip select (active low); output lane 0
// is MISO. A controller that does not tell the end of a frame needs its chip select pin wired to input lane 2. Every byte the controller sends is clocked into the design bit by bit, at SpiHz, in the design's own
// time, which may run a few bit times ahead of the machine's virtual time and waits for it afterwards.
//
// A design with a serial port has its RX on input lane 31 and its TX on output lane 31: with a baud rate the
// peripheral is a UART too, and what a terminal sends is put on RX bit by bit. An FPGA without SPI sits on the
// system bus alone.
//
// Bus window (not hardware; for the bench):
//   0x000 + 4 k   output lane k, 0 or 1 (read)
//   0x100 + 4 k   input lane k, 0 or 1 (read, write)
//   0x200         all output lanes        0x204  all input lanes        0x208  SPI frames so far
//
// A library with fpga_debug can be debugged (FpgaDebug.cs, debug.h): when the debugger holds the design at a clock edge,
// the emulation waits there too, and no virtual time passes.
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using Antmicro.Migrant;
using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.SPI;
using Antmicro.Renode.Peripherals.Timers;
using Antmicro.Renode.Peripherals.UART;
using Antmicro.Renode.Time;

namespace Antmicro.Renode.Peripherals.SPI
{
    public sealed class FpgaSpiBridge : ISPIPeripheral, IDoubleWordPeripheral, IKnownSize, INumberedGPIOOutput,
        IGPIOReceiver, IUART, IDisposable
    {
        public FpgaSpiBridge(IMachine machine, int mode = 0, uint spiHz = 1000000, uint pollHz = 1000, uint baudRate = 0)
        {
            if(mode < 0 || mode > 3 || spiHz == 0 || pollHz == 0)
            {
                throw new ConstructionException("mode is 0 to 3; spiHz and pollHz are above zero.");
            }
            this.machine = machine;
            this.mode = mode;
            BaudRate = baudRate;
            if(baudRate != 0)
            {
                inputs |= 1u << SerialLane;
            }
            half = Math.Max(1, 500000000UL / spiHz);
            var lines = new Dictionary<int, IGPIO>();
            for(var i = 0; i < Lanes; i++)
            {
                lines[i] = new GPIO();
            }
            Connections = new ReadOnlyDictionary<int, IGPIO>(lines);
            poll = new LimitTimer(machine.ClockSource, pollHz, this, "poll", 1, Direction.Ascending, false,
                WorkMode.Periodic, true, true);
            poll.LimitReached += () => { lock(gate) { if(model != IntPtr.Zero) { Synchronize(); } } };
        }

        public void Load(string path, uint clockHz)
        {
            lock(gate)
            {
                if(library != IntPtr.Zero)
                {
                    throw new RecoverableException("Unload the current FPGA model first.");
                }
                try
                {
                    library = NativeLibrary.Load(path);
                    if(Export<Abi>("fpga_abi")() != 1)
                    {
                        throw new InvalidOperationException("unsupported pin interface");
                    }
                    create = Export<Create>("fpga_create");
                    destroy = Export<Destroy>("fpga_destroy");
                    advance = Export<Advance>("fpga_advance");
                    drive = Export<DrivePins>("fpga_drive");
                    read = Export<ReadPins>("fpga_outputs");
                    ask = NativeLibrary.TryGetExport(library, "fpga_debug", out _) ? Export<Ask>("fpga_debug") : null;
                    hz = clockHz;
                    Restart();
                }
                catch(Exception e)
                {
                    Unload();
                    throw new RecoverableException("Could not load the FPGA model: " + e.Message);
                }
            }
            poll.Enabled = true;
        }

        public void Unload()
        {
            lock(gate)
            {
                CloseTrace();
                if(model != IntPtr.Zero)
                {
                    destroy(model);
                    model = IntPtr.Zero;
                }
                if(library != IntPtr.Zero)
                {
                    NativeLibrary.Free(library);
                    library = IntPtr.Zero;
                }
                Monitor.PulseAll(gate);
            }
        }

        public void Dispose() { Unload(); }

        // One line of the debugger (debug.h) and its answer, from any thread.
        public string DebugAsk(string line)
        {
            Interlocked.Increment(ref asking);
            lock(gate)
            {
                Interlocked.Decrement(ref asking);
                if(model == IntPtr.Zero || ask == null)
                {
                    return "{\"error\": \"this FPGA model was not built for debugging\"}";
                }
                var answer = Marshal.PtrToStringUTF8(ask(model, line));
                Monitor.PulseAll(gate);
                return answer;
            }
        }

        public void Reset()
        {
            lock(gate)
            {
                if(library != IntPtr.Zero)
                {
                    Restart();
                }
            }
        }

        // Names for the wave file: "sclk,mosi,cs_n,btn0" and "miso,led0,led1".
        public void NamePins(string inputs, string outputs)
        {
            inputNames = inputs.Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries);
            outputNames = outputs.Split(new[] { ',' }, StringSplitOptions.RemoveEmptyEntries);
        }

        // Write every pin change to a VCD file, with the design's time in nanoseconds.
        public void Trace(string path)
        {
            lock(gate)
            {
                CloseTrace();
                trace = new StreamWriter(path, false, new UTF8Encoding(false));
                trace.WriteLine("$timescale 1ns $end");
                trace.WriteLine("$scope module fpga $end");
                for(var i = 0; i < inputNames.Length && i < Lanes; i++)
                {
                    trace.WriteLine("$var wire 1 {0} {1} $end", Code(i), inputNames[i]);
                }
                for(var i = 0; i < outputNames.Length && i < Lanes; i++)
                {
                    trace.WriteLine("$var wire 1 {0} {1} $end", Code(Lanes + i), outputNames[i]);
                }
                trace.WriteLine("$upscope $end");
                trace.WriteLine("$enddefinitions $end");
                tracedIn = ~inputs;
                tracedOut = ~outputs;
                Record();
            }
        }

        public void StopTrace()
        {
            lock(gate)
            {
                CloseTrace();
            }
        }

        public byte Transmit(byte data)
        {
            lock(gate)
            {
                if(model == IntPtr.Zero)
                {
                    return 0xFF;
                }
                Synchronize();
                var idle = (mode & 2) != 0;
                if(!selected)
                {
                    Set(Sclk, idle);
                    Set(ChipSelect, false);
                    Step(half);
                    selected = true;
                }
                var result = 0;
                for(var bit = 7; bit >= 0; bit--)
                {
                    var level = ((data >> bit) & 1) != 0;
                    if((mode & 1) == 0)
                    {
                        Set(Mosi, level);
                        Step(half);
                        result = (result << 1) | (int)(outputs & 1);    // sampled at the leading edge
                        Set(Sclk, !idle);
                        Step(half);
                        Set(Sclk, idle);
                    }
                    else
                    {
                        Set(Sclk, !idle);
                        Set(Mosi, level);
                        Step(half);
                        result = (result << 1) | (int)(outputs & 1);    // sampled at the trailing edge
                        Set(Sclk, idle);
                        Step(half);
                    }
                }
                Publish();
                return (byte)result;
            }
        }

        public void FinishTransmission()
        {
            lock(gate)
            {
                if(model == IntPtr.Zero || !selected)
                {
                    return;
                }
                Step(half);
                Set(ChipSelect, true);
                Step(half);
                selected = false;
                Frames++;
                Publish();
            }
        }

        public void OnGPIO(int number, bool value)
        {
            if(number < 0 || number >= Lanes)
            {
                this.Log(LogLevel.Warning, "No input lane {0}.", number);
                return;
            }
            lock(gate)
            {
                if(model == IntPtr.Zero)
                {
                    inputs = value ? inputs | (1u << number) : inputs & ~(1u << number);
                    return;
                }
                Synchronize();
                if(number == ChipSelect && value && selected)
                {
                    FinishTransmission();                           // a pin of the microcontroller selects it: the frame ends here
                    return;
                }
                Set(number, value);
                if(number == ChipSelect)
                {
                    Step(half);
                    selected = !value;
                }
                Publish();
            }
        }

        public uint ReadDoubleWord(long offset)
        {
            lock(gate)
            {
                if(model != IntPtr.Zero)
                {
                    Synchronize();
                }
                if(offset >= 0 && offset < 4 * Lanes)
                {
                    return (outputs >> (int)(offset / 4)) & 1;
                }
                if(offset >= 0x100 && offset < 0x100 + 4 * Lanes)
                {
                    return (inputs >> (int)((offset - 0x100) / 4)) & 1;
                }
                switch(offset)
                {
                case 0x200:
                    return outputs;
                case 0x204:
                    return inputs;
                case 0x208:
                    return Frames;
                default:
                    return 0;
                }
            }
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            if(offset >= 0x100 && offset < 0x100 + 4 * Lanes)
            {
                OnGPIO((int)((offset - 0x100) / 4), (value & 1) != 0);
            }
        }

        // The serial port: a byte for the design waits here until the line is free.
        public void WriteChar(byte value)
        {
            if(BaudRate == 0)
            {
                this.Log(LogLevel.Warning, "This design has no serial port.");
                return;
            }
            toSend.Enqueue(value);
        }

        [field: Transient]
        public event Action<byte> CharReceived;

        public uint BaudRate { get; }
        public Bits StopBits => Bits.One;
        public Parity ParityBit => Parity.None;

        public long Size => 0x400;
        public IReadOnlyDictionary<int, IGPIO> Connections { get; }
        public uint Frames { get; private set; }
        public uint Outputs { get { lock(gate) { return outputs; } } }
        public uint Inputs { get { lock(gate) { return inputs; } } }

        private void Restart()
        {
            var fresh = create(hz, 0);
            if(fresh == IntPtr.Zero)
            {
                throw new RecoverableException("Could not create an FPGA instance for this clock.");
            }
            if(model != IntPtr.Zero)
            {
                destroy(model);
            }
            model = fresh;
            epoch = Now;
            time = 0;
            selected = false;
            Frames = 0;
            inputs = (inputs & ~7u) | (1u << ChipSelect) | ((mode & 2) != 0 ? 1u << Sclk : 0);
            ticks = 0;
            sendBits = receiveBits = 0;
            if(BaudRate != 0)
            {
                inputs |= 1u << SerialLane;
            }
            drive(model, inputs);
            outputs = (uint)read(model);
            Publish();
        }

        private void Synchronize()
        {
            var now = Now;
            var elapsed = now > epoch ? now - epoch : 0;
            if(elapsed > time)
            {
                Run(elapsed);
                Publish();
            }
        }

        private void Step(ulong ns)
        {
            Run(time + ns);
        }

        private void Run(ulong target)
        {
            while(BaudRate != 0)
            {
                var tick = (ulong)((UInt128)(ticks + 1) * 1000000000 / (4 * BaudRate));
                if(tick > target)
                {
                    break;
                }
                Until(tick);
                ticks++;
                Serial();
            }
            if(target > time)
            {
                Until(target);
            }
        }

        private void Until(ulong target)
        {
            time = target;
            if(model == IntPtr.Zero)
            {
                return;
            }
            while(advance(model, target) == Held)
            {
                Monitor.Wait(gate);                                         // until the debugger lets it go on
                if(model == IntPtr.Zero)
                {
                    return;
                }
            }
            if(Volatile.Read(ref asking) > 0)
            {
                Monitor.Wait(gate, 2);                                      // a debugger that asks while the design runs comes in here
                if(model == IntPtr.Zero)
                {
                    return;
                }
            }
            outputs = (uint)read(model);
            Record();
        }

        // Four times in each bit of the serial line.
        private void Serial()
        {
            if(sendBits == 0 && toSend.TryDequeue(out var next))
            {
                sendShift = 1u << 9 | (uint)next << 1;
                sendBits = 4 * 10;
            }
            if(sendBits > 0)
            {
                if(sendBits-- % 4 == 0)
                {
                    Set(SerialLane, (sendShift & 1) != 0);
                    sendShift >>= 1;
                }
            }
            var level = (outputs >> SerialLane & 1) != 0;
            if(receiveBits == 0)
            {
                if(!level)
                {
                    receiveBits = 1;
                }
                return;
            }
            receiveBits++;                                                  // 2: the middle of the start bit
            if(receiveBits % 4 != 2)
            {
                return;
            }
            var bit = receiveBits / 4;
            if(bit == 0 && level)
            {
                receiveBits = 0;                                            // a spike, not a start bit
            }
            else if(bit >= 1 && bit <= 8)
            {
                received = (byte)(received >> 1 | (level ? 0x80 : 0));
            }
            else if(bit == 9)
            {
                receiveBits = 0;
                if(level)
                {
                    CharReceived?.Invoke(received);
                }
                else
                {
                    this.Log(LogLevel.Warning, "The design sent a byte without a stop bit.");
                }
            }
        }

        private void Set(int lane, bool level)
        {
            var next = level ? inputs | (1u << lane) : inputs & ~(1u << lane);
            if(next == inputs)
            {
                return;
            }
            inputs = next;
            if(model == IntPtr.Zero)
            {
                return;
            }
            drive(model, inputs);
            outputs = (uint)read(model);
            Record();
        }

        private void Publish()
        {
            var changed = outputs ^ published;
            published = outputs;
            for(var i = 0; changed != 0; i++, changed >>= 1)
            {
                if((changed & 1) != 0)
                {
                    Connections[i].Set(((outputs >> i) & 1) != 0);
                }
            }
        }

        private void Record()
        {
            if(trace == null || (inputs == tracedIn && outputs == tracedOut))
            {
                return;
            }
            trace.WriteLine("#{0}", time);
            for(var i = 0; i < inputNames.Length && i < Lanes; i++)
            {
                if((((inputs ^ tracedIn) >> i) & 1) != 0)
                {
                    trace.WriteLine("{0}{1}", (inputs >> i) & 1, Code(i));
                }
            }
            for(var i = 0; i < outputNames.Length && i < Lanes; i++)
            {
                if((((outputs ^ tracedOut) >> i) & 1) != 0)
                {
                    trace.WriteLine("{0}{1}", (outputs >> i) & 1, Code(Lanes + i));
                }
            }
            tracedIn = inputs;
            tracedOut = outputs;
        }

        private void CloseTrace()
        {
            if(trace != null)
            {
                trace.WriteLine("#{0}", time);
                trace.Dispose();
                trace = null;
            }
        }

        private static string Code(int index)
        {
            return ((char)('!' + index)).ToString();
        }

        private ulong Now => machine.ElapsedVirtualTime.TimeElapsed.TotalNanoseconds;

        private T Export<T>(string name) where T : Delegate =>
            Marshal.GetDelegateForFunctionPointer<T>(NativeLibrary.GetExport(library, name));

        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate uint Abi();
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate IntPtr Create(uint a, uint b);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate void Destroy(IntPtr instance);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate uint Advance(IntPtr instance, ulong ns);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate void DrivePins(IntPtr instance, uint value);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate ulong ReadPins(IntPtr instance);

        [UnmanagedFunctionPointer(CallingConvention.Cdecl)]
        private delegate IntPtr Ask(IntPtr instance, [MarshalAs(UnmanagedType.LPUTF8Str)] string line);

        private const uint Held = 2;
        private const int Lanes = 32;
        private const int Sclk = 0, Mosi = 1, ChipSelect = 2, SerialLane = 31;
        private readonly object gate = new object();
        private readonly IMachine machine;
        private readonly LimitTimer poll;
        private readonly int mode;
        private readonly ulong half;
        private uint hz, inputs, outputs, published, tracedIn, tracedOut;
        private ulong epoch, time, ticks;
        private uint sendShift;
        private int sendBits, receiveBits, asking;
        private byte received;
        private readonly ConcurrentQueue<byte> toSend = new ConcurrentQueue<byte>();
        private bool selected;
        private string[] inputNames = new string[0], outputNames = new string[0];
        [Transient] private StreamWriter trace;
        [Transient] private IntPtr library, model;
        [Transient] private Create create;
        [Transient] private Destroy destroy;
        [Transient] private Advance advance;
        [Transient] private DrivePins drive;
        [Transient] private ReadPins read;
        [Transient] private Ask ask;
    }
}
