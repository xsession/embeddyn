// A board's reset line, pulled through the bus: the Lab writes 1 to a word while something holds the line, 0 when it
// lets go. Word 0 is the reset button; word 1 is another holder, such as an on-board debugger that has turned to an
// external target. While the line is held the machine is reset and its processors stand still, as on the real board;
// the flash keeps its contents. Not hardware the firmware can see.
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
            machine.MachineReset += _ => Hold();       // the reset itself would start the processors again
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

        private bool wasDown;
        private readonly bool[] held = new bool[2];
        private readonly IMachine machine;
    }
}
