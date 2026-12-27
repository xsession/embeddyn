// What a microcontroller with Klipper needs round it: the converter that reads its thermistors, and Klipper's own host program
// (klippy), which plans every movement on a computer and here lives in simulated time.
//
//   adc: Miscellaneous.SampledAdc @ sysbus 0x40012000              // write the level of channel n (0 … 4095) to 0x200 + 4n
//   klippy: Miscellaneous.KlipperHost @ sysbus 0x5F300000          // word 0: write 1 to print the job; word 1: 1 is ready, 2 has stopped
//       uart: usart2                                               // itself a serial port: klippy's G-code console
//   klippy Start @/path/klipperhost.py @/path/printer.cfg @/path/of/the/jobs "job.gcode"    (in the monitor)
//
// The host takes its clock from a file that is written every 100 us of simulated time, so it neither misses its deadlines when the
// simulation is slow, nor when it is paused. The simulation never runs faster than the wall clock while a host is there.
using System;
using System.Collections.Concurrent;
using System.Diagnostics;
using System.IO;
using System.IO.MemoryMappedFiles;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;

using Antmicro.Renode.Core;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.Timers;
using Antmicro.Renode.Peripherals.UART;
using Antmicro.Renode.Time;
using Antmicro.Renode.Utilities;

namespace Antmicro.Renode.Peripherals.Miscellaneous
{
    // An STM32F4 converter as polled code uses it: one conversion of one channel at a time, ready at once.
    public sealed class SampledAdc : IDoubleWordPeripheral, IKnownSize
    {
        public SampledAdc(IMachine machine)
        {
        }

        public long Size => 0x300;

        public void Reset()
        {
            status = control = channel = 0;
            Array.Clear(times, 0, times.Length);
        }

        public uint ReadDoubleWord(long offset)
        {
            switch(offset)
            {
            case 0x00: return status;
            case 0x08: return control;
            case 0x0C: return times[0];
            case 0x10: return times[1];
            case 0x34: return channel;
            case 0x4C:
                status &= ~2u;                                      // reading the result clears EOC
                return levels[channel & 31];
            default: return offset >= 0x200 && offset < 0x280 ? levels[(offset - 0x200) / 4] : 0;
            }
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            switch(offset)
            {
            case 0x00: status &= value; break;
            case 0x08:
                control = value & ~(1u << 30);
                if((value & (1u << 30)) != 0 && (value & 1) != 0)
                {
                    status |= 0x12;                                 // STRT, EOC
                }
                break;
            case 0x0C: times[0] = value; break;
            case 0x10: times[1] = value; break;
            case 0x34: channel = value; break;
            default:
                if(offset >= 0x200 && offset < 0x280)
                {
                    levels[(offset - 0x200) / 4] = Math.Min(value, 4095);
                }
                break;
            }
        }

        private uint status, control, channel;
        private readonly uint[] times = new uint[2];
        private readonly uint[] levels = new uint[32];
    }

    public sealed class KlipperHost : IDoubleWordPeripheral, IKnownSize, IUART, IDisposable
    {
        public KlipperHost(IMachine machine, IUART uart)
        {
            this.uart = uart;
            uart.CharReceived += b => { if(outgoing.Count < 65536) { outgoing.Enqueue(b); } };
            tick = new LimitTimer(machine.ClockSource, 1000000, this, "tick", Period, enabled: false, eventEnabled: true, autoUpdate: true);
            tick.LimitReached += Tick;
        }

        public event Action<byte> CharReceived;

        public long Size => 0x100;
        public uint BaudRate => 250000;
        public Bits StopBits => Bits.One;
        public Parity ParityBit => Parity.None;

        // Starts the host. Both paths of bytes and the clock are ready before it is.
        public void Start(ReadFilePath script, ReadFilePath config, string jobs, string job)
        {
            Dispose();
            this.job = job;
            var folder = Path.Combine(Path.GetTempPath(), "embeddyn-klippy-" + Guid.NewGuid().ToString("N").Substring(0, 8));
            Directory.CreateDirectory(folder);
            var clockPath = Path.Combine(folder, "clock");
            File.WriteAllBytes(clockPath, new byte[16]);
            clock = MemoryMappedFile.CreateFromFile(clockPath, FileMode.Open);
            face = clock.CreateViewAccessor(0, 16);
            face.Write(0, 1.0);
            mcu = new Link();
            console = new Link();
            var info = new ProcessStartInfo("/usr/bin/env") { UseShellExecute = false };
            foreach(var word in new[] { "python3", (string)script, "--config", (string)config, "--jobs", jobs, "--mcu", mcu.Port.ToString(), "--console", console.Port.ToString(), "--clock", clockPath, "--folder", folder })
            {
                info.ArgumentList.Add(word);
            }
            foreach(var board in Boards)
            {
                info.ArgumentList.Add("--board");
                info.ArgumentList.Add(board.Key + "=" + board.Value);
            }
            Boards.Clear();
            process = Process.Start(info);
            // the first time it compiles its C code: the simulation begins when it is there
            for(var waited = 0; waited < 1200 && !console.Connected && !process.HasExited; waited++)
            {
                Thread.Sleep(100);
            }
            now = 1.0;
            real = Stopwatch.StartNew();
            tick.Enabled = true;
        }

        public void WriteChar(byte value)
        {
            console?.Out.Enqueue(value);
        }

        public uint ReadDoubleWord(long offset)
        {
            switch(offset)
            {
            case 0x0: return asked ? 1u : 0;
            case 0x4: return state;
            default: return 0;
            }
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            if(offset == 0)
            {
                asked = value != 0;
                if(!asked && printing)
                {
                    printing = false;
                    Say("CANCEL_PRINT");
                }
            }
        }

        public void Reset()
        {
        }

        public void Dispose()
        {
            tick.Enabled = false;
            mcu?.Dispose();
            console?.Dispose();
            face?.Dispose();
            clock?.Dispose();
            try
            {
                // it ends by itself when its connections are closed, and takes klippy and its files with it
                if(process != null && !process.WaitForExit(1500))
                {
                    process.Kill(true);
                }
            }
            catch(Exception)
            {
                // it has just ended by itself
            }
            process = null;
            mcu = console = null;
            face = null;
            clock = null;
        }

        private void Tick()
        {
            if(face == null)
            {
                return;
            }
            now += Period / 1e6;
            face.Write(0, now);
            // three bytes in 100 us, as 250000 baud
            for(var i = 0; i < 3 && mcu.In.TryDequeue(out var b); i++)
            {
                uart.WriteChar(b);
            }
            while(outgoing.TryDequeue(out var b))
            {
                mcu.Out.Enqueue(b);
            }
            mcu.Wake();
            for(var i = 0; i < 20 && console.In.TryDequeue(out var c); i++)
            {
                Hear(c);
            }
            console.Wake();
            if(asked && !printing && state == 1)
            {
                printing = true;
                Say("SDCARD_PRINT_FILE FILENAME=" + job);
            }
            // not faster than the wall clock: the host has to answer in between
            ahead += Period / 1e6 - real.Elapsed.TotalSeconds;
            real.Restart();
            if(ahead < 0)
            {
                ahead = 0;
            }
            else if(ahead > 0.002)
            {
                Thread.Sleep(1 + (int)(ahead * 1000));
            }
        }

        private void Say(string line)
        {
            foreach(var b in Encoding.ASCII.GetBytes(line + "\n"))
            {
                console.Out.Enqueue(b);
            }
        }

        private void Hear(byte value)
        {
            CharReceived?.Invoke(value);
            if(value != '\n')
            {
                heard.Append((char)value);
                return;
            }
            var line = heard.ToString();
            heard.Clear();
            if(line.Contains("Klipper state: Ready"))
            {
                state = 1;
            }
            else if(line.Contains("Klipper state:"))
            {
                state = 2;
                this.Log(LogLevel.Warning, line);
            }
        }

        // One connection on this computer, served by two threads of its own.
        internal sealed class Link : IDisposable
        {
            public Link()
            {
                listener = new TcpListener(IPAddress.Loopback, 0);
                listener.Start(1);
                Port = ((IPEndPoint)listener.LocalEndpoint).Port;
                new Thread(Serve) { IsBackground = true, Name = "klippy link" }.Start();
            }

            public int Port { get; }
            public volatile bool Connected;
            public readonly ConcurrentQueue<byte> In = new ConcurrentQueue<byte>();
            public readonly ConcurrentQueue<byte> Out = new ConcurrentQueue<byte>();

            public void Wake()
            {
                if(!Out.IsEmpty)
                {
                    ready.Set();
                }
            }

            public void Dispose()
            {
                closed = true;
                ready.Set();
                listener.Stop();
                client?.Close();
            }

            private void Serve()
            {
                try
                {
                    client = listener.AcceptTcpClient();
                    client.NoDelay = true;
                    Connected = true;
                    var stream = client.GetStream();
                    new Thread(() => Send(stream)) { IsBackground = true, Name = "klippy link" }.Start();
                    var block = new byte[4096];
                    int n;
                    while((n = stream.Read(block, 0, block.Length)) > 0)
                    {
                        for(var i = 0; i < n; i++)
                        {
                            In.Enqueue(block[i]);
                        }
                    }
                }
                catch(Exception)
                {
                    // closed on one of its ends
                }
            }

            private void Send(NetworkStream stream)
            {
                try
                {
                    var block = new byte[4096];
                    while(!closed)
                    {
                        ready.WaitOne();
                        var n = 0;
                        while(n < block.Length && Out.TryDequeue(out var b))
                        {
                            block[n++] = b;
                        }
                        if(n > 0)
                        {
                            stream.Write(block, 0, n);
                        }
                    }
                }
                catch(Exception)
                {
                    // closed on one of its ends
                }
            }

            private TcpClient client;
            private volatile bool closed;
            private readonly TcpListener listener;
            private readonly AutoResetEvent ready = new AutoResetEvent(false);
        }

        private Process process;
        private MemoryMappedFile clock;
        private MemoryMappedViewAccessor face;
        private Link mcu, console;
        private Stopwatch real = Stopwatch.StartNew();
        private double now = 1.0, ahead;
        private uint state;
        private bool asked, printing;
        private string job = "";

        private readonly IUART uart;
        private readonly LimitTimer tick;
        private readonly StringBuilder heard = new StringBuilder();
        private readonly ConcurrentQueue<byte> outgoing = new ConcurrentQueue<byte>();

        // The other microcontrollers of the printer, each on a machine of its own: name and port. They open before the host starts.
        internal static readonly ConcurrentDictionary<string, int> Boards = new ConcurrentDictionary<string, int>();
        internal const ulong Period = 100;
    }

    // Another microcontroller with Klipper, such as the one on a tool head: its serial line to the host that KlipperHost starts.
    //
    //   line: Miscellaneous.KlipperBoard @ sysbus 0x5F300000
    //       uart: usart2
    //   line Open "toolhead"        (in the monitor, before "klippy Start"; the host's serial port is then a path that ends in /toolhead)
    public sealed class KlipperBoard : IDoubleWordPeripheral, IKnownSize, IDisposable
    {
        public KlipperBoard(IMachine machine, IUART uart)
        {
            this.uart = uart;
            uart.CharReceived += b => { if(outgoing.Count < 65536) { outgoing.Enqueue(b); } };
            tick = new LimitTimer(machine.ClockSource, 1000000, this, "tick", KlipperHost.Period, enabled: false, eventEnabled: true, autoUpdate: true);
            tick.LimitReached += Tick;
        }

        public long Size => 0x100;

        public void Open(string name)
        {
            Dispose();
            link = new KlipperHost.Link();
            KlipperHost.Boards[name] = link.Port;
            tick.Enabled = true;
        }

        public uint ReadDoubleWord(long offset)
        {
            return offset == 0 && link != null && link.Connected ? 1u : 0;
        }

        public void WriteDoubleWord(long offset, uint value)
        {
        }

        public void Reset()
        {
        }

        public void Dispose()
        {
            tick.Enabled = false;
            link?.Dispose();
            link = null;
        }

        private void Tick()
        {
            var line = link;
            if(line == null)
            {
                return;
            }
            for(var i = 0; i < 3 && line.In.TryDequeue(out var b); i++)
            {
                uart.WriteChar(b);
            }
            while(outgoing.TryDequeue(out var b))
            {
                line.Out.Enqueue(b);
            }
            line.Wake();
        }

        private KlipperHost.Link link;
        private readonly IUART uart;
        private readonly LimitTimer tick;
        private readonly ConcurrentQueue<byte> outgoing = new ConcurrentQueue<byte>();
    }
}
