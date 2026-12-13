// What a microphone hears: plays samples from the host into the machine, one per sample period of virtual time. The
// front end (adapters/renode_sound.py) writes the samples over the bus before each step. Not hardware.
//
//   microphone: Sound.AudioFeed @ sysbus 0xF0C00000
//       targets: "sysbus.adc1 5"
//       bias: 1.65          // volts at the output of the microphone amplifier in silence
//       swing: 1.65         // volts at full scale
//
// A target takes volts and is one of
//   "sysbus.adc1 5"                       channel 5 of an ADC that takes voltages (IADC)
//   "sysbus.codec.Input*0.5"              a property, times a scale
//   "sysbus.adc0.SetChannelVoltage(2)"    a method with its leading arguments
// The firmware (or a DMA channel) may also read the present sample, signed 16 bits, from offset 0x20.
//
// Layout (little-endian words): 0x00 magic "MICR", 0x04 sample rate, 0x08 samples waiting, 0x0C ring capacity in
// samples, 0x10 samples played, 0x14 write: samples written to the ring so far, 0x20 the present sample, 0x10000 the
// ring (sample n at 2 * (n % capacity)).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;

using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.Sensor;
using Antmicro.Renode.Peripherals.Timers;

namespace Antmicro.Renode.Peripherals.Sound
{
    public sealed class AudioFeed : IDoubleWordPeripheral, IWordPeripheral, IBytePeripheral, IKnownSize
    {
        public AudioFeed(IMachine machine, string targets = "", uint sampleRate = 16000, double bias = 1.65, double swing = 1.65)
        {
            if(sampleRate < 1000 || sampleRate > 192000)
            {
                throw new ConstructionException("sampleRate must be between 1000 and 192000.");
            }
            this.machine = machine;
            this.sampleRate = sampleRate;
            this.bias = bias;
            this.swing = swing;
            foreach(var text in targets.Split(new[] { ',', ';' }, StringSplitOptions.RemoveEmptyEntries).Select(x => x.Trim()).Where(x => x != ""))
            {
                AddTarget(text);
            }
            timer = new LimitTimer(machine.ClockSource, sampleRate, this, "sample", limit: 1, enabled: false, eventEnabled: true);
            timer.LimitReached += Play;
        }

        public void Reset()
        {
        }

        public uint ReadDoubleWord(long offset)
        {
            switch(offset)
            {
            case 0x00:
                return 0x5243494D;                     // "MICR"
            case 0x04:
                return sampleRate;
            case 0x08:
                return written - played;
            case 0x0C:
                return Capacity;
            case 0x10:
                return played;
            case 0x20:
                return (ushort)sample;
            }
            return 0;
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            if(offset == 0x14)
            {
                written = value;
                timer.Enabled = written != played;
            }
            else if(offset >= RingOffset)
            {
                WriteWord(offset, (ushort)value);
                WriteWord(offset + 2, (ushort)(value >> 16));
            }
        }

        public ushort ReadWord(long offset) => (ushort)ReadDoubleWord(offset);

        public void WriteWord(long offset, ushort value)
        {
            if(offset >= RingOffset)
            {
                ring[((offset - RingOffset) >> 1) % Capacity] = (short)value;
            }
        }

        public byte ReadByte(long offset) => (byte)(ReadDoubleWord(offset & ~3L) >> (int)(8 * (offset & 3)));

        public void WriteByte(long offset, byte value)
        {
            if(offset >= RingOffset)
            {
                var index = ((offset - RingOffset) >> 1) % Capacity;
                var old = (ushort)ring[index];
                ring[index] = (short)((offset & 1) == 0 ? (old & 0xFF00) | value : (old & 0x00FF) | (value << 8));
            }
        }

        public long Size => RingOffset + 2 * Capacity;

        private void Play()
        {
            if(played == written)
            {
                timer.Enabled = false;                 // the host has nothing more: the last level stays
                return;
            }
            sample = ring[played % Capacity];
            played++;
            var volts = bias + swing * sample / 32768.0;
            foreach(var writer in writers)
            {
                writer(volts);
            }
        }

        private void AddTarget(string text)
        {
            var scale = 1.0;
            var star = text.IndexOf('*');
            if(star > 0)
            {
                scale = double.Parse(text.Substring(star + 1), CultureInfo.InvariantCulture);
                text = text.Substring(0, star).Trim();
            }
            var space = text.IndexOf(' ');
            if(space > 0 && int.TryParse(text.Substring(space + 1).Trim(), out var channel))
            {
                var name = text.Substring(0, space);
                if(!(Find(name) is IADC adc))
                {
                    throw new ConstructionException($"audio target {text}: {name} is not an ADC that takes voltages");
                }
                writers.Add(volts => adc.SetVoltage((uint)Math.Max(0, Math.Round(volts * scale * 1e6)), channel));
                return;
            }
            string[] arguments = null;
            var open = text.IndexOf('(');
            if(open > 0 && text.EndsWith(")"))
            {
                arguments = text.Substring(open + 1, text.Length - open - 2).Split(new[] { ' ', ':' }, StringSplitOptions.RemoveEmptyEntries);
                text = text.Substring(0, open);
            }
            var dot = text.LastIndexOf('.');
            if(dot <= 0)
            {
                throw new ConstructionException($"audio target {text}: expected '<adc> <channel>', '<peripheral>.<property>' or '<peripheral>.<method>(<arguments>)'");
            }
            var owner = Find(text.Substring(0, dot));
            var member = text.Substring(dot + 1);
            if(arguments == null)
            {
                var property = owner.GetType().GetProperty(member);
                if(property == null || !property.CanWrite)
                {
                    throw new ConstructionException($"audio target {text}: no writable property {member}");
                }
                writers.Add(volts => property.SetValue(owner, Convert.ChangeType(volts * scale, property.PropertyType), null));
                return;
            }
            var method = owner.GetType().GetMethods().FirstOrDefault(m => m.Name == member && m.GetParameters().Length == arguments.Length + 1)
                ?? throw new ConstructionException($"audio target {text}: no method {member} with {arguments.Length + 1} arguments");
            var types = method.GetParameters().Select(p => p.ParameterType).ToArray();
            var call = arguments.Select((a, i) => Convert.ChangeType(a, types[i], CultureInfo.InvariantCulture)).Concat(new object[] { null }).ToArray();
            writers.Add(volts =>
            {
                call[call.Length - 1] = Convert.ChangeType(volts * scale, types[types.Length - 1]);
                method.Invoke(owner, call);
            });
        }

        private IPeripheral Find(string name)
        {
            if(!machine.TryGetByName(name, out IPeripheral found))
            {
                throw new ConstructionException($"audio target: no peripheral {name}");
            }
            return found;
        }

        private uint written;
        private uint played;
        private short sample;
        private readonly uint sampleRate;
        private readonly double bias;
        private readonly double swing;
        private readonly LimitTimer timer;
        private readonly short[] ring = new short[Capacity];
        private readonly List<Action<double>> writers = new List<Action<double>>();
        private readonly IMachine machine;

        private const uint Capacity = 65536;
        private const long RingOffset = 0x10000;
    }
}
