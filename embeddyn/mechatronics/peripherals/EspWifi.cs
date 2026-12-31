// The Wi-Fi MACs of the ESP32 (0x3FF73000 .. 0x3FF75FFF) and the ESP8266 (0x3FF20000 .. 0x3FF21FFF), as Espressif's own drivers use
// them: receive descriptors, transmit slots with acknowledgement, address filters, clocks (TSF), the table of keys. Needs RadioAir.cs.
// See esp32-radio.repl and esp8266-radio.repl for how to put them in place of the stubs of the platform.
//
// The registers are not in Espressif's manuals. What is here was read from what the driver libraries do with them. Not modelled: block
// acknowledgement (A-MPDU), channel state information, monitor mode with damaged frames, power saving of the radio itself. Protected
// frames travel in the clear between emulated radios, marked with their key: a receiver without that key gets nothing.
using System;
using System.Collections.Generic;
using System.Linq;

using Antmicro.Renode.Core;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.ESP8266;

namespace Antmicro.Renode.Peripherals.Wireless
{
    /// <summary>802.11 rates and frame lengths, shared by the ESP32 and the ESP8266.</summary>
    public static class WifiRate
    {
        // the chips' rate code: 0..3 long preamble 1, 2, 5.5, 11; 5..7 short 2, 5.5, 11; 8..15 OFDM; 16.. MCS0..7
        public static double Mbit(int code) =>
            code < 16 ? new[] { 1, 2, 5.5, 11, 1, 2, 5.5, 11, 48, 24, 12, 6, 54, 36, 18, 9 }[code] : new[] { 6.5, 13, 19.5, 26, 39, 52, 58.5, 65 }[code & 7];

        public static double Sensitivity(int code) =>
            code < 16 ? new[] { -98.0, -95, -92, -89, -98, -95, -92, -89, -77, -85, -90, -93, -75, -81, -88, -92 }[code]
                      : new[] { -92.0, -89, -86, -83, -80, -76, -74, -72 }[code & 7];

        public static double Seconds(int code, int bytes) =>
            (code < 8 ? code < 4 ? 192e-6 : 96e-6 : code < 16 ? 20e-6 : 36e-6) + bytes * 8 / (Mbit(code) * 1e6);
    }

    /// <summary>What the MACs of both chips have in common.</summary>
    public abstract class EspWifiMac : EspRadioBase, IDoubleWordPeripheral, IKnownSize
    {
        protected EspWifiMac(IMachine machine) : base(machine)
        {
            Irq = new GPIO();
        }

        public GPIO Irq { get; }
        public abstract long Size { get; }
        public override AirKind AirKind => AirKind.Wifi;

        /// <summary>MHz, from the synthesizer.</summary>
        public double Frequency { get; set; } = 2412;
        public int Channel => Frequency > 2480 ? 14 : (int)Math.Round((Frequency - 2407) / 5);
        public double TxPower { get; set; } = 17;
        public bool Trace { get; set; }
        public ulong Sent { get; private set; }
        public ulong Received { get; private set; }
        public ulong Dropped { get; private set; }

        public override void Reset()
        {
            regs.Clear();
            status = 0;
            rxNext = rxLast = 0;
            generation++;
            Array.Clear(tsfOffset, 0, tsfOffset.Length);
            waiting.Clear();
            Irq.Set(false);
        }

        public abstract uint ReadDoubleWord(long offset);
        public abstract void WriteDoubleWord(long offset, uint value);

        public override bool Listens(AirFrame frame) => rxNext != 0 && ReceiverOn && Math.Abs(frame.Frequency - Frequency) < 3;

        public override bool Acknowledges(AirFrame frame) => Enumerable.Range(0, Interfaces).Any(i => Mine(i, frame.Data));

        public override void Hear(AirFrame frame, int rssi) => After(Math.Max(1e-6, frame.End - Now), () =>
        {
            lock(sync)
            {
                var data = frame.Data;
                if(data.Length < 24 || !Listens(frame))
                {
                    return;
                }
                var group = (data[4] & 1) != 0;
                var match = 0;
                var network = 0;
                for(var i = 0; i < Interfaces; i++)
                {
                    match |= (group ? Group(i, data) : Mine(i, data)) ? 1 << i : 0;
                    network |= IsNetwork(i, data) ? 1 << i : 0;
                }
                if(match == 0)
                {
                    return;
                }
                if((data[1] & 0x40) != 0 && !Opens(frame.Key) || !Store(Record(frame, rssi, match, network, group)))
                {
                    Dropped++;
                    return;
                }
                Received++;
                status |= ReceiveBits;
                Update();
            }
        });

        // -- what differs -------------------------------------------------------------------------------------------------------------
        protected abstract int Interfaces { get; }
        protected abstract bool ReceiverOn { get; }
        protected abstract uint ReceiveBits { get; }
        protected abstract uint InterruptMask { get; }
        protected abstract long Own(int i);                          // registers of our own address, and of the network's
        protected abstract long Network(int i);
        protected abstract uint KeysInUse { get; }
        protected abstract long KeyTable { get; }
        protected abstract byte[] Record(AirFrame frame, int rssi, int match, int network, bool group);
        protected abstract void Finished(int slot, bool success);
        protected virtual bool CanFinish => true;

        // -- sending ------------------------------------------------------------------------------------------------------------------
        protected void Launch(int slot, int rate, uint descriptor, int length)
        {
            var data = Gather(descriptor, length);
            if(data == null)
            {
                this.Log(LogLevel.Warning, "Transmit slot {0} without a frame (descriptor {1:X8}, {2} bytes)", slot, descriptor, length);
                data = new byte[24];
            }
            waiting.Add(new Pending { Slot = slot, Rate = rate, Data = data, Born = generation });
            if(waiting.Count == 1)
            {
                After(34e-6 + Dice.Next(0, 16) * 9e-6, Contend);
            }
        }

        // listen before talk: wait until the others are quiet, then a random number of slots
        private void Contend()
        {
            lock(sync)
            {
                if(waiting.Count == 0 || waiting[0].Born != generation)
                {
                    waiting.Clear();
                    return;
                }
                var free = Air == null ? Now : Air.BusyUntil(this, Now, Frequency, 20);
                if(free > Now)
                {
                    After(free - Now + 34e-6 + Dice.Next(0, 16) * 9e-6, Contend);
                    return;
                }
                var one = waiting[0];
                var data = one.Data;
                var kind = data[0] & 0xFC;
                if(kind == 0x80 || kind == 0x50)                     // beacon, probe response: the hardware puts the time in
                {
                    var tsf = BitConverter.GetBytes(Tsf(1));
                    Array.Copy(tsf, 0, data, 24, Math.Min(8, data.Length - 24));
                }
                var wants = (data[4] & 1) == 0 && (kind & 0x0C) != 4;
                var seconds = WifiRate.Seconds(one.Rate, data.Length + 4);
                if(Trace)
                {
                    this.Log(LogLevel.Info, "sends {0} bytes, rate {1}, channel {2}: {3}", data.Length, one.Rate, Channel,
                        BitConverter.ToString(data, 0, Math.Min(48, data.Length)));
                }
                var acknowledged = Air != null && Air.Send(this, machine, new AirFrame
                {
                    Kind = AirKind.Wifi, Data = data, Frequency = Frequency, Bandwidth = 20, Power = TxPower, Rate = one.Rate,
                    Sensitivity = WifiRate.Sensitivity(one.Rate), Start = Now, End = Now + seconds,
                    Key = (data[1] & 0x40) != 0 ? KeyFor(data) : null,
                }, wants);
                Sent++;
                After(seconds + (wants ? 50e-6 + 100e-6 : 1e-6), () => Done(one, !wants || acknowledged));
            }
        }

        private void Done(Pending one, bool success)
        {
            lock(sync)
            {
                if(one.Born != generation)
                {
                    return;
                }
                if(!CanFinish)                                       // the driver has not taken the last result yet
                {
                    After(20e-6, () => Done(one, success));
                    return;
                }
                waiting.Remove(one);
                Finished(one.Slot, success);
                Update();
                if(waiting.Count > 0)
                {
                    After(34e-6 + Dice.Next(0, 16) * 9e-6, Contend);
                }
            }
        }

        // the frame has its full length on the air: the hardware adds the check of a protected frame behind what the driver gave
        private byte[] Gather(uint descriptor, int length)
        {
            var data = new List<byte>();
            for(var n = 0; n < 16 && descriptor >= 0x3FF80000 && data.Count < length; n++)
            {
                var word = Word(descriptor);
                data.AddRange(machine.SystemBus.ReadBytes(Word(descriptor + 4), (int)(word >> 12) & 0xFFF));
                if((word & 1u << 30) != 0)
                {
                    break;
                }
                descriptor = Word(descriptor + 8);
            }
            return length < 10 || data.Count < 10 ? null : data.Concat(new byte[Math.Max(0, length - data.Count)]).Take(length).ToArray();
        }

        // -- receiving ----------------------------------------------------------------------------------------------------------------
        private bool Store(byte[] record)
        {
            var at = rxNext;
            var need = record.Length;
            for(; need > 0; at = Word(at + 8))                       // is there room for all of it?
            {
                if(at == 0)
                {
                    return false;
                }
                need -= (int)(Word(at) & 0xFFF);
            }
            for(var from = 0; from < record.Length;)
            {
                var word = Word(rxNext);
                var size = (int)(word & 0xFFF);
                var count = Math.Min(size, record.Length - from);
                machine.SystemBus.WriteBytes(record, Word(rxNext + 4), from, count);
                from += count;
                // the length counts in words
                word = (word & 0x7F000FFF) | (uint)((count + 3) & ~3) << 12 | (from >= record.Length ? 1u << 30 : 0);
                machine.SystemBus.WriteDoubleWord(rxNext, word);
                rxLast = rxNext;
                rxNext = Word(rxNext + 8);
            }
            return true;
        }

        private bool Mine(int i, byte[] data)
        {
            var high = Reg(Own(i) + 0x24 - OwnMaskShift);
            var mask = Reg(Own(i) + 0x20 - OwnMaskShift);
            return (high & 0x10000) != 0 && ((BitConverter.ToUInt32(data, 4) ^ Reg(Own(i))) & mask) == 0
                && ((BitConverter.ToUInt16(data, 8) ^ Reg(Own(i) + 4)) & high & 0xFFFF) == 0;
        }

        protected abstract int OwnMaskShift { get; }                 // the masks are 0x20 (ESP32) or 0x10 (ESP8266) behind the addresses

        private bool IsNetwork(int i, byte[] data)
        {
            var at = NetworkAt(data);
            return BitConverter.ToUInt32(data, at) == Reg(Network(i)) && BitConverter.ToUInt16(data, at + 4) == (Reg(Network(i) + 4) & 0xFFFF);
        }

        private static int NetworkAt(byte[] data) => (data[0] & 0x0C) == 8 ? (data[1] & 2) != 0 ? 10 : (data[1] & 1) != 0 ? 4 : 16 : 16;

        // broadcast and multicast: of our own network, of nobody's (ESP-NOW), or of all while no network is chosen
        private bool Group(int i, byte[] data) =>
            (Reg(Own(i) + 0x24 - OwnMaskShift) & 0x10000) != 0
            && ((Reg(Network(i) + 0x24 - OwnMaskShift) & 0x10000) == 0 || (data[0] & 0xFC) == 0x40
                || BitConverter.ToUInt32(data, NetworkAt(data)) == 0xFFFFFFFF || IsNetwork(i, data));

        // -- keys: 25 entries of 40 bytes: address, its last bytes with flags, 32 bytes of key ----------------------------------------
        private string KeyFor(byte[] data)
        {
            var group = (data[4] & 1) != 0;
            var index = data.Length > 27 ? data[24 + ((data[0] & 0x8C) == 0x88 ? 2 : 0) + 3] >> 6 : 0;
            foreach(var at in Keys)
            {
                var peer = BitConverter.ToUInt32(data, 4) == Reg(at) && BitConverter.ToUInt16(data, 8) == (Reg(at + 4) & 0xFFFF);
                if(group ? Reg(at + 4) >> 30 == index && index != 0 : peer)
                {
                    return Key(at);
                }
            }
            // to the network: its access point is the third address for the sender's own table when the frame goes to somebody behind it
            return null;
        }

        private bool Opens(string key) => key != null && Keys.Any(at => Key(at) == key);
        private IEnumerable<long> Keys => Enumerable.Range(0, 25).Where(n => (KeysInUse & 1u << n) != 0).Select(n => KeyTable + 40 * n);
        private string Key(long at) => string.Join("", Enumerable.Range(2, 4).Select(k => Reg(at + 4 * k).ToString("X8")));

        protected long Micros => (long)(Now * 1e6);
        protected ulong Tsf(int i) => (ulong)(Micros + tsfOffset[i]);
        protected uint Reg(long offset) => regs.TryGetValue(offset, out var value) ? value : 0;
        protected uint Word(uint address) => address == 0 ? 0 : machine.SystemBus.ReadDoubleWord(address);
        protected void Update() => Irq.Set((status & InterruptMask) != 0);
        protected uint Noise => (uint)Dice.Next() ^ ((uint)Dice.Next() << 16);
        protected static void Put(byte[] data, int at, uint value) => Array.Copy(BitConverter.GetBytes(value), 0, data, at, 4);

        private sealed class Pending { public int Slot, Rate, Born; public byte[] Data; }

        protected uint status, rxNext, rxLast;
        protected readonly long[] tsfOffset = new long[3];
        protected readonly Dictionary<long, uint> regs = new Dictionary<long, uint>();
        protected readonly object sync = new object();
        private int generation;
        private readonly List<Pending> waiting = new List<Pending>();
    }

    /// <summary>The analog block (0x3FF4E000) with the synthesizer both radios share: it locks at once, and tells the MAC its frequency.</summary>
    public sealed class Esp32Synthesizer : ESP8266_Registers
    {
        public Esp32Synthesizer(IMachine machine, Esp32Wifi wifi) : base(machine, 0x1000)
        {
            this.wifi = wifi;
        }

        // 0xC4: the synthesizer has locked; 0x4C: the comparator of the DC calibration is done (its answer goes up and down)
        protected override uint Read(long offset) =>
            offset == 0xC4 ? base.Read(offset) | 0x80000000
            : offset == 0x4C ? base.Read(offset) & 0x3FFFFFFF | 0x01000000 | (uint)(++turns & 3) << 30
            : base.Read(offset);

        protected override void Write(long offset, uint value)
        {
            base.Write(offset, value);
            if(offset == 0xC4 && (value & 0xFF) >= 24)
            {
                centre = 2400 + (value & 0xFF) / 2.0;
                Tune();
            }
            else if(offset == 0xFF8)                                 // from our boot ROM, see there
            {
                upper = value != 0;
                Tune();
            }
        }

        /// <summary>A network of 40 MHz has its beacons, and all that this model sends, in the main 20 MHz: 10 MHz beside the centre.</summary>
        internal void Tune(bool? wide = null)
        {
            this.wide = wide ?? this.wide;
            wifi.Frequency = centre + (!this.wide ? 0 : upper ? 10 : -10);
        }

        private double centre = 2412;
        private bool wide, upper;

        private uint turns;
        private readonly Esp32Wifi wifi;
    }

    public sealed class Esp32Wifi : EspWifiMac
    {
        public Esp32Wifi(IMachine machine) : base(machine)
        {
        }

        public override long Size => 0x3000;

        public override void Reset()
        {
            base.Reset();
            complete = 0;
        }

        public override uint ReadDoubleWord(long offset)
        {
            lock(sync)
            {
                switch(offset)
                {
                case 0x0084: return Reg(offset) & ~1u;
                case 0x008C: return rxNext == 0 ? 0x3FF00000 : rxNext;
                case 0x0090: return rxLast;
                case 0x0C00: return (uint)Micros;
                case 0x0C48: return status;
                case 0x0CC0: return 0;                               // no slot timed out, no collision inside the chip
                case 0x0CC8: return complete;
                case 0x0D24: return Reg(offset) | 1;                 // the MAC is out of reset
                case 0x2014: return (uint)Tsf(0);
                case 0x2018: return (uint)(Tsf(0) >> 32);
                case 0x2054: return (uint)Tsf(1);
                case 0x2058: return (uint)(Tsf(1) >> 32);
                case 0x2090: return (uint)Tsf(2);
                case 0x2094: return (uint)(Tsf(2) >> 32);
                case 0x2144: return Noise;
                default: return Reg(offset);
                }
            }
        }

        public override void WriteDoubleWord(long offset, uint value)
        {
            lock(sync)
            {
                regs[offset] = value;
                switch(offset)
                {
                case 0x0084:
                    if((value & 1) != 0 && rxNext == 0 && rxLast != 0)
                    {
                        rxNext = Word(rxLast + 8);                   // the driver put descriptors behind the last one
                    }
                    break;
                case 0x0088:
                    rxNext = value;
                    break;
                case 0x0C40:
                    Update();
                    break;
                case 0x0C4C:
                    status &= ~value;
                    Update();
                    break;
                case 0x0CC4:
                    complete &= ~value;
                    break;
                case 0x2010:
                    for(var i = 0; i < 3; i++)                       // 0x40, 0x80, 0x100: load the clock
                    {
                        if((value & (0x40u << i)) != 0)
                        {
                            var at = new long[] { 0x2024, 0x2060, 0x209C }[i];
                            tsfOffset[i] = (long)(Reg(at) | (ulong)Reg(at + 4) << 32) - Micros;
                        }
                    }
                    break;
                }
                for(var slot = 0; slot < 6; slot++)
                {
                    if(offset == 0x0D20 - 8 * slot && (value & 0xC0000000) == 0xC0000000)
                    {
                        var plcp1 = Reg(0x1258 - 0x3C * slot);
                        var rate = (int)(plcp1 >> 12) & 0x1F;
                        if((plcp1 & 1u << 25) != 0)
                        {
                            rate = 16 | (rate & 7);
                        }
                        Launch(slot, rate, 0x3FF00000 | (value & 0xFFFFF), (int)(plcp1 & 0xFFF) - 4);
                    }
                }
            }
        }

        protected override int Interfaces => 3;                      // station, access point, NAN
        protected override bool ReceiverOn => (Reg(0x0CB8) & 0x1000) == 0;
        protected override uint ReceiveBits => 0x01000004;
        protected override uint InterruptMask => Reg(0x0C40);
        protected override long Own(int i) => 0x40 + 8 * i;
        protected override long Network(int i) => 8 * i;
        protected override int OwnMaskShift => 0;
        protected override uint KeysInUse => Reg(0x0814);
        protected override long KeyTable => 0x1400;

        // 28 bytes in front of the frame, and the frame check behind it
        private const int NoiseFloor = 96;         // the hardware counts the strength from here, the driver takes it off again

        protected override byte[] Record(AirFrame frame, int rssi, int match, int network, bool group)
        {
            var data = frame.Data;
            var legacy = frame.Rate < 16;
            var record = new byte[28 + data.Length + 4];
            Put(record, 0, (uint)(byte)(rssi + NoiseFloor) | (uint)(legacy ? frame.Rate : 11) << 8 | (legacy ? 0u : 1u << 14) | (uint)match << 28);
            Put(record, 4, legacy ? 0u : (uint)(frame.Rate & 7));
            Put(record, 8, 0xA1u | (uint)Channel << 16);
            Put(record, 12, (uint)Micros);
            Put(record, 24, (uint)(data.Length + 4));
            Array.Copy(data, 0, record, 28, data.Length);
            return record;
        }

        protected override void Finished(int slot, bool success)
        {
            regs[0x1270 - 0x3C * slot] = success ? 0 : 5u << 12;     // 5: no acknowledgement came
            regs[0x0D20 - 8 * slot] = Reg(0x0D20 - 8 * slot) & 0x3FFFFFFF;
            complete |= 1u << slot;
            status |= 0x80;
        }

        private uint complete;
    }

    /// <summary>The part of the ESP32's baseband at 0x3FF5C000: plain registers, of which one tells 40 MHz from 20.</summary>
    public sealed class Esp32Baseband : ESP8266_Registers
    {
        public Esp32Baseband(IMachine machine, Esp32Synthesizer synthesizer) : base(machine, 0x1000)
        {
            this.synthesizer = synthesizer;
        }

        protected override void Write(long offset, uint value)
        {
            base.Write(offset, value);
            if(offset == 0x450)
            {
                synthesizer.Tune((value & 0xC) != 0);
            }
        }

        private readonly Esp32Synthesizer synthesizer;
    }

    /// <summary>The baseband of the ESP8266 (0x60009800 .. 0x60009FFF): the last step of tuning writes a number for the channel to 0x60009B14.</summary>
    public sealed class Esp8266Baseband : ESP8266_Registers
    {
        public Esp8266Baseband(IMachine machine, Esp8266Wifi wifi) : base(machine, 0x800)
        {
            this.wifi = wifi;
        }

        protected override void Write(long offset, uint value)
        {
            base.Write(offset, value);
            if(offset == 0x314)
            {
                var number = (int)((value >> 17) - 0x5208 & 0x7FFF);
                var nearest = Enumerable.Range(0, 14).OrderBy(i => Math.Abs(Numbers[i] - number)).First();
                if(Math.Abs(Numbers[nearest] - number) < 12)
                {
                    wifi.Frequency = nearest == 13 ? 2484 : 2412 + 5 * nearest;
                }
            }
        }

        private static readonly int[] Numbers = { 737, 692, 647, 602, 558, 514, 470, 426, 382, 339, 295, 252, 209, 106 };
        private readonly Esp8266Wifi wifi;
    }

    public sealed class Esp8266Wifi : EspWifiMac
    {
        public Esp8266Wifi(IMachine machine) : base(machine)
        {
        }

        public override long Size => 0x2000;

        public override void Reset()
        {
            base.Reset();
            result = 0;
            alarm[0]++;
            alarm[1]++;
        }

        public override uint ReadDoubleWord(long offset)
        {
            lock(sync)
            {
                switch(offset)
                {
                case 0x0014: return rxLast;
                case 0x001C: return rxNext;
                case 0x0C00: return (uint)Micros;
                case 0x0C20: return status;
                case 0x0C84: return result;
                case 0x0E44: return Noise;
                case 0x1004: return (uint)Tsf(0);
                case 0x1008: return (uint)(Tsf(0) >> 32);
                case 0x1048: return (uint)Tsf(1);
                case 0x104C: return (uint)(Tsf(1) >> 32);
                case 0x10FC: return (uint)Micros;                    // when the last frame came
                default: return Reg(offset);
                }
            }
        }

        public override void WriteDoubleWord(long offset, uint value)
        {
            lock(sync)
            {
                regs[offset] = value;
                switch(offset)
                {
                case 0x0008:
                    rxNext = value;
                    break;
                case 0x0C18:
                    Update();
                    break;
                case 0x0C24:
                    status &= ~value;
                    Update();
                    break;
                case 0x1018:
                    tsfOffset[0] = (long)((Tsf(0) & 0xFFFFFFFF00000000) | value) - Micros;
                    Arm(0);
                    break;
                case 0x101C:
                    tsfOffset[0] = (long)((Tsf(0) & 0xFFFFFFFF) | (ulong)value << 32) - Micros;
                    Arm(0);
                    break;
                case 0x105C:
                    tsfOffset[1] = (long)((Tsf(1) & 0xFFFFFFFF00000000) | value) - Micros;
                    Arm(1);
                    break;
                case 0x1060:
                    tsfOffset[1] = (long)((Tsf(1) & 0xFFFFFFFF) | (ulong)value << 32) - Micros;
                    Arm(1);
                    break;
                case 0x1098:
                case 0x109C:
                case 0x10A0:
                    Arm(0);
                    break;
                case 0x10C8:
                case 0x10CC:
                case 0x10D0:
                    Arm(1);
                    break;
                }
                for(var slot = 0; slot < 11; slot++)
                {
                    if(offset == 0x0DC4 - 24 * slot && (value & 0xC0000000) == 0xC0000000)
                    {
                        var plcp1 = Reg(0x0DC8 - 24 * slot);
                        var rate = (int)(plcp1 >> 12) & 0xF;
                        if((plcp1 & 1u << 24) != 0)
                        {
                            rate = 16 | (rate & 7);
                        }
                        Launch(slot, rate, 0x3FFC0000 | (value & 0x3FFFF), (int)(plcp1 & 0xFFF) - 4);
                    }
                }
            }
        }

        protected override int Interfaces => 2;
        protected override bool ReceiverOn => true;
        protected override uint ReceiveBits => 0x104;
        protected override uint InterruptMask => Reg(0x0C18);
        protected override long Own(int i) => 0x0C48 + 8 * i;
        protected override long Network(int i) => 0x0C28 + 8 * i;
        protected override int OwnMaskShift => 0x10;
        protected override uint KeysInUse => Reg(0x080C);
        protected override long KeyTable => 0x1400;
        protected override bool CanFinish => (status & 0x80000) == 0;

        // 12 bytes in front of the frame
        protected override byte[] Record(AirFrame frame, int rssi, int match, int network, bool group)
        {
            var data = frame.Data;
            var legacy = frame.Rate < 16;
            var length = (uint)(data.Length + 4);
            var record = new byte[12 + data.Length + 4];
            for(var i = 0; i < Interfaces; i++)                      // no network chosen (scanning): all of them match
            {
                network |= (Reg(Own(i) + 0x14) & 0x10000) != 0 && (Reg(Network(i) + 0x14) & 0x10000) == 0 ? 1 << i : 0;
            }
            Put(record, 0, (uint)(byte)(rssi + 96) | (uint)(legacy ? frame.Rate : 11) << 8 | (group ? 1u << 12 : 0) | (legacy ? length << 16 : 1u << 14)
                | (group ? 0 : (uint)match << 28) | (uint)network << 30);
            Put(record, 4, legacy ? 0u : (uint)(frame.Rate & 7) | length << 8);
            Put(record, 8, (uint)Channel << 16);
            Array.Copy(data, 0, record, 12, data.Length);
            return record;
        }

        protected override void Finished(int slot, bool success)
        {
            result = (uint)slot << 8 | (success ? 0 : 5u << 28);
            regs[0x0DC4 - 24 * slot] = Reg(0x0DC4 - 24 * slot) & 0x3FFFFFFF;
            status |= 0x80000;
        }

        // the two alarms on the TSF clocks: beacons, and the driver's own timers
        private void Arm(int i)
        {
            var control = 0x1098 + 0x30 * i;
            var run = ++alarm[i];
            if((Reg(control) & 0x80000000) == 0)
            {
                return;
            }
            var wait = (long)(((ulong)Reg(control + 8) << 32 | Reg(control + 4)) - Tsf(i));
            After(Math.Max(1, wait) * 1e-6, () =>
            {
                lock(sync)
                {
                    if(run == alarm[i])
                    {
                        status |= i == 0 ? 1u << 27 : 1u << 26;
                        Update();
                    }
                }
            });
        }

        private uint result;
        private readonly int[] alarm = new int[2];
    }
}
