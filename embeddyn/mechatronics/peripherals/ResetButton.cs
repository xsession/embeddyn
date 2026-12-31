// A board's reset line, pulled through the bus: the Lab writes 1 to a word while something holds the line, 0 when it
// lets go. Word 0 is the reset button; word 1 is another holder, such as an on-board debugger that has turned to an
// external target. While the line is held the machine is reset and its processors stand still, as on the real board;
// the flash keeps its contents. Not hardware the firmware can see.
using System.Collections.Generic;
using System.Linq;

using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.CPU;

namespace Antmicro.Renode.Peripherals.Miscellaneous
{
    public sealed class ResetButton : IDoubleWordPeripheral, IKnownSize
    {
        public ResetButton(IMachine machine)
        {
            this.machine = machine;
            machine.MachineReset += _ => { FromTheStart(); Hold(); };       // the reset itself would start the processors again
            machine.StateChanged += (_, change) =>
            {
                if(change.CurrentState == MachineStateChangedEventArgs.State.Started && starts.Count == 0)
                {
                    foreach(var cpu in Xtensa)
                    {
                        starts[cpu] = cpu.PC.RawValue;
                    }
                }
            };
        }

        public uint ReadDoubleWord(long offset) => held[offset / 4] ? 1u : 0u;

        public void WriteDoubleWord(long offset, uint value)
        {
            var before = held.Any(x => x);
            held[offset / 4] = value != 0;
            var now = held.Any(x => x);
            if(now == before)
            {
                return;
            }
            Hold();
            if(now)
            {
                machine.RequestReset();
            }
        }

        // The finger stays on the button while the machine resets.
        public void Reset()
        {
        }

        public long Size => 8;

        private void Hold()
        {
            var down = held.Any(x => x);
            foreach(var cpu in machine.SystemBus.GetCPUs().OfType<BaseCPU>())
            {
                if(down || wasDown)                    // a script may have halted a core for its own reasons
                {
                    cpu.IsHalted = down;
                }
            }
            wasDown = down;
        }

        // An ESP32 or ESP8266 starts in its ROM, and only the loading of the ROM's ELF told Renode where that is.
        private void FromTheStart()
        {
            foreach(var start in starts)
            {
                start.Key.PC = start.Value;
            }
        }

        private IEnumerable<BaseCPU> Xtensa => machine.SystemBus.GetCPUs().OfType<BaseCPU>().Where(x => x.Architecture == "xtensa");

        private readonly Dictionary<BaseCPU, ulong> starts = new Dictionary<BaseCPU, ulong>();
        private bool wasDown;
        private readonly bool[] held = new bool[2];
        private readonly IMachine machine;
    }
}
