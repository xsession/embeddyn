// How bright LEDs glow: the share of time each was on since the Lab last looked, counted on the pin's own edges in
// virtual time. A dimmed LED (PWM) then shows its brightness where one look at the pin would catch it on or off.
//
//   ledGlow: Miscellaneous.LedGlow @ sysbus 0xF0D00000
//       leds: "gpioPortG 2 + pwm 0; !gpioPortF 3"
//
// LEDs are separated by ';'. One LED is a pin, or several of which any lights it (a GPIO and the PWM output that can
// take the pin over); '!' before a pin means low lights it. Word n, when read: brightness of LED n in millionths; the
// reading starts the next period. Not hardware the firmware can see.
using System;
using System.Collections.Generic;
using System.Linq;

using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Peripherals.Bus;

namespace Antmicro.Renode.Peripherals.Miscellaneous
{
    public sealed class LedGlow : IDoubleWordPeripheral, IKnownSize
    {
        public LedGlow(IMachine machine, string leds)
        {
            this.machine = machine;
            foreach(var text in leds.Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries))
            {
                var led = new Led { Since = Now, Last = Now };
                foreach(var pin in text.Split('+').Select(x => x.Trim()))
                {
                    Connect(led, pin);
                }
                all.Add(led);
            }
        }

        public uint ReadDoubleWord(long offset)
        {
            var index = (int)(offset / 4);
            if(index >= all.Count)
            {
                return 0;
            }
            lock(sync)
            {
                var led = all[index];
                Settle(led);
                var span = led.Last - led.Since;
                var result = span == 0 ? (led.On ? 1000000u : 0u) : (uint)(led.Lit * 1000000.0 / span + 0.5);
                led.Since = led.Last;
                led.Lit = 0;
                return result;
            }
        }

        public void WriteDoubleWord(long offset, uint value)
        {
        }

        public void Reset()
        {
        }

        public long Size => 0x100;

        private void Connect(Led led, string text)
        {
            var low = text.StartsWith("!");
            var words = text.TrimStart('!').Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
            if(words.Length != 2 || !int.TryParse(words[1], out var pin)
                || !machine.TryGetByName(words[0].StartsWith("sysbus.") ? words[0] : "sysbus." + words[0], out IPeripheral owner)
                || !(owner is INumberedGPIOOutput outputs) || !outputs.Connections.TryGetValue(pin, out var line)
                || !(line is IGPIOWithHooks wire))
            {
                throw new ConstructionException($"LED pin '{text}': expected '<peripheral> <output>'.");
            }
            var index = led.Pins.Count;
            led.Pins.Add(wire.IsSet != low);
            wire.AddStateChangedHook(state =>
            {
                lock(sync)
                {
                    Settle(led);
                    led.Pins[index] = state != low;
                }
            });
        }

        private static void SettleTo(Led led, ulong now)
        {
            if(now > led.Last)
            {
                led.Lit += led.On ? now - led.Last : 0;
                led.Last = now;
            }
        }

        private void Settle(Led led) => SettleTo(led, Now);

        private ulong Now => machine.ClockSource.CurrentValue.Ticks;

        private readonly List<Led> all = new List<Led>();
        private readonly IMachine machine;
        private readonly object sync = new object();

        private sealed class Led
        {
            public readonly List<bool> Pins = new List<bool>();
            public ulong Since;
            public ulong Last;
            public ulong Lit;
            public bool On => Pins.Any(x => x);
        }
    }
}
