// What stands round the controller of a machine tool: the motor drivers that count its step pulses, and the computer that sends it a
// G-code file.
//
//   steps: Miscellaneous.StepCounter @ sysbus 0x5F100000          // inputs: 2n STEP, 2n+1 DIR of driver n; 16 /ENABLE of all
//   gpioPortA: { 10 -> steps@0 }                                   // word n: the position of motor n in steps, a signed number
//
//   laser: Miscellaneous.PwmLevel @ sysbus 0x5F100100 { timer: 0x40010000; channel: 1 }    // word 0: the duty that an STM32 timer
//                                                                  // is set to give, in millionths; 0 while its output is off
//
//   sender: Miscellaneous.GcodeSender @ sysbus 0x5F200000         // word 0: write 1 to send, 0 to stop; word 1: lines done;
//       uart: usart2                                               // word 2: errors; word 3: 0 waits, 1 sends, 2 is done
//   sender Load @/path/job.gcode   (in the monitor)                // word 4: lines there are
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

using Antmicro.Renode.Core;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.Timers;
using Antmicro.Renode.Peripherals.UART;
using Antmicro.Renode.Time;
using Antmicro.Renode.Utilities;

namespace Antmicro.Renode.Peripherals.Miscellaneous
{
    // The bit-band area of a Cortex-M over peripherals that take whole words only, as the pin ports of an STM32 here do:
    // programs that switch one pin at a time through it (grblHAL) would lose every write.
    public sealed class WordBitBand : IBytePeripheral, IWordPeripheral, IDoubleWordPeripheral
    {
        public WordBitBand(IMachine machine, ulong peripheralBase)
        {
            sysbus = machine.GetSystemBus(this);
            this.peripheralBase = peripheralBase;
        }

        public void Reset()
        {
        }

        public byte ReadByte(long offset) => (byte)ReadDoubleWord(offset);

        public ushort ReadWord(long offset) => (ushort)ReadDoubleWord(offset);

        public uint ReadDoubleWord(long offset) => (sysbus.ReadDoubleWord(Word(offset)) >> Bit(offset)) & 1;

        public void WriteByte(long offset, byte value) => WriteDoubleWord(offset, value);

        public void WriteWord(long offset, ushort value) => WriteDoubleWord(offset, value);

        public void WriteDoubleWord(long offset, uint value)
        {
            var mask = 1u << Bit(offset);
            var now = sysbus.ReadDoubleWord(Word(offset));
            sysbus.WriteDoubleWord(Word(offset), (value & 1) != 0 ? now | mask : now & ~mask);
        }

        private ulong Word(long offset) => peripheralBase + (ulong)(offset >> 7) * 4;

        private static int Bit(long offset) => (int)(offset >> 2) & 31;

        private readonly IBusController sysbus;
        private readonly ulong peripheralBase;
    }

    public sealed class StepCounter : IDoubleWordPeripheral, IKnownSize, IGPIOReceiver
    {
        public StepCounter(IMachine machine)
        {
            position = new int[Drivers];
            levels = new bool[2 * Drivers + 1];
        }

        public long Size => 0x100;

        public void Reset()
        {
            // the motors stay where they are when the controller starts again
            Array.Clear(levels, 0, levels.Length);
        }

        public void OnGPIO(int number, bool value)
        {
            if(number < 0 || number >= levels.Length)
            {
                return;
            }
            if(number < 2 * Drivers && number % 2 == 0 && value && !levels[number] && !levels[2 * Drivers])
            {
                position[number / 2] += levels[number + 1] ? 1 : -1;
            }
            levels[number] = value;
        }

        public uint ReadDoubleWord(long offset)
        {
            var n = (int)(offset / 4);
            return n < Drivers ? unchecked((uint)position[n]) : 0;
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            var n = (int)(offset / 4);
            if(n < Drivers)
            {
                position[n] = unchecked((int)value);
            }
        }

        private readonly int[] position;
        private readonly bool[] levels;

        private const int Drivers = 8;
    }

    // A general timer of an STM32 that counts down and compares, which Renode's own model takes for counting up. Only that much of it:
    // a period, two compares, their flags and interrupts, the preloaded limit. For the step timer of grblHAL.
    public sealed class DownTimer : IDoubleWordPeripheral, IKnownSize
    {
        public DownTimer(IMachine machine, ulong frequency)
        {
            IRQ = new GPIO();
            main = new LimitTimer(machine.ClockSource, frequency, this, "main", 0xFFFFFFFF, Direction.Descending, eventEnabled: true);
            main.LimitReached += Update;
            compare = new LimitTimer[2];
            for(var i = 0; i < compare.Length; i++)
            {
                var n = i;
                compare[i] = new LimitTimer(machine.ClockSource, frequency, this, "compare" + (i + 1), 0xFFFFFFFF, Direction.Descending, workMode: WorkMode.OneShot, eventEnabled: true);
                compare[i].LimitReached += delegate
                {
                    status |= 2u << n;
                    Tell();
                };
            }
            Reset();
        }

        public long Size => 0x400;

        public GPIO IRQ { get; }

        public void Reset()
        {
            main.Reset();
            foreach(var c in compare)
            {
                c.Reset();
            }
            control = status = enabled = 0;
            reload = shadow = 0xFFFFFFFF;
            prescaler = 0;
            match = new uint[2];
            IRQ.Unset();
        }

        public uint ReadDoubleWord(long offset)
        {
            switch(offset)
            {
            case 0x00: return control;
            case 0x0C: return enabled;
            case 0x10: return status;
            case 0x24: return (uint)main.Value;
            case 0x28: return prescaler;
            case 0x2C: return reload;
            case 0x34: return match[0];
            case 0x38: return match[1];
            default: return 0;
            }
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            switch(offset)
            {
            case 0x00:
                control = value;
                main.Enabled = (value & 1) != 0;
                Arm();
                break;
            case 0x0C:
                enabled = value;
                Tell();
                break;
            case 0x10:
                status &= value;
                Tell();
                break;
            case 0x14:
                if((value & 1) != 0)
                {
                    main.Divider = prescaler + 1;
                    foreach(var c in compare)
                    {
                        c.Divider = prescaler + 1;
                    }
                    main.Limit = shadow = Math.Max(1, reload);
                    main.ResetValue();
                    status |= 1;
                    Arm();
                    Tell();
                }
                break;
            case 0x24:
                main.Value = Math.Min(value, shadow);
                Arm();
                break;
            case 0x28:
                prescaler = value & 0xFFFF;                 // it holds from the next update on; the program makes one itself
                break;
            case 0x2C:
                reload = value;
                if((control & 0x80) == 0)
                {
                    main.Limit = shadow = Math.Max(1, reload);
                    Arm();
                }
                break;
            case 0x34:
            case 0x38:
                match[(offset - 0x34) / 4] = value;
                Arm();
                break;
            }
        }

        private void Update()
        {
            status |= 1;
            if(shadow != reload)
            {
                main.Limit = shadow = Math.Max(1, reload);
            }
            Arm(shadow);
            Tell();
        }

        private void Arm()
        {
            Arm((uint)main.Value);
        }

        // Each compare is a clock of its own that runs out when the counter gets there.
        private void Arm(uint now)
        {
            for(var i = 0; i < compare.Length; i++)
            {
                compare[i].Enabled = false;
                if((control & 1) != 0 && match[i] != 0 && match[i] < now)
                {
                    compare[i].Limit = now - match[i];
                    compare[i].ResetValue();
                    compare[i].Enabled = true;
                }
            }
        }

        private void Tell()
        {
            IRQ.Set((status & enabled & 7) != 0);
        }

        private uint control, status, enabled, reload, shadow, prescaler;
        private uint[] match = new uint[2];
        private readonly LimitTimer main;
        private readonly LimitTimer[] compare;
    }

    // What the program has set, not what an edge says: it is right at once, also at 0 and at full power.
    public sealed class PwmLevel : IDoubleWordPeripheral, IKnownSize
    {
        public PwmLevel(IMachine machine, ulong timer, int channel)
        {
            sysbus = machine.GetSystemBus(this);
            this.timer = timer;
            this.channel = channel;
            // Renode's timer forgets the main output switch (MOE), which a program uses to turn the output off
            sysbus.AddWatchpointHook(timer + 0x44, SysbusAccessWidth.DoubleWord, Access.Write, (cpu, address, width, value) => open = ((uint)value & 0x8000) != 0);
        }

        public long Size => 0x4;

        public void Reset()
        {
            open = false;
        }

        public uint ReadDoubleWord(long offset)
        {
            var enabled = sysbus.ReadDoubleWord(timer + 0x20) >> (4 * (channel - 1)) & 5;      // CCxE, CCxNE
            var on = open && (sysbus.ReadDoubleWord(timer) & 1) != 0 && enabled != 0;
            if(!on)
            {
                return 0;
            }
            var period = (double)sysbus.ReadDoubleWord(timer + 0x2C) + 1;
            return (uint)Math.Round(1e6 * Math.Min(1, sysbus.ReadDoubleWord(timer + 0x34 + 4 * (ulong)(channel - 1)) / period));
        }

        public void WriteDoubleWord(long offset, uint value)
        {
        }

        private readonly IBusController sysbus;
        private readonly ulong timer;
        private bool open;
        private readonly int channel;
    }

    // One line at a time: the next goes out when the last was answered with "ok" or "error".
    public sealed class GcodeSender : IDoubleWordPeripheral, IKnownSize
    {
        public GcodeSender(IMachine machine, IUART uart)
        {
            this.machine = machine;
            this.uart = uart;
            uart.CharReceived += Hear;
        }

        public void Load(ReadFilePath path)
        {
            file = path;
            Read();
        }

        // the same from a text: the variable "job" of an emulation comes in quotes
        public void Load(string path)
        {
            file = path.TrimStart('@');
            if(!File.Exists(file))
            {
                throw new Antmicro.Renode.Exceptions.RecoverableException($"There is no program {file}");
            }
            Read();
        }

        public long Size => 0x100;

        public void Reset()
        {
            next = done = errors = tool = 0;
            clamping = 1;
            asked = "";
            state = 0;
            heard.Clear();
        }

        public uint ReadDoubleWord(long offset)
        {
            switch(offset)
            {
            case 0x4: return (uint)done;
            case 0x8: return (uint)errors;
            case 0xC: return (uint)state;
            case 0x10: return (uint)lines.Count;
            case 0x14: return (uint)tool;
            case 0x18: return (uint)clamping;
            default: return state == 1 ? 1u : 0;
            }
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            if(offset != 0)
            {
                return;
            }
            var on = value != 0;
            if(on == wanted)
            {
                return;
            }
            wanted = on;
            if(on)
            {
                Read();
                next = done = errors = tool = 0;
                clamping = 1;
                asked = "";
                state = 1;
                // the controller may still be starting: its greeting comes first
                machine.ScheduleAction(TimeInterval.FromMilliseconds(greeted ? 1u : 400u), _ => Send(), "g-code");
            }
            else if(state == 1)
            {
                state = 0;
                uart.WriteChar((byte)'!');             // feed hold; what was sent already is kept
            }
        }

        private void Read()
        {
            lines = file != null && File.Exists(file) ? File.ReadAllLines(file).Select(Plain).Where(l => l.Length > 0).ToList() : new List<string>();
            if(lines.Count == 0)
            {
                this.Log(LogLevel.Warning, "there is no g-code in {0}", file);
            }
        }

        private static string Plain(string line)
        {
            var end = line.IndexOf(';');
            return (end < 0 ? line : line.Substring(0, end)).Trim();
        }

        private void Send()
        {
            if(state != 1)
            {
                return;
            }
            if(next >= lines.Count)
            {
                state = 2;
                return;
            }
            var stop = Regex.Match(lines[next], @"^M0\s*\((tool|clamping)\s+(\d+)\)$", RegexOptions.IgnoreCase);
            foreach(var b in Encoding.ASCII.GetBytes((stop.Success ? "M0" : lines[next]) + "\n"))
            {
                uart.WriteChar(b);
            }
            next++;
            if(stop.Success)
            {
                asked = stop.Groups[1].Value.ToLowerInvariant();
                wish = int.Parse(stop.Groups[2].Value);
                machine.ScheduleAction(TimeInterval.FromMilliseconds(50), _ => Look(), "operator");
            }
        }

        // the program waits for the operator, who first looks whether the machine stands still
        private void Look()
        {
            if(state == 1 && asked.Length > 0)
            {
                uart.WriteChar((byte)'?');
                machine.ScheduleAction(TimeInterval.FromMilliseconds(50), _ => Look(), "operator");
            }
        }

        private void Change()
        {
            if(asked == "tool")
            {
                tool = wish;
            }
            else
            {
                clamping = wish;
            }
            asked = "";
            machine.ScheduleAction(TimeInterval.FromMilliseconds(200), _ => uart.WriteChar((byte)'~'), "operator");
        }

        private void Hear(byte value)
        {
            if(value != '\n')
            {
                if(value != '\r')
                {
                    heard.Append((char)value);
                }
                return;
            }
            var line = heard.ToString();
            heard.Clear();
            if(line.StartsWith("GrblHAL", StringComparison.OrdinalIgnoreCase))
            {
                greeted = true;
            }
            if(asked.Length > 0 && !changing && line.StartsWith("<Hold:0", StringComparison.Ordinal))
            {
                changing = true;                       // the axes trail what they are told a little: they come to rest first
                machine.ScheduleAction(TimeInterval.FromMilliseconds(200), _ => { Change(); changing = false; }, "operator");
            }
            var failed = line.StartsWith("error", StringComparison.Ordinal);
            if(state != 1 || next == done || !(line == "ok" || failed))
            {
                return;
            }
            done++;
            if(failed)
            {
                errors++;
                this.Log(LogLevel.Warning, "{0}: {1}", lines[next - 1], line);
            }
            machine.ScheduleAction(TimeInterval.FromMicroseconds(300), _ => Send(), "g-code");
        }

        private readonly IMachine machine;
        private readonly IUART uart;
        private string file;
        private readonly StringBuilder heard = new StringBuilder();
        private List<string> lines = new List<string>();
        private string asked = "";
        private int next, done, errors, state, tool, clamping = 1, wish;
        private bool wanted, greeted, changing;
    }
}
