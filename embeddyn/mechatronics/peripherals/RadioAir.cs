// The air between the radios of a run: who hears whom, how strong, and what gets lost.
//
//   emulation CreateRadioAir "air"                       one for all machines of the emulation
//   air Attach sysbus.wifi "kitchen"                     a radio (Wi-Fi MAC, Bluetooth controller or nRF52840 RADIO) and its board's name
//   air AttachLora sysbus.spi3.lora "kitchen"            a LoRa chip, see LoraAir.cs
//   air Place "kitchen" 0 0 0                            metres; boards of the same name share a place
//   air Exponent 2.4                                     2 open field, 2.4 .. 3.5 inside a building
//   air Walls "kitchen" "garage" 12                      extra loss in dB between two boards
//   air Off "garage"; air On "garage"                    a board whose radios are dead (its program goes on)
//   air Console "garage" sysbus.uart0                   a console that FarConsole shows on another machine
//   air Port sysbus.airport                              the Lab's window on it, see AirPort below
//
// The received power is the sent power less the loss of 40 dB at one metre and 10 n log10(d) beyond it, plus a random part (fading).
// A packet is lost with a probability that rises steeply round the receiver's sensitivity for that rate, and when another sender of
// about the same strength is on the air at the same time. These are the usual textbook figures, not a measurement of a real room.
using System;
using System.Collections.Generic;
using System.Linq;

using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.Timers;
using Antmicro.Renode.Peripherals.UART;
using Antmicro.Renode.Time;
using Antmicro.Renode.Utilities;

namespace Antmicro.Renode.Peripherals.Wireless
{
    public enum AirKind { Wifi = 0, Ble = 1, Ieee802154 = 2, Lora = 3 }

    /// <summary>One transmission: the bytes on the air and how they were sent.</summary>
    public sealed class AirFrame
    {
        public AirKind Kind;
        public byte[] Data;
        public double Frequency;          // MHz
        public double Bandwidth;          // MHz
        public double Power;              // dBm
        public double Sensitivity;        // dBm at which half of the packets get lost
        public double Start, End;         // seconds
        public int Rate;                  // the sender's rate code
        public string Key;                // Wi-Fi: the key it is protected with
        public string From;
    }

    public interface IAirRadio : IPeripheral
    {
        AirKind AirKind { get; }
        /// <summary>Is the receiver on, and on this frequency?</summary>
        bool Listens(AirFrame frame);
        /// <summary>A frame that came through (in the receiver's own time).</summary>
        void Hear(AirFrame frame, int rssi);
        /// <summary>Would this receiver acknowledge the frame at once?</summary>
        bool Acknowledges(AirFrame frame);
    }

    /// <summary>One of Renode's own radios brought on the air: the chip is what stands in the machine.</summary>
    public interface IAirGuest : IAirRadio
    {
        IPeripheral Chip { get; }
    }

    public static class RadioAirExtensions
    {
        public static void CreateRadioAir(this Emulation emulation, string name)
        {
            emulation.ExternalsManager.AddExternal(new RadioAir(), name);
        }
    }

    public sealed class RadioAir : IExternal
    {
        public const int MaxNodes = 24;
        public const int Kinds = 4;

        public double Exponent { get; set; } = 2.4;
        public double Fading { get; set; } = 2.0;         // standard deviation in dB
        public double ExtraLoss { get; set; }             // percent of all packets, whatever their strength

        public void Attach(IPeripheral radio, string board)
        {
            lock(sync)
            {
                var node = NodeOf(board, true);
                if(radio is IAirRadio own)
                {
                    radios.Add(new Entry { Node = node, Radio = own });
                    if(own is EspRadioBase esp)
                    {
                        esp.Air = this;
                        esp.Board = board;
                    }
                }
                else if(radio is NRF52840_Radio nordic)
                {
                    radios.Add(new Entry { Node = node, Radio = new NordicOnAir(this, nordic, board) });
                }
                else
                {
                    throw new RecoverableException("The air takes a Wi-Fi MAC, a Bluetooth controller or an nRF52840 radio");
                }
            }
        }

        public void Place(string board, double x, double y, double z = 0)
        {
            var node = NodeOf(board, true);
            node.X = x;
            node.Y = y;
            node.Z = z;
        }

        public void Off(string board) => NodeOf(board, true).Off = true;

        public void On(string board) => NodeOf(board, true).Off = false;

        public void Port(AirPort port) => port.Air = this;

        private static IPeripheral Chip(IAirRadio radio) => radio is IAirGuest guest ? guest.Chip : radio;

        /// <summary>Gives the last byte of the addresses of a board, two hex digits. Every maker's prefix stays.</summary>
        public void Number(string board, string id)
        {
            var last = Convert.ToByte(id, 16);
            foreach(var entry in radios.Where(e => e.Node.Name == board))
            {
                var bus = Chip(entry.Radio).GetMachine().SystemBus;
                foreach(var there in bus.GetRegisteredPeripherals().Select(r => r.Peripheral).Distinct())
                {
                    if(there is Antmicro.Renode.Peripherals.Nordic.NRF52840_FICR ficr)
                    {
                        ficr.DeviceAddress = ficr.DeviceAddress & ~0xFFUL | last;
                    }
                    else if(there is Antmicro.Renode.Peripherals.ESP8266.ESP8266_DPORT dport)
                    {
                        dport.SetEfuse(0, (uint)last << 24);
                        dport.SetEfuse(1, 0x1234);                                    // 5C:CF:7F:12:34:last
                        dport.SetEfuse(2, 0x64003412);                                // with the check sum of the first three
                        dport.SetEfuse(3, 0x5CCF7F);
                    }
                    else if(there is Antmicro.Renode.Peripherals.ESP32Classic.ESP32_EFUSE efuse)
                    {
                        efuse.Mac = efuse.Mac.Substring(0, 15) + last.ToString("X2");
                    }
                    else if(there is EspRadioBase radio)
                    {
                        radio.Number(last);
                    }
                }
            }
        }

        public void Console(string board, IUART uart) => consoles[board] = uart;

        public IUART ConsoleOf(string board) =>
            consoles.TryGetValue(board, out var uart) ? uart : throw new RecoverableException($"No console of {board}: air Console \"{board}\" sysbus.uart0");

        /// <summary>Everything as one line of JSON: nodes [name, x, y, z, on], links [from, to, kind, heard, sent, dBm, ms since the last].</summary>
        public string Json(double now)
        {
            lock(sync)
            {
                FormattableString Node(Node n) => $"[\"{n.Name}\",{n.X:0.##},{n.Y:0.##},{n.Z:0.##},{(n.Off ? 0 : 1)}]";
                var rows = new List<string>();
                foreach(var a in nodes)
                {
                    foreach(var b in nodes)
                    {
                        for(var kind = 0; kind < Kinds; kind++)
                        {
                            var link = links[kind, a.Index, b.Index];
                            if(link.Sent > 0)
                            {
                                rows.Add($"[{a.Index},{b.Index},{kind},{link.Heard},{link.Sent},{link.Rssi},{(link.Heard == 0 ? -1 : Math.Max(0, (int)((now - link.Last) * 1000)))}]");
                            }
                        }
                    }
                }
                return FormattableString.Invariant($"{{\"air\":{now:0.###},\"exponent\":{Exponent:0.##},\"nodes\":[") + string.Join(",", nodes.Select(n => FormattableString.Invariant(Node(n)))) + "],\"links\":[" + string.Join(",", rows) + "]}";
            }
        }

        /// <summary>A line from the Lab: "place name x y [z]", "off name", "on name", "wall a b dB", "loss percent".</summary>
        public void Obey(string line)
        {
            var w = line.Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries);
            var numbers = w.Select(x => double.TryParse(x, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var v) && !double.IsNaN(v) && Math.Abs(v) < 1e6 ? (double?)v : null).ToArray();
            if(w.Length == 2 && w[0] == "loss" && numbers[1] is double percent)
            {
                ExtraLoss = Math.Min(100, Math.Max(0, percent));
                return;
            }
            var node = w.Length > 1 ? NodeOf(w[1], false) : null;
            if(node == null)
            {
                return;
            }
            switch(w[0])
            {
            case "off": node.Off = true; break;
            case "on": node.Off = false; break;
            case "place" when w.Length >= 4 && numbers[2] is double x && numbers[3] is double y:
                node.X = x;
                node.Y = y;
                node.Z = w.Length > 4 && numbers[4] is double z ? z : node.Z;
                break;
            case "wall" when w.Length == 4 && NodeOf(w[2], false) != null && numbers[3] is double loss:
                Walls(w[1], w[2], loss);
                break;
            }
        }

        public void Walls(string a, string b, double loss)
        {
            lock(sync)
            {
                walls[Pair(NodeOf(a, true).Index, NodeOf(b, true).Index)] = loss;
            }
        }

        public string Links()
        {
            lock(sync)
            {
                var text = "";
                foreach(var a in nodes)
                {
                    foreach(var b in nodes.Where(n => n != a))
                    {
                        for(var kind = 0; kind < Kinds; kind++)
                        {
                            var link = links[kind, a.Index, b.Index];
                            if(link.Sent > 0)
                            {
                                text += $"{a.Name} -> {b.Name} {(AirKind)kind}: {link.Heard}/{link.Sent} at {link.Rssi} dBm\n";
                            }
                        }
                    }
                }
                return text;
            }
        }

        /// <summary>A long transmission begins (LoRa: up to seconds). Whoever hears it is called now, the frame itself follows with Send at its end.</summary>
        public void Announce(IAirRadio sender, AirFrame frame, Action<IAirRadio> heard)
        {
            var hearing = new List<IAirRadio>();
            lock(sync)
            {
                var from = radios.First(e => ReferenceEquals(e.Radio, sender)).Node;
                chirps.RemoveAll(other => other.Item1.End < frame.Start - 20);
                if(from.Off)
                {
                    return;
                }
                chirps.Add(Tuple.Create(frame, from));
                hearing.AddRange(radios.Where(e => e.Node != from && !e.Node.Off && e.Radio.AirKind == frame.Kind && e.Radio.Listens(frame)
                                                   && Received(from, e.Node, frame) > frame.Sensitivity).Select(e => e.Radio));
            }
            hearing.ForEach(heard);
        }

        /// <summary>The strongest announced transmission of this kind, rate and frequency that a board receives now, in dBm above its sensitivity.</summary>
        public double Activity(IAirRadio listener, double now, AirKind kind, int rate, double frequency)
        {
            lock(sync)
            {
                var me = radios.First(e => ReferenceEquals(e.Radio, listener)).Node;
                return chirps.Where(c => c.Item2 != me && !c.Item2.Off && !me.Off && c.Item1.Kind == kind && c.Item1.Rate == rate && c.Item1.Start <= now && c.Item1.End > now
                                         && Math.Abs(c.Item1.Frequency - frequency) < c.Item1.Bandwidth / 4)
                             .Select(c => Received(c.Item2, me, c.Item1) - c.Item1.Sensitivity).DefaultIfEmpty(double.NegativeInfinity).Max();
            }
        }

        /// <summary>Where a board is, in metres.</summary>
        public double[] PlaceOf(string board)
        {
            var node = NodeOf(board, true);
            return new[] { node.X, node.Y, node.Z };
        }

        /// <summary>Puts a frame on the air. Returns true when somebody it is addressed to acknowledged it.</summary>
        public bool Send(IAirRadio sender, IMachine machine, AirFrame frame, bool wantsAck = false)
        {
            List<Tuple<IAirRadio, int>> through = new List<Tuple<IAirRadio, int>>();
            var acknowledged = false;
            lock(sync)
            {
                var from = radios.First(e => ReferenceEquals(e.Radio, sender)).Node;
                frame.From = from.Name;
                if(from.Off)
                {
                    return false;
                }
                if(frame.Kind != AirKind.Lora)
                {
                    active.RemoveAll(other => other.Item1.End < frame.Start - 0.005);
                }
                foreach(var entry in radios)
                {
                    if(entry.Node == from || entry.Node.Off || entry.Radio.AirKind != frame.Kind)
                    {
                        continue;
                    }
                    var rssi = Received(from, entry.Node, frame) + Fading * Gauss();
                    var listens = entry.Radio.Listens(frame);
                    ref var link = ref links[(int)frame.Kind, from.Index, entry.Node.Index];
                    if(!listens)
                    {
                        continue;
                    }
                    link.Sent++;
                    if(!Comes(frame, rssi, from, entry.Node))
                    {
                        continue;
                    }
                    link.Heard++;
                    link.Rssi = (int)Math.Round(rssi);
                    link.Last = frame.End;
                    through.Add(Tuple.Create(entry.Radio, link.Rssi));
                    if(wantsAck && entry.Radio.Acknowledges(frame) && Comes(frame, rssi + Fading * Gauss(), entry.Node, from))
                    {
                        acknowledged = true;
                    }
                }
                if(frame.Kind != AirKind.Lora)
                {
                    active.Add(Tuple.Create(frame, from));
                }
            }
            var stamp = TimeDomainsManager.Instance.GetEffectiveVirtualTimeStamp();
            foreach(var one in through)
            {
                Chip(one.Item1).GetMachine().HandleTimeDomainEvent<AirFrame, int>(one.Item1.Hear, frame, one.Item2, stamp);
            }
            return acknowledged;
        }

        /// <summary>The time the medium is free again for somebody who listens before talking.</summary>
        public double BusyUntil(IAirRadio sender, double now, double frequency, double bandwidth)
        {
            lock(sync)
            {
                var me = radios.First(e => ReferenceEquals(e.Radio, sender)).Node;
                var free = now;
                foreach(var other in active)
                {
                    if(other.Item2 != me && other.Item1.End > free && other.Item1.Start <= now && Overlap(other.Item1, frequency, bandwidth)
                       && Received(other.Item2, me, other.Item1) > -85)
                    {
                        free = other.Item1.End;
                    }
                }
                return free;
            }
        }

        public void SetAxis(int node, int axis, double value)
        {
            lock(sync)
            {
                if(node >= nodes.Count)
                {
                    return;
                }
                var n = nodes[node];
                if(axis == 0) n.X = value; else if(axis == 1) n.Y = value; else n.Z = value;
            }
        }

        public double Axis(int node, int axis) => node >= nodes.Count ? 0 : axis == 0 ? nodes[node].X : axis == 1 ? nodes[node].Y : nodes[node].Z;

        public Link LinkOf(int kind, int from, int to) { lock(sync) { return links[kind, from, to]; } }

        public int Count => nodes.Count;

        private bool Comes(AirFrame frame, double rssi, Node from, Node to)
        {
            if(random.NextDouble() * 100 < ExtraLoss)
            {
                return false;
            }
            if(random.NextDouble() < 1 / (1 + Math.Exp((rssi - frame.Sensitivity) / 0.9)))
            {
                return false;
            }
            // LoRa: another spreading factor hardly disturbs, and of two alike the one that is 6 dB stronger comes through
            var lora = frame.Kind == AirKind.Lora;
            foreach(var other in lora ? chirps : active)
            {
                if(lora && other.Item1.Rate != frame.Rate)
                {
                    continue;
                }
                if(other.Item2 != from && other.Item2 != to && !(lora && other.Item2.Off) && other.Item1.Start < frame.End && other.Item1.End > frame.Start
                   && Overlap(other.Item1, frame.Frequency, frame.Bandwidth) && Received(other.Item2, to, other.Item1) > rssi - (lora ? 6 : 8))
                {
                    return false;
                }
            }
            return true;
        }

        private double Received(Node a, Node b, AirFrame frame)
        {
            // the first metre costs 40 dB at 2.4 GHz and less at a lower frequency (free space)
            var power = frame.Power + (frame.Frequency < 2000 ? 20 * Math.Log10(2440 / frame.Frequency) : 0);
            var d = Math.Sqrt((a.X - b.X) * (a.X - b.X) + (a.Y - b.Y) * (a.Y - b.Y) + (a.Z - b.Z) * (a.Z - b.Z));
            walls.TryGetValue(Pair(a.Index, b.Index), out var wall);
            return Math.Min(0, power - 40 - 10 * Exponent * Math.Log10(Math.Max(d, 0.1)) - wall);
        }

        private static bool Overlap(AirFrame other, double frequency, double bandwidth) =>
            Math.Abs(other.Frequency - frequency) < (other.Bandwidth + bandwidth) / 2;

        private static int Pair(int a, int b) => Math.Min(a, b) * 1000 + Math.Max(a, b);

        private double Gauss() => Math.Sqrt(-2 * Math.Log(1 - random.NextDouble())) * Math.Cos(2 * Math.PI * random.NextDouble());

        private Node NodeOf(string name, bool make)
        {
            lock(sync)
            {
                var node = nodes.FirstOrDefault(n => n.Name == name);
                if(node == null && make)
                {
                    if(nodes.Count == MaxNodes)
                    {
                        throw new RecoverableException($"The air has room for {MaxNodes} boards");
                    }
                    node = new Node { Name = name, Index = nodes.Count };
                    nodes.Add(node);
                }
                return node;
            }
        }

        public struct Link
        {
            public uint Sent, Heard;
            public int Rssi;
            public double Last;
        }

        private sealed class Node { public string Name; public int Index; public double X, Y, Z; public bool Off; }
        private sealed class Entry { public Node Node; public IAirRadio Radio; }

        private readonly List<Node> nodes = new List<Node>();
        private readonly List<Entry> radios = new List<Entry>();
        private readonly List<Tuple<AirFrame, Node>> active = new List<Tuple<AirFrame, Node>>();
        private readonly List<Tuple<AirFrame, Node>> chirps = new List<Tuple<AirFrame, Node>>();
        private readonly Dictionary<int, double> walls = new Dictionary<int, double>();
        private readonly Dictionary<string, IUART> consoles = new Dictionary<string, IUART>();
        private readonly Link[,,] links = new Link[Kinds, MaxNodes, MaxNodes];
        private readonly Random random = new Random(2400);
        private readonly object sync = new object();
    }

    /// <summary>What the Lab reads and sets, on one machine's bus. Not hardware.
    ///   0x000 number of boards      0x010 + 16 n + 4 axis   place of board n in mm (signed)      0x200 extra loss in 0.1 %
    ///   0x1000 + kind * 0x4000 + (from * 24 + to) * 16      frames heard, frames sent, RSSI + 256, ms since the last one
    /// It is a serial port too: twice a second a line with everything (RadioAir.Json), and it takes the lines of RadioAir.Obey.</summary>
    public sealed class AirPort : IDoubleWordPeripheral, IKnownSize, IUART
    {
        public AirPort(IMachine machine)
        {
            this.machine = machine;
            clock = new LimitTimer(machine.ClockSource, 1000, this, "line", 500, Direction.Ascending, true, WorkMode.Periodic, true, true);
            clock.LimitReached += () =>
            {
                if(Air != null)
                {
                    foreach(var c in System.Text.Encoding.UTF8.GetBytes(Air.Json(machine.ElapsedVirtualTime.TimeElapsed.TotalSeconds) + "\n"))
                    {
                        CharReceived?.Invoke(c);
                    }
                }
            };
        }

        public event Action<byte> CharReceived;
        public uint BaudRate => 115200;
        public Bits StopBits => Bits.One;
        public Parity ParityBit => Parity.None;

        public void WriteChar(byte value)
        {
            if(value == '\n')
            {
                Air?.Obey(line.TrimEnd('\r'));
                line = "";
            }
            else if(line.Length < 200)
            {
                line += (char)value;
            }
        }

        public RadioAir Air { get; set; }
        public long Size => 0x10000;

        public void Reset()
        {
        }

        public uint ReadDoubleWord(long offset)
        {
            if(Air == null)
            {
                return 0;
            }
            if(offset == 0)
            {
                return (uint)Air.Count;
            }
            if(offset >= 0x10 && offset < 0x190)
            {
                return (uint)(int)Math.Round(Air.Axis((int)(offset - 0x10) / 16, (int)(offset & 0xF) / 4) * 1000);
            }
            if(offset == 0x200)
            {
                return (uint)Math.Round(Air.ExtraLoss * 10);
            }
            if(offset < 0x1000)
            {
                return 0;
            }
            var at = (int)(offset - 0x1000);
            var kind = at / 0x4000;
            var pair = at % 0x4000 / 16;
            if(kind >= RadioAir.Kinds || pair >= RadioAir.MaxNodes * RadioAir.MaxNodes)
            {
                return 0;
            }
            var link = Air.LinkOf(kind, pair / RadioAir.MaxNodes, pair % RadioAir.MaxNodes);
            switch(at & 0xC)
            {
            case 0: return link.Heard;
            case 4: return link.Sent;
            case 8: return link.Heard == 0 ? 0 : (uint)(link.Rssi + 256);
            default: return link.Heard == 0 ? uint.MaxValue : (uint)Math.Max(0, (machine.ElapsedVirtualTime.TimeElapsed.TotalSeconds - link.Last) * 1000);
            }
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            // A slider is written on every step: only a new value counts, or it would undo what was dragged on the map.
            if(Air == null || (written.TryGetValue(offset, out var before) && before == value))
            {
                return;
            }
            written[offset] = value;
            if(offset >= 0x10 && offset < 0x190)
            {
                Air.SetAxis((int)(offset - 0x10) / 16, (int)(offset & 0xF) / 4, (int)value / 1000.0);
            }
            else if(offset == 0x200)
            {
                Air.ExtraLoss = value / 10.0;
            }
        }

        private readonly Dictionary<long, uint> written = new Dictionary<long, uint>();
        private string line = "";
        private readonly LimitTimer clock;
        private readonly IMachine machine;
    }

    /// <summary>A serial port of another machine on this one's bus: the Lab connects the ports of one machine of a run. Not hardware.
    ///   sysbus.far1 Show air "garage"            its console
    ///   sysbus.far2 ShowPort "garage" "uart2"    another port of it</summary>
    public sealed class FarConsole : IDoubleWordPeripheral, IKnownSize, IUART
    {
        public long Size => 0x100;
        public event Action<byte> CharReceived;
        public uint BaudRate => 115200;
        public Bits StopBits => Bits.One;
        public Parity ParityBit => Parity.None;

        public void Show(RadioAir air, string board) => Take(air.ConsoleOf(board));

        public void ShowPort(string board, string port)
        {
            var emulation = EmulationManager.Instance.CurrentEmulation;
            if(!emulation.TryGetMachineByName(board, out var machine) || !machine.TryGetByName<IUART>("sysbus." + port, out var found))
            {
                throw new RecoverableException($"There is no serial port {port} on {board}.");
            }
            Take(found);
        }

        private void Take(IUART one)
        {
            uart = one;
            uart.CharReceived += c => CharReceived?.Invoke(c);
        }

        public void WriteChar(byte value) =>
            uart?.GetMachine().HandleTimeDomainEvent<byte>(uart.WriteChar, value, TimeDomainsManager.Instance.GetEffectiveVirtualTimeStamp());

        public uint ReadDoubleWord(long offset) => 0;
        public void WriteDoubleWord(long offset, uint value) { }
        public void Reset() { }

        private IUART uart;
    }

    /// <summary>Renode's nRF52840 radio on this air: power and mode from its registers, RSSI and CRC result for its reader.</summary>
    public sealed class NordicOnAir : IAirGuest
    {
        public IPeripheral Chip => Radio;

        public NordicOnAir(RadioAir air, NRF52840_Radio radio, string board)
        {
            this.air = air;
            Radio = radio;
            machine = radio.GetMachine();
            radio.FrameSent += Sent;
            machine.SystemBus.SetHookAfterPeripheralRead<uint>(radio, (value, offset) => (uint)-rssi, new Antmicro.Renode.Core.Range(0x548, 4));
        }

        public NRF52840_Radio Radio { get; }
        public AirKind AirKind => Mode == 15 ? AirKind.Ieee802154 : AirKind.Ble;

        public void Reset()
        {
        }

        public bool Listens(AirFrame frame) =>
            Radio.Receiving && Math.Abs(frame.Frequency - Radio.Frequency) < 0.5 && Fits(frame.Rate)
            && (Mode == 15 || BitConverter.ToUInt32(frame.Data, 0) == Radio.AccessAddress);

        public void Hear(AirFrame frame, int strength)
        {
            rssi = Math.Max(-127, strength);
            Radio.ReceiveFrame(frame.Data, null);
        }

        public bool Acknowledges(AirFrame frame) => false;

        private uint Mode => Radio.ReadDoubleWord(0x510) & 0xF;

        private bool Fits(int rate) => rate == (int)Mode || (rate == 5 || rate == 6) && (Mode == 5 || Mode == 6);

        private void Sent(IRadio _, byte[] data)
        {
            var mode = (int)Mode;
            var start = machine.ElapsedVirtualTime.TimeElapsed.TotalSeconds;
            var perByte = mode == 4 ? 4e-6 : mode == 5 ? 64e-6 : mode == 6 ? 16e-6 : mode == 15 ? 32e-6 : 8e-6;
            air.Send(this, machine, new AirFrame
            {
                Kind = AirKind,
                Data = data,
                Frequency = Radio.Frequency,
                Bandwidth = 2,
                Power = (sbyte)Radio.ReadDoubleWord(0x50C),
                Sensitivity = mode == 4 ? -92 : mode == 5 ? -103 : mode == 6 ? -99 : mode == 15 ? -100 : -95,
                Start = start,
                End = start + (data.Length + 4) * perByte,
                Rate = mode,
            });
        }

        private int rssi = -60;
        private readonly RadioAir air;
        private readonly IMachine machine;
    }

    /// <summary>What the Espressif radios have in common.</summary>
    public abstract class EspRadioBase : IAirRadio
    {
        protected EspRadioBase(IMachine machine)
        {
            this.machine = machine;
        }

        public RadioAir Air { get; set; }
        public string Board { get; set; }
        public abstract AirKind AirKind { get; }
        public abstract bool Listens(AirFrame frame);
        public abstract void Hear(AirFrame frame, int rssi);
        public abstract bool Acknowledges(AirFrame frame);
        public abstract void Reset();

        /// <summary>The last byte of the board's address, for a radio that keeps its own.</summary>
        public virtual void Number(byte last)
        {
        }

        /// <summary>Each board draws its own numbers, the same ones in every run.</summary>
        protected Random Dice => dice ?? (dice = new Random((Board ?? "").Aggregate((int)AirKind + 17, (h, c) => unchecked(h * 31 + c))));

        protected double Now => machine.ElapsedVirtualTime.TimeElapsed.TotalSeconds;

        protected void After(double seconds, Action action) =>
            machine.ScheduleAction(TimeInterval.FromMicroseconds((ulong)Math.Max(1, Math.Round(seconds * 1e6))), _ => action(), "radio");

        protected readonly IMachine machine;
        private Random dice;
    }
}
