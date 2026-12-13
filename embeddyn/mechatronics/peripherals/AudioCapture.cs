// What a loudspeaker would play: collects the level of pins, DACs and a PCM port into audio samples, on the machine's
// virtual time. The front end (adapters/renode_sound.py) reads the samples over the bus. Not hardware.
//
//   speaker: Sound.AudioCapture @ sysbus 0xF0B00000
//       sources: "sysbus.pwm 1"
//
// A source is one of
//   "sysbus.pwm 1"                        output 1 of a peripheral (a PWM or GPIO pin): 0 or 1
//   "sysbus.dac.OutputVoltage*0.6"        a number the model shows, times a scale (1 = full scale), read per sample
//   "sysbus.dac.OutputVoltage(1)*0.6"     the same from a method
// Several sources, separated by commas, are added up. Firmware, a DMA channel or a script may also write signed 16-bit
// samples to offset 0x20; each is held until the next one. The level is averaged over an eighth of a sample period and
// low-pass filtered at 0.42 of the sample rate, so a PWM carrier comes out as its duty cycle and an inaudible one stays
// inaudible; a one-pole high-pass filter takes the steady part off, as a speaker would.
//
// Layout (little-endian words): 0x00 magic "SPKR", 0x04 sample rate, 0x08 samples produced so far (reading it brings
// them up to date), 0x0C ring capacity in samples, 0x20 PCM port, 0x10000 the ring (sample n at 2 * (n % capacity)).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;

using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.Timers;
using Antmicro.Renode.Time;

namespace Antmicro.Renode.Peripherals.Sound
{
    public sealed class AudioCapture : IDoubleWordPeripheral, IWordPeripheral, IBytePeripheral, IKnownSize
    {
        public AudioCapture(IMachine machine, string sources = "", uint sampleRate = 48000, double highPass = 20)
        {
            if(sampleRate < 1000 || sampleRate > 192000)
            {
                throw new ConstructionException("sampleRate must be between 1000 and 192000.");
            }
            this.machine = machine;
            this.sampleRate = sampleRate;
            fineRate = sampleRate * Oversampling;
            for(var i = 0; i < Taps; i++)              // a windowed sinc (Blackman)
            {
                var x = i - (Taps - 1) / 2.0;
                var angle = 2 * Math.PI * (i + 0.5) / Taps;
                filter[i] = Math.Sin(2 * Math.PI * Cutoff * x) / (Math.PI * x) * (0.42 - 0.5 * Math.Cos(angle) + 0.08 * Math.Cos(2 * angle));
            }
            var gain = filter.Sum();
            for(var i = 0; i < Taps; i++)
            {
                filter[i] /= gain;
            }
            decay = highPass > 0 ? Math.Exp(-2 * Math.PI * highPass / sampleRate) : 1;
            blockSteady = highPass > 0;
            origin = last = Now;
            foreach(var text in sources.Split(new[] { ',', ';' }, StringSplitOptions.RemoveEmptyEntries).Select(x => x.Trim()).Where(x => x != ""))
            {
                AddSource(text);
            }
            if(readers.Count > 0)
            {
                // the timer samples the numbers; edges of pins need none
                var timer = new LimitTimer(machine.ClockSource, sampleRate, this, "sample", limit: 1, enabled: true, eventEnabled: true);
                timer.LimitReached += () => Change(null);
            }
        }

        // The machine's reset silences the PCM port; pins and DACs report their own reset levels.
        public void Reset()
        {
            Change(() => port = 0);
        }

        public uint ReadDoubleWord(long offset)
        {
            switch(offset)
            {
            case 0x00:
                return 0x524B5053;                     // "SPKR"
            case 0x04:
                return sampleRate;
            case 0x08:
                Change(null);
                return (uint)produced;
            case 0x0C:
                return Capacity;
            }
            return offset < RingOffset ? 0 : (uint)(ReadWord(offset) | (ReadWord(offset + 2) << 16));
        }

        public ushort ReadWord(long offset)
        {
            lock(sync)
            {
                return offset >= RingOffset ? (ushort)ring[((offset - RingOffset) >> 1) % Capacity] : (ushort)0;
            }
        }

        public byte ReadByte(long offset) => (byte)(ReadWord(offset & ~1L) >> (int)(8 * (offset & 1)));

        public void WriteDoubleWord(long offset, uint value) => WriteWord(offset, (ushort)value);

        public void WriteWord(long offset, ushort value)
        {
            if(offset == 0x20)
            {
                Change(() => port = (short)value / 32768.0);
            }
        }

        public void WriteByte(long offset, byte value)
        {
        }

        public long Size => RingOffset + 2 * Capacity;

        private void AddSource(string text)
        {
            var scale = 1.0;
            var star = text.IndexOf('*');
            if(star > 0)
            {
                scale = double.Parse(text.Substring(star + 1), CultureInfo.InvariantCulture);
                text = text.Substring(0, star).Trim();
            }
            var space = text.IndexOf(' ');
            if(space > 0 && int.TryParse(text.Substring(space + 1).Trim(), out var pin))
            {
                var name = text.Substring(0, space);
                if(!(Find(name) is INumberedGPIOOutput outputs) || !outputs.Connections.TryGetValue(pin, out var line)
                    || !(line is IGPIOWithHooks wire))
                {
                    throw new ConstructionException($"audio source {text}: {name} has no output {pin}");
                }
                var index = levels.Count;
                levels.Add(wire.IsSet ? scale : 0);
                wire.AddStateChangedHook(state => Change(() => levels[index] = state ? scale : 0));
                return;
            }
            string argument = null;
            var open = text.IndexOf('(');
            if(open > 0 && text.EndsWith(")"))
            {
                argument = text.Substring(open + 1, text.Length - open - 2).Trim();
                text = text.Substring(0, open);
            }
            var dot = text.LastIndexOf('.');
            if(dot <= 0)
            {
                throw new ConstructionException($"audio source {text}: expected '<peripheral> <output>' or '<peripheral>.<property>'");
            }
            var owner = Find(text.Substring(0, dot));
            var member = text.Substring(dot + 1);
            if(argument == null)
            {
                var property = owner.GetType().GetProperty(member)
                    ?? throw new ConstructionException($"audio source {text}: no property {member}");
                readers.Add(() => scale * Convert.ToDouble(property.GetValue(owner, null)));
                return;
            }
            var method = owner.GetType().GetMethods().FirstOrDefault(m => m.Name == member && m.GetParameters().Length == 1)
                ?? throw new ConstructionException($"audio source {text}: no method {member} with one argument");
            var arguments = new[] { Convert.ChangeType(argument, method.GetParameters()[0].ParameterType, CultureInfo.InvariantCulture) };
            readers.Add(() => scale * Convert.ToDouble(method.Invoke(owner, arguments)));
        }

        private IPeripheral Find(string name)
        {
            if(!machine.TryGetByName(name, out IPeripheral found))
            {
                throw new ConstructionException($"audio source: no peripheral {name}");
            }
            return found;
        }

        // Brings the samples up to the present with the level held so far, then lets the level change.
        private void Change(Action change)
        {
            lock(sync)
            {
                var now = Now;
                while(true)
                {
                    var end = origin + (ulong)((UInt128)(fine + 1) * TimeInterval.TicksPerSecond / fineRate);
                    if(end > now)
                    {
                        break;
                    }
                    if(end > last)
                    {
                        area += level * (end - last);
                        last = end;
                    }
                    recent[fine++ % Taps] = area * fineRate / TimeInterval.TicksPerSecond;
                    area = 0;
                    if(fine % Oversampling == 0)
                    {
                        var sum = 0.0;
                        for(var i = 0; i < Taps; i++)
                        {
                            sum += filter[i] * recent[(fine + (ulong)i) % Taps];
                        }
                        Emit(sum);
                    }
                }
                if(now > last)
                {
                    area += level * (now - last);
                    last = now;
                }
                change?.Invoke();
                level = port + levels.Sum();
                foreach(var reader in readers)
                {
                    level += reader();
                }
            }
        }

        private void Emit(double value)
        {
            if(blockSteady)
            {
                filtered = decay * (filtered + value - previous);
                previous = value;
                value = filtered;
            }
            ring[produced % Capacity] = (short)Math.Max(-32767, Math.Min(32767, Math.Round(value * 32767)));
            produced++;
        }

        private ulong Now => machine.ClockSource.CurrentValue.Ticks;

        private ulong produced;
        private ulong fine;
        private ulong last;
        private double area;
        private double level;
        private double port;
        private double previous;
        private double filtered;
        private readonly ulong origin;
        private readonly double decay;
        private readonly bool blockSteady;
        private readonly uint sampleRate;
        private readonly uint fineRate;
        private readonly double[] filter = new double[Taps];
        private readonly double[] recent = new double[Taps];
        private readonly short[] ring = new short[Capacity];
        private readonly List<double> levels = new List<double>();
        private readonly List<Func<double>> readers = new List<Func<double>>();
        private readonly IMachine machine;
        private readonly object sync = new object();

        private const uint Capacity = 65536;
        private const int Oversampling = 8;
        private const int Taps = 128;
        private const double Cutoff = 0.42 / Oversampling;   // of the fine rate
        private const long RingOffset = 0x10000;
    }
}
