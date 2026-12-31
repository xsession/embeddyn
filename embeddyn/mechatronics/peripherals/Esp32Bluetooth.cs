// The Bluetooth LE controller of the ESP32, below the HCI: the host stack of the firmware (Bluedroid or NimBLE) runs as it is and talks
// to this model instead of Espressif's controller, whose code sits in the chip's mask ROM and is not public. Needs RadioAir.cs.
//
//   sysbus LoadSymbolsFrom @firmware.elf        the entry points of the controller library are found by name
//   sysbus.bt Hook                              sends them to the shim in the boot ROM (tools/esp32/bootrom/rom.c)
//
// On the air it speaks the link layer of Bluetooth 4.2: advertising with scan requests and responses, scanning, connections in both
// roles with channel hopping, acknowledgement and repetition, the control procedures a host needs. The frames are those of Renode's
// nRF52840 radio (access address, header, payload), so the two kinds of boards hear each other.
//
// Not modelled: Bluetooth Classic (its HCI commands are accepted and nothing happens), encryption and pairing, the 2 M and coded PHYs,
// extended advertising, privacy (resolving list), and that Wi-Fi and Bluetooth of one chip share a receiver.
using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;

using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.CPU;

namespace Antmicro.Renode.Peripherals.Wireless
{
    public sealed class Esp32Bluetooth : EspRadioBase, IDoubleWordPeripheral, IKnownSize
    {
        public Esp32Bluetooth(IMachine machine) : base(machine)
        {
            Clear();
        }

        public long Size => 0x100;
        public override AirKind AirKind => AirKind.Ble;
        public string Mac { get; set; } = "24:0A:C4:00:00:02";
        public double TxPower { get; set; } = 3;
        public bool Trace { get; set; }
        public string State => $"advertising {advertising}, scanning {scanning}, {links.Count} connection(s), {sentFrames} frames sent, {heardFrames} heard";

        public override void Number(byte last) => Mac = Mac.Substring(0, 15) + ((byte)(last + 2)).ToString("X2");      // as the ESP32 counts its addresses

        public override void Reset()
        {
            Array.Clear(box, 0, box.Length);
            Clear();
        }

        /// <summary>Sends the firmware's calls into the controller library to the shim in the ROM.</summary>
        public void Hook()
        {
            var to = new Dictionary<string, string>
            {
                { "btdm_osi_funcs_register", "rom_bt_osi" }, { "btdm_controller_init", "rom_bt_init" }, { "btdm_controller_deinit", "rom_bt_zero" },
                { "btdm_controller_enable", "rom_bt_enable" }, { "btdm_controller_disable", "rom_bt_disable" },
                { "btdm_controller_get_mode", "rom_bt_mode" }, { "API_vhci_host_register_callback", "rom_bt_host" },
                { "API_vhci_host_send_packet", "rom_bt_send" }, { "API_vhci_host_check_send_available", "rom_bt_one" },
                { "btdm_lpclk_select_src", "rom_bt_one" }, { "btdm_lpclk_set_div", "rom_bt_one" }, { "btdm_power_state_active", "rom_bt_one" },
                { "btdm_wakeup_request", "rom_bt_one" },
            };
            foreach(var name in new[] { "btdm_rf_bb_init_phase2", "btdm_controller_enable_sleep", "btdm_controller_set_sleep_mode",
                "btdm_controller_get_sleep_mode", "btdm_controller_scan_duplicate_list_clear", "btdm_dispatch_work_to_controller",
                "btdm_in_wakeup_requesting_set", "ble_txpwr_set", "ble_txpwr_get", "bredr_txpwr_set", "bredr_txpwr_get", "bredr_sco_datapath_set",
                "sdk_config_set_bt_pll_track_enable", "sdk_config_set_uart_flow_ctrl_enable", "config_bt_funcs_reset", "config_ble_funcs_reset",
                "config_btdm_funcs_reset", "arr_stack_enableMultiConnVsCmd", "adv_stack_enableClearLegacyAdvVsCmd",
                "advFilter_stack_enableDupExcListVsCmd", "bt_stack_enableCoexVsCmd", "bt_stack_enableSecCtrlVsCmd",
                "scan_stack_enableAdvFlowCtrlVsCmd", "esp_bt_controller_shutdown" })
            {
                to[name] = "rom_bt_zero";
            }
            var done = 0;
            foreach(var pair in to)
            {
                if(!machine.SystemBus.TryGetAllSymbolAddresses(pair.Key, out var places))
                {
                    continue;
                }
                var target = machine.SystemBus.GetSymbolAddress(pair.Value);
                foreach(var cpu in machine.SystemBus.GetCPUs().OfType<ICPUWithHooks>())
                {
                    cpu.AddHook(places.First(), (c, _) => c.PC = target);
                }
                done++;
            }
            if(done == 0)
            {
                this.Log(LogLevel.Info, "The firmware has no Bluetooth controller library (or its .elf has no symbols)");
            }
        }

        // -- the mailbox --------------------------------------------------------------------------------------------------------------
        public uint ReadDoubleWord(long offset)
        {
            lock(sync)
            {
                if(offset == 0x08)
                {
                    return toHost.Count == 0 ? 0 : (uint)toHost.Peek().Length;
                }
                return offset == 0x10 ? 0 : box[offset / 4];
            }
        }

        public void WriteDoubleWord(long offset, uint value)
        {
            lock(sync)
            {
                box[offset / 4] = value;
                if(offset == 0x04)
                {
                    FromHost(machine.SystemBus.ReadBytes(box[0], (int)value));
                }
                else if(offset == 0x0C && toHost.Count > 0)
                {
                    machine.SystemBus.WriteBytes(toHost.Dequeue(), value);
                }
            }
        }

        // -- HCI ----------------------------------------------------------------------------------------------------------------------
        private void FromHost(byte[] packet)
        {
            if(packet.Length >= 4 && packet[0] == 1)
            {
                var opcode = packet[1] | packet[2] << 8;
                Command(opcode, packet.Skip(4).Take(packet[3]).ToArray());
            }
            else if(packet.Length >= 5 && packet[0] == 2)
            {
                var link = links.FirstOrDefault(l => l.Handle == ((packet[1] | packet[2] << 8) & 0xFFF));
                if(link == null)
                {
                    return;
                }
                var start = (packet[2] >> 4 & 3) != 1;
                var data = packet.Skip(5).Take(packet[3] | packet[4] << 8).ToArray();
                for(var at = 0; at == 0 || at < data.Length; at += link.MaxTx)
                {
                    var last = at + link.MaxTx >= data.Length;
                    link.Out.Enqueue(new Pdu { Llid = start && at == 0 ? 2 : 1, Data = data.Skip(at).Take(link.MaxTx).ToArray(), Packet = last });
                }
            }
        }

        private void Command(int opcode, byte[] p)
        {
            if(Trace)
            {
                this.Log(LogLevel.Info, "HCI command {0:X4} {1}", opcode, BitConverter.ToString(p));
            }
            Connection link;
            switch(opcode)
            {
            case 0x0C03:
                Clear();
                break;
            case 0x1001:                                                         // version 4.2, Espressif
                Complete(opcode, 0, 8, 1, 0, 8, 0x60, 0, 1, 0);
                return;
            case 0x1002:                                                         // supported commands
                Complete(opcode, new byte[] { 0 }.Concat(Enumerable.Repeat((byte)0xFF, 28)).Concat(new byte[36]).ToArray());
                return;
            case 0x1003:
                Complete(opcode, new byte[] { 0 }.Concat(Features).ToArray());
                return;
            case 0x1004:
                Complete(opcode, new byte[] { 0, p[0], 1 }.Concat(p[0] == 0 ? Features : p[0] == 1 ? new byte[] { 3, 0, 0, 0, 0, 0, 0, 0 } : new byte[8]).ToArray());
                return;
            case 0x1005:                                                         // buffers for Classic: 1021 bytes, 9 packets
                Complete(opcode, 0, 0xFD, 0x03, 60, 9, 0, 0, 0);
                return;
            case 0x1009:
                Complete(opcode, new byte[] { 0 }.Concat(PublicAddress).ToArray());
                return;
            case 0x100B:
                Complete(opcode, 0, 0, 0);
                return;
            case 0x0406:
                link = Find(p);
                Status(opcode, link == null ? 0x02 : 0);
                if(link != null)
                {
                    link.Terminate(p[2]);
                }
                return;
            case 0x041D:
                link = Find(p);
                Status(opcode, link == null ? 0x02 : 0);
                if(link != null)
                {
                    Event(0x0C, 0, p[0], p[1], 8, 0x60, 0, 1, 0);
                }
                return;
            case 0x1405:
                link = Find(p);
                Complete(opcode, 0, p[0], p[1], (byte)(link?.Rssi ?? 127));
                return;
            case 0x0C2D:
                Complete(opcode, 0, p[0], p[1], (byte)(sbyte)TxPower);
                return;
            case 0x2002:
                Complete(opcode, 0, 251, 0, 10);
                return;
            case 0x2003:                                                         // reject, peripheral features, data length extension
                Complete(opcode, 0, 0x2C, 0, 0, 0, 0, 0, 0, 0);
                return;
            case 0x2005:
                randomAddress = p.Take(6).ToArray();
                break;
            case 0x2006:
                advInterval = Math.Max(20e-3, (p[0] | p[1] << 8) * 0.625e-3);
                advType = p[4];
                advOwn = p[5];
                advPeer = p.Skip(6).Take(7).ToArray();
                advChannels = (p[13] & 7) == 0 ? 7 : p[13] & 7;
                break;
            case 0x2007:
                Complete(opcode, 0, (byte)(sbyte)TxPower);
                return;
            case 0x2008:
                advData = p.Skip(1).Take(Math.Min((int)p[0], 31)).ToArray();
                break;
            case 0x2009:
                scanData = p.Skip(1).Take(Math.Min((int)p[0], 31)).ToArray();
                break;
            case 0x200A:
                if(p[0] == 1 && !advertising)
                {
                    advertising = true;
                    var mine = ++advRun;
                    After(1e-3, () => Advertise(mine));
                }
                else if(p[0] == 0)
                {
                    advertising = false;
                }
                break;
            case 0x200B:
                scanActive = p[0] == 1;
                scanInterval = Math.Max(2.5e-3, (p[1] | p[2] << 8) * 0.625e-3);
                scanWindow = Math.Min(scanInterval, (p[3] | p[4] << 8) * 0.625e-3);
                scanOwn = p[5];
                break;
            case 0x200C:
                scanning = p[0] == 1;
                scanOnce = p[1] != 0;
                reported.Clear();
                HopScan();
                break;
            case 0x200D:
                if(initiating != null)
                {
                    Status(opcode, 0x0C);
                    return;
                }
                scanInterval = Math.Max(2.5e-3, (p[0] | p[1] << 8) * 0.625e-3);
                scanWindow = Math.Min(scanInterval, (p[2] | p[3] << 8) * 0.625e-3);
                initiating = p;
                Status(opcode, 0);
                HopScan();
                return;
            case 0x200E:
                Complete(opcode, (byte)(initiating == null ? 0x0C : 0));
                if(initiating != null)
                {
                    initiating = null;
                    Connected(0x02, null);
                }
                return;
            case 0x200F:
            case 0x202A:
                Complete(opcode, 0, 12);
                return;
            case 0x2013:
                link = Find(p);
                Status(opcode, link == null ? 0x02 : 0);
                link?.Update(p[4] | p[5] << 8, p[6] | p[7] << 8, p[8] | p[9] << 8);
                return;
            case 0x2015:
                link = Find(p);
                Complete(opcode, new byte[] { (byte)(link == null ? 2 : 0), p[0], p[1] }.Concat(link?.Map ?? new byte[5]).ToArray());
                return;
            case 0x2016:
                link = Find(p);
                Status(opcode, link == null ? 0x02 : 0);
                link?.AskFeatures();
                return;
            case 0x2017:                                                         // AES-128, bytes the other way round
                Complete(opcode, new byte[] { 0 }.Concat(Aes(p.Take(16), p.Skip(16).Take(16))).ToArray());
                return;
            case 0x2018:
                var bytes = new byte[8];
                Dice.NextBytes(bytes);
                Complete(opcode, new byte[] { 0 }.Concat(bytes).ToArray());
                return;
            case 0x2019:
                Status(opcode, 0x1A);                                            // encryption is not modelled
                return;
            case 0x201C:
                Complete(opcode, 0, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0x03, 0, 0);
                return;
            case 0x2022:
                link = Find(p);
                link?.AskLength(p[2] | p[3] << 8);
                Complete(opcode, (byte)(link == null ? 2 : 0), p[0], p[1]);
                return;
            case 0x2023:
                Complete(opcode, 0, (byte)suggested, 0, (byte)((suggested + 14) * 8), (byte)((suggested + 14) * 8 >> 8));
                return;
            case 0x2024:
                suggested = Math.Max(27, Math.Min(251, p[0] | p[1] << 8));
                break;
            case 0x202F:
                Complete(opcode, 0, 251, 0, 0x48, 0x08, 251, 0, 0x48, 0x08);
                return;
            case 0x0401:                                                         // Classic: inquiry, connect, authenticate, name
            case 0x0405:
            case 0x0411:
            case 0x0413:
            case 0x0419:
            case 0x041B:
                Status(opcode, 0x11);
                return;
            case 0x0C35:                                                         // host's number of completed packets: no answer
                return;
            }
            // whatever else a host sets up: accepted
            Complete(opcode, opcode == 0x0C14 ? new byte[249] : new byte[] { 0, 0, 0, 0, 0, 0, 0, 0, 0 });
        }

        private void Complete(int opcode, params byte[] result) => Event(0x0E, new byte[] { 5, (byte)opcode, (byte)(opcode >> 8) }.Concat(result).ToArray());
        private void Status(int opcode, int status) => Event(0x0F, (byte)status, 5, (byte)opcode, (byte)(opcode >> 8));

        private void Event(int code, params byte[] data)
        {
            if(Trace)
            {
                this.Log(LogLevel.Info, "HCI event {0:X2} {1}", code, BitConverter.ToString(data));
            }
            toHost.Enqueue(new byte[] { 4, (byte)code, (byte)data.Length }.Concat(data).ToArray());
        }

        private Connection Find(byte[] p) => links.FirstOrDefault(l => l.Handle == ((p[0] | p[1] << 8) & 0xFFF));

        // -- advertising --------------------------------------------------------------------------------------------------------------
        private void Advertise(int run)
        {
            lock(sync)
            {
                if(!advertising || run != advRun)
                {
                    return;
                }
                var type = advType == 0 ? 0 : advType == 2 ? 6 : advType == 3 ? 2 : 1;               // ADV_IND, SCAN_IND, NONCONN_IND, DIRECT_IND
                var own = Own(advOwn);
                var body = own.Concat(type == 1 ? advPeer.Skip(1) : advData).ToArray();
                var header = type | (advOwn & 1) << 6 | (type == 1 && advPeer[0] == 1 ? 0x80 : 0);
                NextAdvertisement(run, 0, header, body);
            }
        }

        private void NextAdvertisement(int run, int index, int header, byte[] body)
        {
            lock(sync)
            {
                if(!advertising || run != advRun)
                {
                    return;
                }
                while(index < 3 && (advChannels & 1 << index) == 0)
                {
                    index++;
                }
                if(index == 3)
                {
                    advListen = 0;
                    After(Math.Max(1e-3, advInterval - 3 * 1.5e-3) + Dice.NextDouble() * 10e-3, () => Advertise(run));
                    return;
                }
                var end = Transmit(AdvertisingAddress, header, body, AdvFrequency[index]);
                advListen = AdvFrequency[index];
                After(end - Now + 1.1e-3, () => NextAdvertisement(run, index + 1, header, body));
            }
        }

        // -- scanning and connecting --------------------------------------------------------------------------------------------------
        private void HopScan()
        {
            var run = ++scanRun;
            scanIndex = 2;
            if(scanning || initiating != null)
            {
                scanOpen = true;
                Hop(run);
            }
            else
            {
                scanOpen = false;
            }
        }

        private void Hop(int run)
        {
            if(run != scanRun)
            {
                return;
            }
            scanIndex = (scanIndex + 1) % 3;
            scanOpen = true;
            if(scanWindow < scanInterval)
            {
                After(scanWindow, () => { lock(sync) { if(run == scanRun) { scanOpen = false; } } });
            }
            After(scanInterval, () => { lock(sync) { Hop(run); } });
        }

        // -- the air ------------------------------------------------------------------------------------------------------------------
        public override bool Acknowledges(AirFrame frame) => false;

        public override bool Listens(AirFrame frame)
        {
            if(frame.Rate != 3)
            {
                return false;
            }
            lock(sync)
            {
                var address = BitConverter.ToUInt32(frame.Data, 0);
                if(address == AdvertisingAddress)
                {
                    return (scanning || initiating != null) && scanOpen && Math.Abs(frame.Frequency - AdvFrequency[scanIndex]) < 0.5
                        || advertising && Math.Abs(frame.Frequency - advListen) < 0.5;
                }
                return links.Any(l => l.Address == address && Math.Abs(l.Frequency - frame.Frequency) < 0.5);
            }
        }

        public override void Hear(AirFrame frame, int rssi) => After(Math.Max(1e-6, frame.End - Now), () =>
        {
            lock(sync)
            {
                heardFrames++;
                var data = frame.Data;
                var address = BitConverter.ToUInt32(data, 0);
                var body = data.Skip(6).Take(data[5]).ToArray();
                if(address == AdvertisingAddress)
                {
                    HearAdvertising(data[4], body, frame, rssi);
                }
                else
                {
                    links.FirstOrDefault(l => l.Address == address)?.Hear(data[4], body, rssi);
                }
            }
        });

        private void HearAdvertising(int header, byte[] body, AirFrame frame, int rssi)
        {
            var type = header & 0xF;
            if(body.Length < 6)
            {
                return;
            }
            if((type == 3 || type == 5) && advertising && Math.Abs(frame.Frequency - advListen) < 0.5 && body.Length >= 12
               && body.Skip(6).Take(6).SequenceEqual(Own(advOwn)))
            {
                if(type == 3 && (advType == 0 || advType == 2))                                       // SCAN_REQ: SCAN_RSP after 150 us
                {
                    var answer = Own(advOwn).Concat(scanData).ToArray();
                    var frequency = frame.Frequency;
                    After(150e-6, () => { lock(sync) { Transmit(AdvertisingAddress, 4 | (advOwn & 1) << 6, answer, frequency); } });
                }
                else if(type == 5 && body.Length >= 34 && advType != 2 && advType != 3)               // CONNECT_IND
                {
                    advertising = false;
                    var link = new Connection(this, false, body.Skip(12).ToArray(), (header >> 6) & 1, body.Take(6).ToArray(), frame.End);
                    links.Add(link);
                    Connected(0, link);
                }
                return;
            }
            var sender = body.Take(6).ToArray();
            var random_ = (header >> 6) & 1;
            if(initiating != null && (type == 0 || type == 1) && initiating[5] == random_ && initiating.Skip(6).Take(6).SequenceEqual(sender))
            {
                var p = initiating;
                initiating = null;
                scanRun++;
                scanOpen = false;
                var own = Own(p[12]);
                var access = new byte[4];
                Dice.NextBytes(access);
                access[3] = (byte)(access[3] & 0x3F | 0x40);
                var interval = Math.Max(6, p[15] | p[16] << 8);
                var lldata = access.Concat(new byte[] { (byte)Dice.Next(256), (byte)Dice.Next(256), (byte)Dice.Next(256), 2, 1, 0,
                    (byte)interval, (byte)(interval >> 8), p[17], p[18], p[19], p[20], 0xFF, 0xFF, 0xFF, 0xFF, 0x1F, (byte)Dice.Next(5, 17) }).ToArray();
                var frequency = frame.Frequency;
                After(150e-6, () =>
                {
                    lock(sync)
                    {
                        var end = Transmit(AdvertisingAddress, 5 | (p[12] & 1) << 6 | random_ << 7, own.Concat(sender).Concat(lldata).ToArray(), frequency);
                        var link = new Connection(this, true, lldata, random_, sender, end);
                        links.Add(link);
                        Connected(0, link);
                        if(scanning)
                        {
                            HopScan();
                        }
                    }
                });
                return;
            }
            if(!scanning || type != 0 && type != 1 && type != 2 && type != 4 && type != 6)
            {
                return;
            }
            var name = BitConverter.ToString(sender) + (type == 4 ? "r" : "a");
            var fresh = reported.Add(name);
            if(fresh || !scanOnce)
            {
                var data = type == 1 ? new byte[0] : body.Skip(6).ToArray();
                var kind = type == 0 ? 0 : type == 1 ? 1 : type == 6 ? 2 : type == 2 ? 3 : 4;
                Event(0x3E, new byte[] { 2, 1, (byte)kind, (byte)random_ }.Concat(sender).Concat(new[] { (byte)data.Length }).Concat(data)
                    .Concat(new[] { (byte)(sbyte)rssi }).ToArray());
            }
            if(scanActive && (type == 0 || type == 6) && (!scanOnce || !reported.Contains(BitConverter.ToString(sender) + "r")))
            {
                var own = Own(scanOwn);
                var frequency = frame.Frequency;
                After(150e-6, () => { lock(sync) { Transmit(AdvertisingAddress, 3 | (scanOwn & 1) << 6 | random_ << 7, own.Concat(sender).ToArray(), frequency); } });
            }
        }

        private void Connected(int status, Connection link)
        {
            var data = new List<byte> { 1, (byte)status };
            if(link == null)
            {
                data.AddRange(new byte[17]);
            }
            else
            {
                link.Handle = Enumerable.Range(0, 16).First(h => links.All(l => l == link || l.Handle != h));
                data.AddRange(new byte[] { (byte)link.Handle, 0, (byte)(link.Central ? 0 : 1), (byte)link.PeerType });
                data.AddRange(link.Peer);
                data.AddRange(new byte[] { (byte)link.Interval, (byte)(link.Interval >> 8), (byte)link.Latency, (byte)(link.Latency >> 8),
                    (byte)link.Timeout, (byte)(link.Timeout >> 8), 0 });
            }
            Event(0x3E, data.ToArray());
        }

        // returns the end of the frame, in seconds
        private double Transmit(uint address, int header, byte[] body, double frequency)
        {
            var end = Now + (body.Length + 10) * 8e-6;
            sentFrames++;
            Air?.Send(this, machine, new AirFrame
            {
                Kind = AirKind.Ble,
                Data = BitConverter.GetBytes(address).Concat(new[] { (byte)header, (byte)body.Length }).Concat(body).Concat(new byte[2]).ToArray(),
                Frequency = frequency, Bandwidth = 2, Power = TxPower, Sensitivity = -94, Start = Now, End = end, Rate = 3,
            });
            return end;
        }

        private byte[] PublicAddress => Mac.Split(':').Reverse().Select(b => Convert.ToByte(b, 16)).ToArray();
        private byte[] Own(int kind) => (kind & 1) == 1 ? randomAddress : PublicAddress;

        private static byte[] Aes(IEnumerable<byte> key, IEnumerable<byte> text)
        {
            using(var aes = System.Security.Cryptography.Aes.Create())
            {
                aes.Key = key.Reverse().ToArray();
                return aes.EncryptEcb(text.Reverse().ToArray(), PaddingMode.None).Reverse().ToArray();
            }
        }

        private void Clear()
        {
            toHost.Clear();
            links.Clear();
            reported.Clear();
            advertising = scanning = scanOpen = false;
            advRun++;
            scanRun++;
            initiating = null;
            advInterval = 1.28;
            advChannels = 7;
            advData = scanData = new byte[0];
            advPeer = new byte[7];
            randomAddress = new byte[6];
            scanInterval = scanWindow = 10e-3;
            suggested = 27;
            advListen = 0;
        }

        private const uint AdvertisingAddress = 0x8E89BED6;
        private static readonly double[] AdvFrequency = { 2402, 2426, 2480 };
        // what the ESP32 says it can (BR/EDR and LE)
        private static readonly byte[] Features = { 0xBF, 0xEE, 0xCD, 0xFE, 0xDB, 0xFF, 0x7B, 0x87 };

        private readonly uint[] box = new uint[64];
        private readonly Queue<byte[]> toHost = new Queue<byte[]>();
        private readonly List<Connection> links = new List<Connection>();
        private readonly HashSet<string> reported = new HashSet<string>();
        private readonly object sync = new object();
        private bool advertising, scanning, scanActive, scanOnce, scanOpen;
        private int advType, advOwn, advChannels, advRun, scanOwn, scanRun, scanIndex, suggested;
        private double advInterval, scanInterval, scanWindow, advListen;
        private byte[] advData, scanData, advPeer, randomAddress, initiating;
        private ulong sentFrames, heardFrames;

        private struct Pdu { public int Llid; public byte[] Data; public bool Packet; }

        /// <summary>One connection: events at the interval, a new channel each time, every packet acknowledged by the next.</summary>
        private sealed class Connection
        {
            public Connection(Esp32Bluetooth radio, bool central, byte[] setup, int peerType, byte[] peer, double end)
            {
                this.radio = radio;
                Central = central;
                PeerType = peerType;
                Peer = peer;
                Address = BitConverter.ToUInt32(setup, 0);
                Interval = setup[10] | setup[11] << 8;
                Latency = setup[12] | setup[13] << 8;
                Timeout = setup[14] | setup[15] << 8;
                Map = setup.Skip(16).Take(5).ToArray();
                hop = setup[21] & 0x1F;
                anchor = end + 1.25e-3 + (setup[8] | setup[9] << 8) * 1.25e-3;
                lastHeard = end;
                counter = -1;
                Plan();
                if(radio.suggested > 27)
                {
                    AskLength(radio.suggested);
                }
            }

            public int Handle, PeerType, Interval, Latency, Timeout, MaxTx = 27, Rssi = 127;
            public byte[] Peer, Map;
            public bool Central;
            public uint Address;
            public double Frequency;
            public readonly Queue<Pdu> Out = new Queue<Pdu>();

            public void Terminate(int reason)
            {
                closing = reason;
                Control(0x02, (byte)reason);
            }

            public void AskFeatures()
            {
                asked = true;
                Control(Central ? 0x08 : 0x0E, 0x2C, 0, 0, 0, 0, 0, 0, 0);
            }

            public void AskLength(int octets)
            {
                own = Math.Max(27, Math.Min(251, octets));
                Control(0x14, Lengths());
            }

            public void Update(int interval, int latency, int timeout)
            {
                if(Central)
                {
                    pending = new[] { interval, latency, timeout, counter + 8 };
                    Control(0x00, 2, 1, 0, (byte)interval, (byte)(interval >> 8), (byte)latency, (byte)(latency >> 8), (byte)timeout,
                        (byte)(timeout >> 8), (byte)pending[3], (byte)(pending[3] >> 8));
                }
                else
                {
                    Control(0x0F, (byte)interval, (byte)(interval >> 8), (byte)interval, (byte)(interval >> 8), (byte)latency, (byte)(latency >> 8),
                        (byte)timeout, (byte)(timeout >> 8), 0, 0, 0, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF);
                }
            }

            public void Hear(int header, byte[] body, int rssi)
            {
                if(closed)
                {
                    return;
                }
                lastHeard = radio.Now;
                Rssi = rssi;
                Acknowledge((header >> 2) & 1);
                if(((header >> 3) & 1) == expected)
                {
                    expected ^= 1;
                    Take(header & 3, body);
                    if(closed)
                    {
                        return;
                    }
                }
                var more = (header & 0x10) != 0;
                if(!Central)
                {
                    radio.After(150e-6, () => { lock(radio.sync) { Say(); } });
                }
                else
                {
                    answered = true;
                    if((more || control.Count + Out.Count > 0 || inFlight != null) && radio.Now < anchor + Interval * 1.25e-3 - 6e-3)
                    {
                        radio.After(150e-6, () => { lock(radio.sync) { Say(); } });
                    }
                }
            }

            private void Acknowledge(int nesn)
            {
                if(!said || nesn == sequence)
                {
                    return;
                }
                sequence ^= 1;
                said = false;
                if(inFlight is Pdu done)
                {
                    inFlight = null;
                    if(done.Packet)
                    {
                        radio.Event(0x13, 1, (byte)Handle, 0, 1, 0);
                    }
                    if(done.Llid == 3 && done.Data[0] == 0x02)
                    {
                        Close(0x16);
                    }
                }
            }

            private void Take(int llid, byte[] body)
            {
                if(llid != 3)
                {
                    if(body.Length > 0)
                    {
                        radio.toHost.Enqueue(new byte[] { 2, (byte)Handle, (byte)(llid == 2 ? 0x20 : 0x10), (byte)body.Length, 0 }.Concat(body).ToArray());
                    }
                    return;
                }
                if(body.Length == 0)
                {
                    return;
                }
                switch(body[0])
                {
                case 0x00:
                    pending = new[] { body[4] | body[5] << 8, body[6] | body[7] << 8, body[8] | body[9] << 8, body[10] | body[11] << 8 };
                    break;
                case 0x01:
                    newMap = body.Skip(1).Take(5).ToArray();
                    mapInstant = body[6] | body[7] << 8;
                    break;
                case 0x02:
                    if(!Central)
                    {
                        radio.After(150e-6, () => { lock(radio.sync) { Say(true); Close(body[1]); } });
                        break;
                    }
                    Say(true);
                    Close(body[1]);
                    break;
                case 0x08:
                case 0x0E:
                    Control(0x09, 0x2C, 0, 0, 0, 0, 0, 0, 0);
                    break;
                case 0x09:
                    if(asked)
                    {
                        asked = false;
                        radio.Event(0x3E, new byte[] { 4, 0, (byte)Handle, 0 }.Concat(body.Skip(1).Take(8)).ToArray());
                    }
                    break;
                case 0x0C:
                    if(!versionSaid)
                    {
                        versionSaid = true;
                        Control(0x0C, 8, 0x60, 0, 1, 0);
                    }
                    break;
                case 0x0F:                                                               // the peripheral asks: granted
                    if(Central)
                    {
                        Update(body[3] | body[4] << 8, body[5] | body[6] << 8, body[7] | body[8] << 8);
                    }
                    break;
                case 0x12:
                    Control(0x13);
                    break;
                case 0x14:
                    Control(0x15, Lengths());
                    Length(body);
                    break;
                case 0x15:
                    Length(body);
                    break;
                case 0x07:
                case 0x0D:
                case 0x11:
                case 0x13:
                    asked = false;
                    break;
                default:
                    Control(0x07, body[0]);
                    break;
                }
            }

            private void Length(byte[] body)
            {
                var use = Math.Max(27, Math.Min(own, body[1] | body[2] << 8));
                if(use != MaxTx)
                {
                    MaxTx = use;
                    var time = (use + 14) * 8;
                    radio.Event(0x3E, 7, (byte)Handle, 0, (byte)use, 0, (byte)time, (byte)(time >> 8), (byte)use, 0, (byte)time, (byte)(time >> 8));
                }
            }

            private byte[] Lengths()
            {
                var time = (own + 14) * 8;
                return new byte[] { (byte)own, 0, (byte)time, (byte)(time >> 8), (byte)own, 0, (byte)time, (byte)(time >> 8) };
            }

            private void Control(int opcode, params byte[] data) => control.Enqueue(new Pdu { Llid = 3, Data = new[] { (byte)opcode }.Concat(data).ToArray() });

            private void Say(bool empty = false)
            {
                if(closed)
                {
                    return;
                }
                if(!empty && inFlight == null && !said)
                {
                    inFlight = control.Count > 0 ? control.Dequeue() : Out.Count > 0 ? Out.Dequeue() : (Pdu?)null;
                }
                var pdu = !empty && inFlight is Pdu p ? p : new Pdu { Llid = 1, Data = new byte[0] };
                said = true;
                var more = !empty && control.Count + Out.Count > 0;
                radio.Transmit(Address, pdu.Llid | expected << 2 | sequence << 3 | (more ? 0x10 : 0), pdu.Data, Frequency);
            }

            // half a millisecond before every connection event: the next channel; the central speaks at the event itself
            private void Plan()
            {
                radio.After(Math.Max(1e-6, anchor - 0.5e-3 - radio.Now), () =>
                {
                    lock(radio.sync)
                    {
                        if(closed || !radio.links.Contains(this))
                        {
                            return;
                        }
                        counter = (counter + 1) & 0xFFFF;
                        if(newMap != null && counter == mapInstant)
                        {
                            Map = newMap;
                            newMap = null;
                        }
                        unmapped = (unmapped + hop) % 37;
                        Frequency = FrequencyOf(Mapped(unmapped));
                        if(radio.Now - lastHeard > Math.Max(Timeout * 10e-3, 6 * Interval * 1.25e-3))
                        {
                            Close(0x08);
                            return;
                        }
                        if(closing != 0 && ++closingEvents > 20)
                        {
                            Close(0x16);
                            return;
                        }
                        answered = false;
                        if(Central)
                        {
                            radio.After(0.5e-3, () => { lock(radio.sync) { Say(); } });
                        }
                        anchor += Interval * 1.25e-3;
                        if(pending != null && ((counter + 1) & 0xFFFF) == (pending[3] & 0xFFFF))
                        {
                            Interval = pending[0];
                            Latency = pending[1];
                            Timeout = pending[2];
                            anchor += 1.25e-3 * 2;                                         // the window's offset of one, and its fixed 1.25 ms
                            pending = null;
                            radio.Event(0x3E, 3, 0, (byte)Handle, 0, (byte)Interval, (byte)(Interval >> 8), (byte)Latency, (byte)(Latency >> 8),
                                (byte)Timeout, (byte)(Timeout >> 8));
                        }
                        Plan();
                    }
                });
            }

            private int Mapped(int channel)
            {
                bool Used(int c) => (Map[c / 8] & 1 << c % 8) != 0;
                if(Used(channel))
                {
                    return channel;
                }
                var used = Enumerable.Range(0, 37).Where(Used).ToArray();
                return used.Length == 0 ? channel : used[channel % used.Length];
            }

            private static double FrequencyOf(int channel) => channel < 11 ? 2404 + 2 * channel : 2428 + 2 * (channel - 11);

            private void Close(int reason)
            {
                if(closed)
                {
                    return;
                }
                closed = true;
                radio.links.Remove(this);
                radio.Event(0x05, 0, (byte)Handle, 0, (byte)reason);
            }

            private readonly Esp32Bluetooth radio;
            private readonly Queue<Pdu> control = new Queue<Pdu>();
            private Pdu? inFlight;
            private int sequence, expected, counter, unmapped, closing, closingEvents, mapInstant, own = 27;
            private readonly int hop;
            private double anchor, lastHeard;
            private int[] pending;
            private byte[] newMap;
            private bool said, asked, versionSaid, closed, answered;
        }
    }
}
