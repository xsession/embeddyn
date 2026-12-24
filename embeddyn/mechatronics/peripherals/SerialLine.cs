// One serial port of the machine on a line of the co-simulation, shared with other boards (attach.py, `serial`).
// It is not hardware. It notes every byte the port sends with its virtual time, and gives the port the bytes others
// sent, one per character time, so the run is the same every time.
//
//   0x000  bytes noted (read); forget the first n (write)      0x004  line speed in bit/s
//   0x008  bytes still on their way to the port                0x400  a byte for the port (write; anywhere up to 0x7FF)
//   0x800  the noted bytes, 256 at a time: time in us, value (two 32-bit words each)
using System;
using System.Collections.Generic;
using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Time;

namespace Antmicro.Renode.Peripherals.UART
{
    public class EmbeddynSerialLine : IDoubleWordPeripheral, IBytePeripheral, IKnownSize
    {
        public EmbeddynSerialLine(IMachine machine, IUART uart, uint baud = 115200)
        {
            this.machine = machine;
            this.uart = uart;
            this.baud = Math.Max(1, baud);
            uart.CharReceived += Note;
        }

        public void Reset()
        {
            lock(sync)
            {
                coming.Clear();
            }
        }

        public uint ReadDoubleWord(long offset)
        {
            lock(sync)
            {
                if(offset >= 0x800)
                {
                    var at = (int)((offset - 0x800) / 8);
                    return at >= noted.Count ? 0 : (offset & 4) == 0 ? noted[at].Key : noted[at].Value;
                }
                return offset == 0 ? (uint)noted.Count : offset == 4 ? baud : offset == 8 ? (uint)coming.Count : 0;
            }
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            lock(sync)
            {
                if(offset == 0)
                {
                    noted.RemoveRange(0, (int)Math.Min(value, (uint)noted.Count));
                }
                else if(offset == 4)
                {
                    baud = Math.Max(1, value);
                }
            }
        }

        public byte ReadByte(long offset)
        {
            return (byte)(ReadDoubleWord(offset & ~3L) >> (int)(8 * (offset & 3)));
        }

        public void WriteByte(long offset, byte value)
        {
            if(offset < 0x400 || offset >= 0x800)
            {
                return;
            }
            lock(sync)
            {
                coming.Enqueue(value);
                if(running)
                {
                    return;
                }
                running = true;
            }
            Next();
        }

        public long Size => 0x1000;

        private void Next()
        {
            machine.ScheduleAction(TimeInterval.FromMicroseconds(Math.Max(1, 10000000UL / baud)), _ => Give(), "serial line");
        }

        private void Give()
        {
            byte value;
            bool more;
            lock(sync)
            {
                if(coming.Count == 0)
                {
                    running = false;
                    return;
                }
                value = coming.Dequeue();
                more = coming.Count > 0;
                running = more;
            }
            uart.WriteChar(value);
            if(more)
            {
                Next();
            }
        }

        private void Note(byte value)
        {
            if(machine.SystemBus.TryGetCurrentCPU(out var cpu))
            {
                cpu.SyncTime();
            }
            var now = (uint)(ulong)machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds;
            lock(sync)
            {
                noted.Add(new KeyValuePair<uint, uint>(now, value));
            }
        }

        private uint baud;
        private bool running;
        private readonly IMachine machine;
        private readonly IUART uart;
        private readonly Queue<byte> coming = new Queue<byte>();
        private readonly List<KeyValuePair<uint, uint>> noted = new List<KeyValuePair<uint, uint>>();
        private readonly object sync = new object();
    }
}
