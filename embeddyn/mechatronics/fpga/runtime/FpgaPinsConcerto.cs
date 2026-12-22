// Wires an FpgaPins image to a TI Concerto device (F28M35x): GPIO pins by number and an SSI module as SPI master.
using System;
using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.Concerto;

namespace Antmicro.Renode.Peripherals.Miscellaneous
{
    public static class FpgaPinsConcerto
    {
        /// <summary>FPGA input <paramref name="pin"/> follows device pin GPIO <paramref name="gpio"/>.</summary>
        public static void FromGpio(this FpgaPins fpga, Concerto_Pins pins, int gpio, string pin)
        {
            fpga.Drive(pin, pins.PinLevel(gpio));
            pins.PinChanged += (number, level) => { if(number == gpio) { fpga.Drive(pin, level); } };
        }

        /// <summary>Device pin GPIO <paramref name="gpio"/> follows FPGA output <paramref name="pin"/>.</summary>
        public static void ToGpio(this FpgaPins fpga, Concerto_Pins pins, int gpio, string pin)
        {
            fpga.Follow(pin, level => pins.OnGPIO(gpio, level));
        }

        /// <summary>The SSI's frames go to the FPGA's SPI pins, with the size and clock its registers set.</summary>
        public static void FromSsi(this FpgaPins fpga, Concerto_SSI ssi, uint moduleHz)
        {
            ssi.WordPeer = value =>
            {
                var cr0 = ssi.ReadDoubleWord(0);
                var divider = Math.Max(2u, ssi.ReadDoubleWord(0x10)) * (1 + (cr0 >> 8 & 0xFF));
                return fpga.SpiFrame(value, (int)(cr0 & 0xF) + 1, 5e8 * divider / moduleHz);
            };
        }
    }
}
