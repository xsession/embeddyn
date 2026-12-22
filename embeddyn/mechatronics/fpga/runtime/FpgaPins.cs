// An FPGA image (interface 2, see pins.cpp) on a board: its pins go by their names, any number of them.
//
// The design has its own time. It follows the machine's virtual time times Speed: 1 is the real clock, 0 stops it,
// 0.01 runs the FPGA's clocks at a hundredth (everything it does then takes a hundred times longer, seen from the
// microcontroller). A large design runs far slower than its clock, so Speed is what keeps long runs affordable.
// SPI frames are always clocked in completely, bit by bit and at the real ratio of SPI clock to FPGA clock; the
// design's time is then ahead for the length of the transfer and waits. What its outputs do meanwhile is delivered
// when the machine gets there.
//
// Bus window (not hardware; for the bench): 0x0 SPI transfers so far, 0x4 to 0x10 the output pins (read only).
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using Antmicro.Migrant;
using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.Timers;
using Antmicro.Renode.Time;

namespace Antmicro.Renode.Peripherals.Miscellaneous
{
    public class FpgaPins : IDoubleWordPeripheral, IKnownSize, IDisposable
    {
        public FpgaPins(IMachine machine, uint pollHz = 500000)
        {
            this.machine = machine;
            poll = new LimitTimer(machine.ClockSource, pollHz, this, "poll", 1, Direction.Ascending, false,
                WorkMode.Periodic, true, true);
            poll.LimitReached += () => { lock(gate) { Synchronize(); } };
        }

        public void Load(string path)
        {
            lock(gate)
            {
                Unload();
                try
                {
                    library = NativeLibrary.Load(path);
                    if(Export<Number>("fpga_abi")() != 2)
                    {
                        throw new InvalidOperationException("unsupported pin interface");
                    }
                    create = Export<Create>("fpga_create");
                    destroy = Export<Destroy>("fpga_destroy");
                    run = Export<RunTo>("fpga_run");
                    timeOf = Export<TimeOf>("fpga_time");
                    drive = Export<DrivePin>("fpga_drive");
                    read = Export<ReadPins>("fpga_outputs");
                    inputs = Marshal.PtrToStringAnsi(Export<Names>("fpga_input_names")()).Split(' ');
                    outputs = Marshal.PtrToStringAnsi(Export<Names>("fpga_output_names")()).Split(' ');
                    levels = new bool[inputs.Length];
                    Restart();
                }
                catch(Exception e)
                {
                    Unload();
                    throw new RecoverableException("Could not load the FPGA model: " + e.Message);
                }
            }
        }

        public void Unload()
        {
            lock(gate)
            {
                StopTrace();
                poll.Enabled = false;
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
            }
        }

        public void Dispose() { Unload(); }
        public void Reset() { lock(gate) { if(model != IntPtr.Zero) { Restart(); } } }

        /// <summary>FPGA time per machine time.</summary>
        public double Speed
        {
            get => speed;
            set
            {
                if(!(value >= 0 && value <= 1))
                {
                    throw new RecoverableException("Speed is 0 to 1.");
                }
                lock(gate)
                {
                    Synchronize();
                    baseFpga = Math.Max(baseFpga, Target);
                    baseMachine = Now;
                    speed = value;
                    poll.Enabled = model != IntPtr.Zero && speed > 0;
                }
            }
        }

        /// <summary>Level of an input pin.</summary>
        public void Drive(string pin, bool level)
        {
            lock(gate)
            {
                Synchronize();
                Set(Input(pin), level);
                Deliver();
            }
        }

        /// <summary>Call <paramref name="action"/> with each new level of an output pin.</summary>
        public void Follow(string pin, Action<bool> action)
        {
            lock(gate)
            {
                var index = Output(pin);
                if(!followers.TryGetValue(index, out var list))
                {
                    followers[index] = list = new List<Action<bool>>();
                }
                list.Add(action);
                action(Bit(delivered, index));
            }
        }

        public bool Level(string pin)
        {
            lock(gate)
            {
                Synchronize();
                var i = Array.IndexOf(outputs, pin);
                return i >= 0 ? Bit(delivered, i) : levels[Input(pin)];
            }
        }

        /// <summary>Which pins are the SPI slave port (chip select active low).</summary>
        public void SpiPins(string sclk, string mosi, string select, string miso, int mode)
        {
            lock(gate)
            {
                spi = new[] { Input(sclk), Input(mosi), Input(select), Output(miso) };
                spiMode = mode;
                Set(spi[0], (mode & 2) != 0);
                Set(spi[2], true);
            }
        }

        /// <summary>One SPI frame, most significant bit first. Frames without a pause share one chip select.</summary>
        public uint SpiFrame(uint data, int bits, double halfPeriodNs)
        {
            lock(gate)
            {
                if(model == IntPtr.Zero || spi == null)
                {
                    return (uint)((1UL << bits) - 1);
                }
                Synchronize();
                if(selected && Now >= lastFrame + FrameGapNs)
                {
                    Finish();           // a new transfer, while the design is still busy with the one before
                }
                half = halfPeriodNs;
                var idle = (spiMode & 2) != 0;
                var second = (spiMode & 1) != 0;
                if(!selected)
                {
                    selected = true;
                    spiTime = FpgaTime;
                    sent.Clear();
                    received.Clear();
                    Set(spi[2], false);
                    Step();
                }
                uint result = 0;
                for(var bit = bits - 1; bit >= 0; bit--)
                {
                    if(second)
                    {
                        Set(spi[0], !idle);
                    }
                    Set(spi[1], (data >> bit & 1) != 0);
                    Step();
                    result = result << 1 | (Bit(now, spi[3]) ? 1u : 0);
                    Set(spi[0], second ? idle : !idle);
                    Step();
                    if(!second)
                    {
                        Set(spi[0], idle);
                    }
                }
                lastFrame = Now;
                sent.Add(data);
                received.Add(result);
                return result;
            }
        }

        public long Size => 0x20;
        public void WriteDoubleWord(long offset, uint value) { }
        public uint ReadDoubleWord(long offset)
        {
            lock(gate)
            {
                var word = (int)(offset / 4) - 1;
                return offset == 0 ? Transfers : word < 4 ? (uint)(delivered[word / 2] >> (32 * (word % 2))) : 0;
            }
        }

        /// <summary>Chip select goes high this long after the last frame of a transfer.</summary>
        public ulong FrameGapNs { get; set; } = 2000;

        public uint Transfers { get; private set; }
        public string LastSent => string.Join(" ", lastSent.Select(w => w.ToString("x4")));
        public string LastReceived => string.Join(" ", lastReceived.Select(w => w.ToString("x4")));
        /// <summary>Write every SPI transfer to a text file: machine time, words sent, words received.</summary>
        public void LogTransfers(string path) { transferLog = new StreamWriter(path) { AutoFlush = true }; }
        public string Inputs => string.Join(" ", inputs);
        public string Outputs => string.Join(" ", outputs);
        public ulong FpgaTime => model == IntPtr.Zero ? 0 : timeOf(model);

        /// <summary>Write the pins to a VCD file, in the design's own time.</summary>
        public void Trace(string path)
        {
            lock(gate)
            {
                StopTrace();
                trace = new StreamWriter(path, false, new UTF8Encoding(false));
                trace.WriteLine("$timescale 1ns $end\n$scope module fpga $end");
                for(var i = 0; i < inputs.Length + outputs.Length; i++)
                {
                    trace.WriteLine("$var wire 1 {0} {1} $end", Code(i), i < inputs.Length ? inputs[i] : outputs[i - inputs.Length]);
                }
                trace.WriteLine("$upscope $end\n$enddefinitions $end\n#{0}", FpgaTime);
                for(var i = 0; i < inputs.Length + outputs.Length; i++)
                {
                    trace.WriteLine("{0}{1}", (i < inputs.Length ? levels[i] : Bit(now, i - inputs.Length)) ? 1 : 0, Code(i));
                }
            }
        }

        public void StopTrace()
        {
            trace?.Dispose();
            trace = null;
        }

        private static string Code(int i) => new string(new[] { (char)('!' + i % 90), (char)('!' + i / 90) });
        private static bool Bit(ulong[] words, int i) => (words[i / 64] >> (i % 64) & 1) != 0;
        private ulong Now => machine.ElapsedVirtualTime.TimeElapsed.TotalNanoseconds;
        private double Target => baseFpga + (Now - baseMachine) * speed;

        private int Input(string pin) => Find(inputs, pin, "input");
        private int Output(string pin) => Find(outputs, pin, "output");
        private static int Find(string[] names, string pin, string kind)
        {
            var i = Array.IndexOf(names, pin);
            return i >= 0 ? i : throw new RecoverableException($"The FPGA image has no {kind} pin {pin}.");
        }

        private void Restart()
        {
            if(model != IntPtr.Zero)
            {
                destroy(model);
            }
            model = create();
            if(model == IntPtr.Zero)
            {
                throw new InvalidOperationException("no instance");
            }
            baseFpga = 0;
            baseMachine = Now;
            selected = false;
            changes.Clear();
            for(var i = 0; i < levels.Length; i++)
            {
                drive(model, (uint)i, levels[i] ? 1u : 0);
            }
            Note();
            Deliver();
            poll.Enabled = speed > 0;
        }

        private void Synchronize()
        {
            if(model == IntPtr.Zero)
            {
                return;
            }
            var target = (ulong)Math.Max(0, Target);
            // The machine has caught up with the last SPI frame and no other followed: the transfer is over.
            // The controller's FIFO and DMA bridge short gaps that the machine's timing shows, so wait FrameGapNs.
            if(selected)
            {
                if(Now < lastFrame + FrameGapNs || target < FpgaTime && speed > 0)
                {
                    Deliver();
                    return;
                }
                Finish();
            }
            Advance(target);
            Deliver();
        }

        // Chip select goes high: the transfer is over.
        private void Finish()
        {
            Step();
            Set(spi[2], true);
            Step();
            selected = false;
            Transfers++;
            lastSent = sent.ToArray();
            lastReceived = received.ToArray();
            transferLog?.WriteLine("{0:F6} sent {1} received {2}", Now / 1e9, LastSent, LastReceived);
        }

        private void Step()
        {
            spiTime += half;
            Advance((ulong)spiTime);
        }

        private void Advance(ulong target)
        {
            while(target > FpgaTime && run(model, target) != 0)
            {
                Note();
            }
        }

        private void Set(int pin, bool level)
        {
            if(levels[pin] == level)
            {
                return;
            }
            levels[pin] = level;
            if(model == IntPtr.Zero)
            {
                return;
            }
            trace?.WriteLine("#{0}\n{1}{2}", FpgaTime, level ? 1 : 0, Code(pin));
            if(drive(model, (uint)pin, level ? 1u : 0) != 0)
            {
                Note();
            }
        }

        // An output changed at the design's present time.
        private void Note()
        {
            ulong a = read(model, 0), b = read(model, 1);
            if(trace != null)
            {
                trace.WriteLine("#{0}", FpgaTime);
                for(var i = 0; i < outputs.Length; i++)
                {
                    var level = ((i < 64 ? a : b) >> (i % 64) & 1) != 0;
                    if(level != Bit(now, i))
                    {
                        trace.WriteLine("{0}{1}", level ? 1 : 0, Code(inputs.Length + i));
                    }
                }
            }
            now[0] = a;
            now[1] = b;
            changes.Enqueue(Tuple.Create(FpgaTime, a, b));
        }

        private void Deliver()
        {
            var target = Target;
            while(changes.Count > 0 && (changes.Peek().Item1 <= target || speed == 0))
            {
                var next = changes.Dequeue();
                var old = new[] { delivered[0], delivered[1] };
                delivered[0] = next.Item2;
                delivered[1] = next.Item3;
                foreach(var entry in followers)
                {
                    var level = Bit(delivered, entry.Key);
                    if(level != Bit(old, entry.Key))
                    {
                        foreach(var action in entry.Value)
                        {
                            action(level);
                        }
                    }
                }
            }
        }

        private T Export<T>(string name) where T : Delegate =>
            Marshal.GetDelegateForFunctionPointer<T>(NativeLibrary.GetExport(library, name));

        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate uint Number();
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate IntPtr Names();
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate IntPtr Create();
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate void Destroy(IntPtr instance);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate uint RunTo(IntPtr instance, ulong ns);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate ulong TimeOf(IntPtr instance);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate uint DrivePin(IntPtr instance, uint pin, uint level);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] private delegate ulong ReadPins(IntPtr instance, uint word);

        private readonly object gate = new object();
        private readonly IMachine machine;
        private readonly LimitTimer poll;
        private readonly Dictionary<int, List<Action<bool>>> followers = new Dictionary<int, List<Action<bool>>>();
        private readonly Queue<Tuple<ulong, ulong, ulong>> changes = new Queue<Tuple<ulong, ulong, ulong>>();
        private readonly List<uint> sent = new List<uint>(), received = new List<uint>();
        private readonly ulong[] now = new ulong[2], delivered = new ulong[2];
        private uint[] lastSent = new uint[0], lastReceived = new uint[0];
        private string[] inputs = new string[0], outputs = new string[0];
        private bool[] levels = new bool[0];
        private double speed = 1, baseFpga, spiTime, half = 50;
        private ulong baseMachine, lastFrame;
        private int[] spi;
        private int spiMode;
        private bool selected;
        [Transient] private StreamWriter trace, transferLog;
        [Transient] private IntPtr library, model;
        [Transient] private Create create;
        [Transient] private Destroy destroy;
        [Transient] private RunTo run;
        [Transient] private TimeOf timeOf;
        [Transient] private DrivePin drive;
        [Transient] private ReadPins read;
    }
}
