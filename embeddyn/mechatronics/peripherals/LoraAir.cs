// LoRa chips (SX1276/77/78/79) on the shared air of RadioAir.cs, and GPS receivers that know where their board is on it.
//
//   air AttachLora sysbus.spi3.lora "tracker"            a chip on its SPI bus, and its board's name
//   air Origin 47.4979 19.0402 110                       latitude, longitude and height of the place 0 0 0
//   air FollowGps sysbus.gps "tracker"                   the receiver reads the place of its board; x is east, y is north
//
// Include RadioAir.cs first. Strength, frequency, spreading factor, bandwidth and time on air come from the chip's registers. A packet comes
// through when its signal is above the noise by what its spreading factor needs (-7.5 dB for SF7 to -20 dB for SF12, 6 dB noise figure), when
// the receiver was on before the preamble ended, and when no packet of the same spreading factor less than 6 dB weaker was on the air meanwhile.
using System;
using System.Collections.Generic;

using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.Parts;
using Antmicro.Renode.Peripherals.Timers;
using Antmicro.Renode.Peripherals.Video;
using Antmicro.Renode.Time;
using Antmicro.Renode.Utilities;

namespace Antmicro.Renode.Peripherals.Wireless
{
    public static class LoraAirExtensions
    {
        public static void AttachLora(this RadioAir air, SX127x radio, string board) => air.Attach(new LoraOnAir(air, radio), board);

        public static void Origin(this RadioAir air, double latitude, double longitude, double height = 0) => Places.Of(air).Origin = new[] { latitude, longitude, height };

        public static void FollowGps(this RadioAir air, UbloxNeo6 gps, string board) => Places.Of(air).Follow(gps, board);
    }

    /// <summary>The GPS receivers of an air: twice a second each gets the place, speed and course of its board.</summary>
    public sealed class Places
    {
        public static Places Of(RadioAir air)
        {
            lock(all)
            {
                foreach(var one in all)
                {
                    if(one.air.TryGetTarget(out var own) && ReferenceEquals(own, air))
                    {
                        return one;
                    }
                }
                var made = new Places { air = new WeakReference<RadioAir>(air) };
                all.RemoveAll(x => !x.air.TryGetTarget(out _));
                all.Add(made);
                return made;
            }
        }

        public double[] Origin { get; set; } = { 47.4979, 19.0402, 110 };

        public void Follow(UbloxNeo6 gps, string board)
        {
            if(!air.TryGetTarget(out var own))
            {
                return;
            }
            var machine = gps.GetMachine();
            double[] before = null;
            gps.Moves = false;
            void Step()
            {
                var now = own.PlaceOf(board);
                gps.Latitude = Origin[0] + now[1] / 111320.0;
                gps.Longitude = Origin[1] + now[0] / (111320.0 * Math.Cos(Origin[0] * Math.PI / 180));
                gps.Altitude = Origin[2] + now[2];
                if(before != null)
                {
                    var east = (now[0] - before[0]) / Period;
                    var north = (now[1] - before[1]) / Period;
                    var speed = Math.Sqrt(east * east + north * north);
                    speed = speed > 300 ? 0 : speed;                  // put elsewhere, not driven there
                    gps.SpeedKnots = speed < 0.01 ? 0 : speed / 0.514444;
                    if(speed >= 0.01)
                    {
                        gps.Course = (Math.Atan2(east, north) * 180 / Math.PI + 360) % 360;
                    }
                }
                before = now;
            }
            Step();
            var clock = new LimitTimer(machine.ClockSource, 1000, gps, "place", (ulong)(Period * 1000), Direction.Ascending, true, WorkMode.Periodic, true, true);
            clock.LimitReached += Step;
            timers.Add(clock);
        }

        private const double Period = 0.5;
        private static readonly List<Places> all = new List<Places>();
        private readonly List<LimitTimer> timers = new List<LimitTimer>();
        private WeakReference<RadioAir> air;
    }

    /// <summary>Renode's SX127x on this air.</summary>
    public sealed class LoraOnAir : IAirGuest
    {
        public LoraOnAir(RadioAir air, SX127x radio)
        {
            this.air = air;
            Radio = radio;
            machine = radio.GetMachine();
            radio.TransmissionStarted += Started;
            radio.FrameSent += Sent;
            radio.ChannelActive = () => air.Activity(this, Now, AirKind.Lora, Radio.SpreadingFactor, Radio.Frequency / 1e6) > 0;
        }

        public SX127x Radio { get; }
        public IPeripheral Chip => Radio;
        public AirKind AirKind => AirKind.Lora;

        public void Reset()
        {
        }

        public bool Listens(AirFrame frame)
        {
            var symbol = Math.Pow(2, frame.Rate) / (frame.Bandwidth * 1e6);
            return Radio.IsReceiving && Radio.SpreadingFactor == frame.Rate && Math.Abs(Radio.BandwidthHz / 1e6 - frame.Bandwidth) < 1e-6
                && Math.Abs(Radio.Frequency / 1e6 - frame.Frequency) < frame.Bandwidth / 4 && Radio.ReceivingSince <= frame.Start + 4 * symbol
                && (frame.Data == null || Fits(frame.Data));
        }

        public void Hear(AirFrame frame, int rssi) =>
            Radio.Receive(frame.Data, rssi, Math.Min(12, rssi - Noise(frame.Bandwidth)));

        public bool Acknowledges(AirFrame frame) => false;

        private double Now => machine.ElapsedVirtualTime.TimeElapsed.TotalSeconds;

        // the header that SX127x.FrameSent puts before the bytes: SF, BW, CR, sync word, inverted IQ, CRC on, RSSI
        private bool Fits(byte[] data) => data.Length > 6 && data[3] == Radio.SyncWord && (data[4] != 0) == Radio.InvertedIq;

        private void Started(SX127x _, double seconds)
        {
            var now = Now;
            var band = Radio.BandwidthHz / 1e6;
            sending = new AirFrame
            {
                Kind = AirKind.Lora,
                Frequency = Radio.Frequency / 1e6,
                Bandwidth = band,
                Power = Radio.TransmitPower,
                Sensitivity = Noise(band) - 2.5 * (Radio.SpreadingFactor - 4),
                Start = now,
                End = now + seconds,
                Rate = Radio.SpreadingFactor,
            };
            var stamp = TimeDomainsManager.Instance.GetEffectiveVirtualTimeStamp();
            air.Announce(this, sending, other => ((LoraOnAir)other).machine.HandleTimeDomainEvent(((LoraOnAir)other).Radio.Preamble, seconds, stamp));
        }

        private void Sent(IRadio _, byte[] data)
        {
            if(sending != null)
            {
                sending.Data = data;
                air.Send(this, machine, sending);
                sending = null;
            }
        }

        private static double Noise(double megahertz) => -174 + 10 * Math.Log10(megahertz * 1e6) + 6;

        private AirFrame sending;
        private readonly RadioAir air;
        private readonly IMachine machine;
    }

    /// <summary>A display of another machine, for a Video.DisplayFrame of this one. Not hardware.
    ///   sysbus.farscreen Show "tracker" "i2c0.oled"</summary>
    public sealed class FarDisplay : IDoubleWordPeripheral, IKnownSize, IDisplayFrameSource
    {
        public void Show(string board, string display)
        {
            if(!EmulationManager.Instance.CurrentEmulation.TryGetMachineByName(board, out var machine) || !machine.TryGetByName<IPeripheral>("sysbus." + display, out var found)
               || !(found is IDisplayFrameSource one))
            {
                throw new RecoverableException($"There is no display {display} on {board}.");
            }
            source = one;
        }

        public long Size => 0x100;
        public int FrameWidth => source?.FrameWidth ?? 128;
        public int FrameHeight => source?.FrameHeight ?? 64;
        public bool FrameIsGrey => source?.FrameIsGrey ?? true;
        public byte[] RenderFrame() => source?.RenderFrame() ?? new byte[128 * 64];
        public uint ReadDoubleWord(long offset) => 0;
        public void WriteDoubleWord(long offset, uint value) { }
        public void Reset() { }

        private IDisplayFrameSource source;
    }
}
