// Servo, brushed motor and step/direction driver for pins that hardware timers drive.
//
// Renode's own Parts.Servo, Parts.HBridgeMotor and Parts.StepDirDriver ask the CPU for the exact time at every edge. When
// the edge comes from a timer's compare event the clock is in the middle of an update, and that question makes it wait for
// itself forever. These models take the clock's value then (it is exact at that moment) and ask the CPU only for edges the
// program makes itself. Inputs, options and results are those of the originals.
//
//   valve: Parts.PwmServo @ sysbus
//       range: 180
//   fan: Parts.PwmMotor @ sysbus        // inputs: 0 IN1, 1 IN2, 2 enable or PWM, 3 standby
//   axis: Parts.PulseStepper @ sysbus   // inputs: 0 STEP, 1 DIR, 2 /ENABLE, 3 /SLEEP
using System;
using System.Reflection;
using System.Threading;

using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.CPU;
using Antmicro.Renode.Time;

namespace Antmicro.Renode.Peripherals.Parts
{
    public sealed class EdgeClock
    {
        public EdgeClock(IMachine machine)
        {
            this.machine = machine;
            updating = typeof(BaseClockSource).GetField("updateAlreadyInProgress", BindingFlags.NonPublic | BindingFlags.Instance)
                ?.GetValue(machine.ClockSource) as ThreadLocal<bool>;
        }

        public double Now
        {
            get
            {
                // without the flag (another Renode) the time is right to a quantum, and nothing can hang
                if(updating != null && !updating.Value && machine.SystemBus.TryGetCurrentCPU(out var cpu) && cpu is BaseCPU core && core.OnPossessedThread)
                {
                    core.SyncTime();
                }
                return machine.ClockSource.CurrentValue.TotalSeconds;
            }
        }

        private readonly IMachine machine;
        private readonly ThreadLocal<bool> updating;
    }

    public class PwmServo : IGPIOReceiver
    {
        public PwmServo(IMachine machine, double minPulse = 544e-6, double maxPulse = 2400e-6, double range = 180, double speed = 600)
        {
            clock = new EdgeClock(machine);
            MinPulse = minPulse;
            MaxPulse = maxPulse;
            Range = range;
            Speed = speed;
            Reset();
        }

        public double MinPulse { get; set; }
        public double MaxPulse { get; set; }
        public double Range { get; set; }
        /// <summary>Degrees per second the horn can turn.</summary>
        public double Speed { get; set; }
        /// <summary>The last pulse in microseconds.</summary>
        public double PulseWidth { get; private set; }
        public int Pulses { get; private set; }
        public double TargetAngle { get; private set; }

        public double Angle
        {
            get
            {
                Move(clock.Now);
                return angle;
            }
        }

        public void Reset()
        {
            rise = -1;
            lastPulse = -1;
            moved = 0;
            Pulses = 0;
            PulseWidth = 0;
            angle = TargetAngle = Range / 2;
        }

        public void OnGPIO(int number, bool value)
        {
            if(number != 0)
            {
                return;
            }
            var now = clock.Now;
            if(value)
            {
                rise = now;
                return;
            }
            var width = now - rise;
            if(rise < 0 || width < 400e-6 || width > 2600e-6)
            {
                return;
            }
            rise = -1;
            Move(now);
            lastPulse = now;
            PulseWidth = width * 1e6;
            Pulses++;
            TargetAngle = Math.Max(0, Math.Min(Range, (width - MinPulse) / (MaxPulse - MinPulse) * Range));
        }

        private void Move(double now)
        {
            var step = Speed * Math.Max(0, now - moved);
            moved = now;
            if(lastPulse < 0 || now - lastPulse > 0.1)      // without pulses the motor is off
            {
                return;
            }
            var away = TargetAngle - angle;
            angle = Math.Abs(away) <= step ? TargetAngle : angle + Math.Sign(away) * step;
        }

        private readonly EdgeClock clock;
        private double rise, lastPulse, moved, angle;
    }

    public class PwmMotor : IGPIOReceiver
    {
        public PwmMotor(IMachine machine, double supply = 9, double drop = 2, double ratedVoltage = 6, double noLoadRpm = 200, double timeConstant = 0.1)
        {
            clock = new EdgeClock(machine);
            Supply = supply;
            Drop = drop;
            RatedVoltage = ratedVoltage;
            NoLoadRpm = noLoadRpm;
            TimeConstant = timeConstant;
            Reset();
        }

        public double Supply { get; set; }
        public double Drop { get; set; }
        public double RatedVoltage { get; set; }
        public double NoLoadRpm { get; set; }
        public double TimeConstant { get; set; }

        /// <summary>RPM, negative backwards.</summary>
        public double Speed
        {
            get
            {
                Settle(clock.Now);
                return speed;
            }
        }

        public void Reset()
        {
            in1 = in2 = false;
            enable = standby = true;
            speed = last = 0;
        }

        public void OnGPIO(int number, bool value)
        {
            Settle(clock.Now);
            switch(number)
            {
            case 0: in1 = value; break;
            case 1: in2 = value; break;
            case 2: enable = value; break;
            case 3: standby = value; break;
            }
        }

        // PWM on the enable input or on IN1/IN2 alike: the winding sees the voltage of each stretch between two edges
        private void Settle(double now)
        {
            var span = now - last;
            if(span <= 0)
            {
                return;
            }
            last = now;
            var volts = standby && enable && in1 != in2 ? Math.Max(0, Supply - Drop) * (in1 ? 1 : -1) : 0;
            var target = volts / RatedVoltage * NoLoadRpm;
            speed = target + (speed - target) * Math.Exp(-span / TimeConstant);
        }

        private readonly EdgeClock clock;
        private bool in1, in2, enable, standby;
        private double speed, last;
    }

    public class PulseStepper : IGPIOReceiver
    {
        public PulseStepper(IMachine machine, int stepsPerRevolution = 200, int microsteps = 1, double minPulse = 1e-6)
        {
            clock = new EdgeClock(machine);
            StepsPerRevolution = stepsPerRevolution;
            Microsteps = microsteps;
            MinPulse = minPulse;
            Reset();
        }

        public int StepsPerRevolution { get; set; }
        public int Microsteps { get; set; }
        public double MinPulse { get; set; }
        public long Position { get; private set; }
        public long MissedSteps { get; private set; }
        public double Angle => Position * 360.0 / (StepsPerRevolution * Math.Max(1, Microsteps));

        public void Reset()
        {
            Position = MissedSteps = 0;
            step = direction = disabled = false;
            awake = true;
        }

        public void OnGPIO(int number, bool value)
        {
            switch(number)
            {
            case 0:
                if(value && !step)
                {
                    rise = clock.Now;
                }
                else if(!value && step && !disabled && awake)
                {
                    if(clock.Now - rise < MinPulse * 0.999)
                    {
                        MissedSteps++;
                    }
                    else
                    {
                        Position += direction ? 1 : -1;
                    }
                }
                step = value;
                break;
            case 1: direction = value; break;
            case 2: disabled = value; break;
            case 3: awake = value; break;
            }
        }

        private readonly EdgeClock clock;
        private bool step, direction, disabled, awake;
        private double rise;
    }
}
