// Two motors on spindles with encoders, on the pins of the FPGA model: the bridges' outputs in, the encoders' lines out.
//
// Everything counts in the design's own time (FpgaPins.EdgeTime and FpgaTime), so the axes move right at any Speed.
// A motor is a first-order lag: full voltage gives 500 mm/s in the end, with a time constant of 10 ms. 1 count = 1 um.
//
// Bus window (not hardware, for the bench); axis 2 is 0x10 further:
//   0x00 position, mm (float)    0x04 speed, mm/s (float)    0x08 mean bridge voltage, 1 = full (float)
//   0x0C load as a part of full voltage, writable (float)
using System;
using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.Timers;
using Antmicro.Renode.Time;

namespace Antmicro.Renode.Peripherals.Miscellaneous
{
    public class ServoAxis : IDoubleWordPeripheral, IKnownSize
    {
        public ServoAxis(IMachine machine)
        {
            clock = new LimitTimer(machine.ClockSource, 500000, this, "encoder", 1, Direction.Ascending, false, WorkMode.Periodic, true, true);
            clock.LimitReached += Encoders;
        }

        public void Connect(FpgaPins fpga)
        {
            this.fpga = fpga;
            for(var i = 0; i < 2; i++)
            {
                axes[i] = new Axis(fpga, i + 1);
            }
            fpga.Follow("TICK", level =>
            {
                if(level)
                {
                    foreach(var axis in axes)
                    {
                        axis.Move(fpga.EdgeTime);
                    }
                    clock.Enabled = true;
                }
            });
        }

        // One encoder line changes at a time, never faster than once in 500 ns of the design's time (100 steps a period).
        private void Encoders()
        {
            var busy = false;
            foreach(var axis in axes)
            {
                busy |= axis.Step();
            }
            clock.Enabled = busy;
        }

        public void Reset() { }
        public long Size => 0x20;

        public uint ReadDoubleWord(long offset)
        {
            var axis = axes[offset / 0x10];
            if(axis == null)
            {
                return 0;
            }
            double value = 0;
            switch(offset % 0x10)
            {
            case 0x0: value = axis.Position / 1000; break;
            case 0x4: value = axis.Speed * 1000; break;
            case 0x8: value = axis.Voltage; break;
            case 0xC: value = axis.Load; break;
            }
            return BitConverter.SingleToUInt32Bits((float)value);
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            if(offset % 0x10 == 0xC && axes[offset / 0x10] != null)
            {
                axes[offset / 0x10].Load = Math.Clamp(BitConverter.UInt32BitsToSingle(value), -1f, 1f);
            }
        }

        private readonly LimitTimer clock;
        private readonly Axis[] axes = new Axis[2];
        private FpgaPins fpga;

        private sealed class Axis
        {
            public Axis(FpgaPins fpga, int number)
            {
                this.fpga = fpga;
                encoder = "ENC" + number;
                legs = new[] { new Leg(fpga, $"M{number}_A"), new Leg(fpga, $"M{number}_B") };
                Drive();
            }

            public double Position { get; private set; }        // um
            public double Speed { get; private set; }           // um per us
            public double Voltage { get; private set; }
            public double Load { get; set; }

            // A period of the bridge is over: its mean voltage moves the motor.
            public void Move(ulong time)
            {
                var us = (time - moved) / 1000.0;
                moved = time;
                bool offA, offB;
                double a = legs[0].Mean(time, out offA), b = legs[1].Mean(time, out offB);
                if(us <= 0)
                {
                    return;
                }
                var open = offA && offB;                        // all transistors off: the motor coasts
                Voltage = open ? 0 : a - b;
                var target = 0.5 * (Voltage + Load);            // 500 mm/s = 0.5 um/us
                var lag = open && Load == 0 ? 50000.0 : 10000.0;
                var before = Speed;
                Speed += (target - Speed) * (1 - Math.Exp(-us / lag));
                Position += (before + Speed) / 2 * us;
            }

            public bool Step()
            {
                var wanted = (long)Math.Floor(Position + 0.5);
                if(wanted == count)
                {
                    return false;
                }
                if(fpga.FpgaTime >= stepped + 500)
                {
                    stepped = fpga.FpgaTime;
                    count += Math.Sign(wanted - count);
                    Drive();
                }
                return true;
            }

            private void Drive()
            {
                var phase = count & 3;                          // A leads B forwards: 00, 10, 11, 01
                fpga.Drive(encoder + "_A", phase == 1 || phase == 2);
                fpga.Drive(encoder + "_B", phase >= 2);
                fpga.Drive(encoder + "_Z", count % 5000 == 0);  // once a turn of the 5 mm spindle
            }

            private readonly FpgaPins fpga;
            private readonly string encoder;
            private readonly Leg[] legs;
            private ulong moved, stepped;
            private long count;
        }

        // A half-bridge: the output follows the transistor that is on, and keeps its level in the dead time.
        private sealed class Leg
        {
            public Leg(FpgaPins fpga, string name)
            {
                fpga.Follow(name + "H", on => { high = on; Edge(fpga.EdgeTime, on ? true : level); });
                fpga.Follow(name + "L", on => { low = on; Edge(fpga.EdgeTime, on ? false : level); });
            }

            private void Edge(ulong time, bool next)
            {
                if(high || low)
                {
                    used = true;
                }
                if(high && low)
                {
                    throw new InvalidOperationException("both transistors of a half-bridge are on");
                }
                if(level)
                {
                    sum += time - since;
                }
                since = time;
                level = next;
            }

            public double Mean(ulong time, out bool off)
            {
                Edge(time, level);
                off = !used;
                used = high || low;
                var mean = time > read ? (double)sum / (time - read) : 0;
                sum = 0;
                read = time;
                return mean;
            }

            private bool high, low, level, used;
            private ulong since, read, sum;
        }
    }
}
