// A Cortex-M bit-band alias region that lets the machine's time pass while the firmware waits on a bit.
//
// Firmware often waits for an interrupt handler by reading a flag through the bit-band alias in a two-instruction
// loop (StellarisWare's HWREGBITW). Every such read leaves the translated code, tens of millions of times per
// emulated second, and the emulation falls far behind real time. This region works like Miscellaneous.BitBanding;
// in addition, once the same address was read with the same result a few times in a row with no more than
// LoopInstructions instructions between the reads, each further read skips MicrosecondsPerSkip of virtual time.
// The loop only sees the change that ends it (or an interrupt) up to that much later.
using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.CPU;
using Antmicro.Renode.Time;

namespace Antmicro.Renode.Peripherals.Miscellaneous
{
    public sealed class WaitLoopBitBand : IBytePeripheral, IWordPeripheral, IDoubleWordPeripheral
    {
        public WaitLoopBitBand(IMachine machine, ulong peripheralBase, uint microsecondsPerSkip = 50)
        {
            if(microsecondsPerSkip == 0)
            {
                throw new ConstructionException("microsecondsPerSkip must be above zero.");
            }
            sysbus = machine.GetSystemBus(this);
            this.peripheralBase = peripheralBase;
            skip = TimeInterval.FromMicroseconds(microsecondsPerSkip);
        }

        public void Reset()
        {
            repeats = 0;
            lastOffset = -1;
        }

        public byte ReadByte(long offset) => (byte)Read(offset);

        public ushort ReadWord(long offset) => (ushort)Read(offset);

        public uint ReadDoubleWord(long offset) => Read(offset);

        public void WriteByte(long offset, byte value) => Write(offset, value);

        public void WriteWord(long offset, ushort value) => Write(offset, value);

        public void WriteDoubleWord(long offset, uint value) => Write(offset, value);

        // Number of times a wait was cut short since the region was created.
        public ulong Skips { get; private set; }

        private uint Read(long offset)
        {
            var value = (uint)(sysbus.ReadByte(Target(offset)) >> Bit(offset)) & 1;
            if(!sysbus.TryGetCurrentCPU(out var current) || !(current is TranslationCPU cpu))
            {
                return value;                          // the monitor or a debugger looks
            }
            var executed = cpu.ExecutedInstructions;
            if(offset == lastOffset && value == lastValue && executed - lastExecuted <= LoopInstructions)
            {
                if(++repeats >= Threshold)
                {
                    Skips++;
                    cpu.SkipTime(skip);
                }
            }
            else
            {
                repeats = 0;
            }
            lastOffset = offset;
            lastValue = value;
            lastExecuted = executed;
            return value;
        }

        private void Write(long offset, uint value)
        {
            repeats = 0;
            lastOffset = -1;
            var address = Target(offset);
            var mask = 1 << Bit(offset);
            var old = sysbus.ReadByte(address);
            sysbus.WriteByte(address, (byte)((value & 1) != 0 ? old | mask : old & ~mask));
        }

        private ulong Target(long offset) => peripheralBase + (ulong)(offset >> 5);

        private static int Bit(long offset) => (int)(offset >> 2) & 7;

        private long lastOffset = -1;
        private uint lastValue;
        private ulong lastExecuted;
        private int repeats;

        private readonly IBusController sysbus;
        private readonly ulong peripheralBase;
        private readonly TimeInterval skip;

        private const int Threshold = 16;
        private const ulong LoopInstructions = 8;
    }
}
