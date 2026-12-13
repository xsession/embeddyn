// The hands and eyes of a board's parts: sets knobs, pots and sensors from the host and reads back where servos, motors
// and relays are. Every slot is a float32. Not hardware the firmware can see.
//
//   boardIO: Miscellaneous.BoardIO @ sysbus 0xF0E00000
//       outputs: "sysbus.servo1.Angle; sysbus.fan.Speed*0.1"
//       inputs: "adc sysbus.adc1 5; turn sysbus.knob; set sysbus.i2c1.baro.Pressure*100"
//
// Output i is read at 4 i: a number or on/off property, times a scale. Input i is written at 0x800 + 4 i:
//   adc <converter> <channel>      volts on an ADC input, whatever way the converter's model takes them
//   turn <encoder>                 the knob's position in detents; the encoder clicks its way there
//   set <peripheral>.<property>    a property, times a scale
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;

using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.Sensor;

namespace Antmicro.Renode.Peripherals.Miscellaneous
{
    public sealed class BoardIO : IDoubleWordPeripheral, IKnownSize
    {
        public BoardIO(IMachine machine, string outputs = "", string inputs = "")
        {
            this.machine = machine;
            // the parts may be created after this one: they are looked up at the first use
            readers = Parts(outputs).Select(x => new Lazy<Func<double>>(() => Try(() => Reader(x), () => double.NaN))).ToArray();
            writers = Parts(inputs).Select(x => new Lazy<Action<double>>(() => Try(() => Writer(x), value => {}))).ToArray();
            written = new uint[writers.Length];
        }

        public uint ReadDoubleWord(long offset)
        {
            if(offset >= InputsOffset)
            {
                var slot = (offset - InputsOffset) / 4;
                return slot < written.Length ? written[slot] : 0;
            }
            var index = offset / 4;
            return index < readers.Length ? (uint)BitConverter.SingleToInt32Bits((float)readers[index].Value()) : 0;
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            var slot = (offset - InputsOffset) / 4;
            if(offset < InputsOffset || slot >= writers.Length)
            {
                return;
            }
            written[slot] = value;
            try
            {
                writers[slot].Value(BitConverter.Int32BitsToSingle((int)value));
            }
            catch(Exception e)
            {
                this.Log(LogLevel.Warning, "board input {0}: {1}", slot, (e.InnerException ?? e).Message);
            }
        }

        public void Reset()
        {
        }

        public long Size => 0x1000;

        private T Try<T>(Func<T> make, T otherwise)
        {
            try
            {
                return make();
            }
            catch(ConstructionException e)
            {
                this.Log(LogLevel.Error, "{0}", e.Message);
                return otherwise;
            }
        }

        private static IEnumerable<string> Parts(string text) =>
            text.Split(new[] { ';' }, StringSplitOptions.RemoveEmptyEntries).Select(x => x.Trim()).Where(x => x != "");

        private Func<double> Reader(string text)
        {
            var property = Property(ref text, out var owner, out var scale);
            if(!property.CanRead)
            {
                throw new ConstructionException($"board output {text}: the property cannot be read");
            }
            return () => scale * Convert.ToDouble(property.GetValue(owner, null), CultureInfo.InvariantCulture);
        }

        private Action<double> Writer(string text)
        {
            var words = text.Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
            switch(words[0])
            {
            case "adc":
                if(words.Length != 3 || !int.TryParse(words[2], out var channel))
                {
                    throw new ConstructionException($"board input '{text}': expected 'adc <converter> <channel>'");
                }
                return Volts(Find(words[1]), channel, text);
            case "turn":
            {
                var encoder = Find(words[1]);
                var turn = encoder.GetType().GetMethod("Turn", new[] { typeof(int) })
                    ?? throw new ConstructionException($"board input '{text}': {words[1]} is not a rotary encoder");
                var position = 0;
                return value =>
                {
                    var wanted = (int)Math.Round(value);
                    if(wanted != position)
                    {
                        turn.Invoke(encoder, new object[] { wanted - position });
                        position = wanted;
                    }
                };
            }
            case "set":
            {
                var rest = text.Substring(3).Trim();
                var property = Property(ref rest, out var owner, out var scale);
                if(!property.CanWrite)
                {
                    throw new ConstructionException($"board input '{text}': the property cannot be set");
                }
                return value => property.SetValue(owner, Convert.ChangeType(value * scale, property.PropertyType, CultureInfo.InvariantCulture), null);
            }
            default:
                throw new ConstructionException($"board input '{text}': expected adc, turn or set");
            }
        }

        private Action<double> Volts(IPeripheral converter, int channel, string text)
        {
            if(converter is IADC adc)
            {
                return volts => adc.SetVoltage((uint)Math.Max(0, Math.Round(volts * 1e6)), channel);
            }
            var method = converter.GetType().GetMethods().FirstOrDefault(m => (m.Name == "SetVoltage" || m.Name == "SetChannelVoltage")
                && m.GetParameters().Length == 2 && m.GetParameters()[1].ParameterType == typeof(double))
                ?? throw new ConstructionException($"board input '{text}': the converter's model takes no voltages");
            var first = Convert.ChangeType(channel, method.GetParameters()[0].ParameterType);
            return volts => method.Invoke(converter, new[] { first, (object)volts });
        }

        private System.Reflection.PropertyInfo Property(ref string text, out IPeripheral owner, out double scale)
        {
            scale = 1.0;
            var star = text.IndexOf('*');
            if(star > 0)
            {
                scale = double.Parse(text.Substring(star + 1), CultureInfo.InvariantCulture);
                text = text.Substring(0, star).Trim();
            }
            var dot = text.LastIndexOf('.');
            if(dot <= 0)
            {
                throw new ConstructionException($"board slot '{text}': expected <peripheral>.<property>");
            }
            owner = Find(text.Substring(0, dot));
            return owner.GetType().GetProperty(text.Substring(dot + 1))
                ?? throw new ConstructionException($"board slot '{text}': no property {text.Substring(dot + 1)}");
        }

        private IPeripheral Find(string name)
        {
            if(!machine.TryGetByName(name, out IPeripheral found))
            {
                throw new ConstructionException($"board slot: no peripheral {name}");
            }
            return found;
        }

        private readonly Lazy<Func<double>>[] readers;
        private readonly Lazy<Action<double>>[] writers;
        private readonly uint[] written;
        private readonly IMachine machine;

        private const long InputsOffset = 0x800;
    }
}
