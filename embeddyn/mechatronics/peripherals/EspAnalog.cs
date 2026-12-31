// The analog inputs of ESP32 and ESP8266, with the voltage on each pin set from the Lab by a write to a register that the chips
// do not have. The chips' own noise, nonlinearity and calibration are not modelled.
using System;
using System.Collections.Generic;

using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.ESP8266;

namespace Antmicro.Renode.Peripherals.Analog
{
    /// <summary>The SENS block of an ESP32 (0x3FF48800): single conversions of ADC1 (channels 0..7) and ADC2 (0..9), 12 bits for 0..3.3 V
    /// whatever the attenuation. +0x300 + 4 channel: mV on a pin of ADC1; +0x340 + 4 channel: of ADC2.</summary>
    public sealed class Esp32Adc : ESP8266_Registers
    {
        public Esp32Adc(IMachine machine) : base(machine, 0x400)
        {
        }

        /// <summary>Millivolts on a pin: SetVoltage 1 6 500 is ADC1 channel 6 (GPIO34).</summary>
        public void SetVoltage(int unit, int channel, uint millivolts) => volts[(unit == 2 ? 16 : 0) + channel & 31] = millivolts;

        protected override uint Read(long offset)
        {
            var value = base.Read(offset);
            if(offset != Start1 && offset != Start2)
            {
                return value;
            }
            var pads = value >> 19 & 0xFFF;
            var channel = 0;
            while(channel < 11 && (pads >> channel & 1) == 0)
            {
                channel++;
            }
            var counts = pads == 0 ? 0 : Math.Min(4095, volts[(offset == Start2 ? 16 : 0) + channel] * 4095 / 3300);
            return value & ~0x1FFFFu | 1u << 16 | counts;             // done
        }

        protected override void Write(long offset, uint value)
        {
            if(offset >= 0x300 && offset < 0x380)
            {
                volts[(offset - 0x300) / 4] = value;
                return;
            }
            base.Write(offset, value);
        }

        private const long Start1 = 0x54, Start2 = 0x94;
        private readonly uint[] volts = new uint[32];
    }

    /// <summary>The one analog input of an ESP8266 (TOUT, 0..1 V), +0xC0: mV on the pin; and the host of the bus to the analog blocks,
    /// +0..0xF: block, register &lt;&lt; 8, data &lt;&lt; 16, write &lt;&lt; 24, busy &lt;&lt; 25. The blocks are plain registers, and the synthesizer's
    /// calibration (block 0x62, register 7, bit 7) has always ended.</summary>
    public sealed class Esp8266Adc : ESP8266_SAR
    {
        public Esp8266Adc(IMachine machine) : base(machine)
        {
        }

        protected override uint Read(long offset) => offset < 0x10 ? bus[offset / 4] : base.Read(offset);

        protected override void Write(long offset, uint value)
        {
            if(offset < 0x10)
            {
                var register = (int)(value & 0xFFFF);
                if((value & 1u << 24) != 0)
                {
                    blocks[register] = (byte)(value >> 16);
                }
                blocks.TryGetValue(register, out var data);
                bus[offset / 4] = (uint)register | (uint)(register == 0x0762 ? data | 0x80 : data) << 16;
                return;
            }
            if(offset == 0xC0)
            {
                Voltage = value / 1000.0;
                return;
            }
            base.Write(offset, value);
        }

        private readonly uint[] bus = new uint[4];
        private readonly Dictionary<int, byte> blocks = new Dictionary<int, byte>();
    }
}
