// Rests the generators of a Stellaris PWM module while nothing of them can be seen: no output of the module is
// enabled and none of its interrupts. Firmware that mutes a buzzer often leaves the carrier running (40 kHz in TI's
// quickstart), and its edges cost more emulation time than the program. The control registers read back as written;
// only the count stands still. The generators start again when an output or an interrupt is enabled.
//
//   pwmIdle: Timers.PwmIdle
//       pwm: pwm
using Antmicro.Renode.Core;
using Antmicro.Renode.Core.Structure;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.Timers
{
    public sealed class PwmIdle : IPeripheral
    {
        public PwmIdle(IMachine machine, IBusPeripheral pwm, int generators = 3)
        {
            registers = pwm as IDoubleWordPeripheral ?? throw new ConstructionException("pwm has no 32-bit registers.");
            control = new uint[generators];
            var bus = machine.SystemBus;
            bus.SetHookBeforePeripheralWrite<uint>(pwm, Write);
            bus.SetHookAfterPeripheralRead<uint>(pwm, (value, offset) => Generator(offset) is int g && g >= 0 ? control[g] : value);
        }

        public void Reset()
        {
            enabled = interrupts = 0;
            System.Array.Clear(control, 0, control.Length);
        }

        private uint Write(uint value, long offset)
        {
            var generator = Generator(offset);
            if(generator >= 0)
            {
                control[generator] = value;
                return Seen ? value : value & ~1u;
            }
            if(offset == EnableOffset || offset == InterruptOffset)
            {
                var before = Seen;
                if(offset == EnableOffset)
                {
                    enabled = value;
                }
                else
                {
                    interrupts = value;
                }
                if(Seen != before)
                {
                    for(var g = 0; g < control.Length; g++)
                    {
                        registers.WriteDoubleWord(FirstControl + Stride * g, Seen ? control[g] : control[g] & ~1u);
                    }
                }
            }
            return value;
        }

        private int Generator(long offset)
        {
            var g = (offset - FirstControl) / Stride;
            return offset >= FirstControl && (offset - FirstControl) % Stride == 0 && g < control.Length ? (int)g : -1;
        }

        private bool Seen => enabled != 0 || interrupts != 0;

        private uint enabled;
        private uint interrupts;
        private readonly uint[] control;
        private readonly IDoubleWordPeripheral registers;

        private const long EnableOffset = 0x08;
        private const long InterruptOffset = 0x14;
        private const long FirstControl = 0x40;
        private const long Stride = 0x40;
    }
}
