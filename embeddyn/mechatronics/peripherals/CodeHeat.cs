// What the emulated chips spend their instructions on: counts every block of code that every core runs, exactly, and
// writes the counts to a file that the Lab's Performance workspace reads (embeddyn/local/codeheat.py). Not hardware.
//
//   include @CodeHeat.cs
//   emulation CodeHeatStart "/tmp/.../heat.json"
//
// The file is written about twice a second while something runs. A file <name>.ask beside it is a request: "flush" writes
// at once, "clear" begins to count anew; it is deleted when that is done. Cores that Renode does not translate have no
// blocks to count and are listed under "skipped".
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;

using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.CPU;

namespace Antmicro.Renode.Embeddyn
{
    public static class CodeHeatExtensions
    {
        public static void CodeHeatStart(this Emulation emulation, string path)
        {
            if(meter != null)
            {
                meter.Dispose();
            }
            meter = new CodeHeat(emulation, path);
        }

        public static void CodeHeatStop(this Emulation emulation)
        {
            if(meter == null)
            {
                throw new RecoverableException("nothing is being measured");
            }
            meter.Dispose();
            meter = null;
        }

        private static CodeHeat meter;
    }

    public sealed class CodeHeat : IDisposable
    {
        public CodeHeat(Emulation emulation, string path)
        {
            this.path = path;
            foreach(var machine in emulation.Machines)
            {
                emulation.TryGetMachineName(machine, out var machineName);
                foreach(var cpu in machine.SystemBus.GetCPUs())
                {
                    if(!machine.TryGetAnyName(cpu, out var name))
                    {
                        name = "cpu";
                    }
                    if(cpu is TranslationCPU translated)
                    {
                        cores.Add(new Core(machine, machineName, name, translated));
                    }
                    else
                    {
                        skipped.Add($"{machineName}: {name}");
                    }
                }
            }
            foreach(var core in cores)
            {
                core.Attach();
            }
            timer = new Timer(_ => Tick(), null, Period, Period);
        }

        public void Dispose()
        {
            timer.Dispose();
            foreach(var core in cores)
            {
                core.Detach();
            }
            lock(writing)
            {
                Write();
            }
        }

        private void Tick()
        {
            if(!Monitor.TryEnter(writing))
            {
                return;
            }
            try
            {
                foreach(var core in cores)
                {
                    core.Sample();
                }
                var ask = path + ".ask";
                var asked = File.Exists(ask) ? File.ReadAllText(ask).Trim() : "";
                if(asked == "clear")
                {
                    foreach(var core in cores)
                    {
                        core.Clear();
                    }
                }
                var total = cores.Aggregate(0UL, (sum, core) => sum + core.Total);
                if(asked != "" || (total != written && ++ticks >= TicksPerWrite) || !File.Exists(path))
                {
                    Write();
                    written = total;
                    ticks = 0;
                }
                if(asked != "")
                {
                    File.Delete(ask);
                }
            }
            catch(Exception e) when (e is IOException || e is UnauthorizedAccessException)
            {
                // the reader has the file open, or the folder is gone: the next tick tries again
            }
            finally
            {
                Monitor.Exit(writing);
            }
        }

        private void Write()
        {
            var text = new StringBuilder("{\"version\":1,\"cores\":[");
            for(var i = 0; i < cores.Count; i++)
            {
                text.Append(i > 0 ? "," : "");
                cores[i].Tell(text);
            }
            text.Append("],\"skipped\":[").Append(string.Join(",", skipped.Select(Quoted))).Append("]}");
            var made = path + ".new";
            File.WriteAllText(made, text.ToString());
            File.Move(made, path, true);
        }

        private static string Quoted(string text)
        {
            var quoted = new StringBuilder("\"");
            foreach(var c in text ?? "")
            {
                quoted.Append(c == '"' || c == '\\' ? "\\" + c : c < ' ' ? " " : c.ToString());
            }
            return quoted.Append('"').ToString();
        }

        private ulong written = ulong.MaxValue;
        private int ticks;

        private readonly string path;
        private readonly Timer timer;
        private readonly object writing = new object();
        private readonly List<Core> cores = new List<Core>();
        private readonly List<string> skipped = new List<string>();

        private const int Period = 100;             // ms
        private const int TicksPerWrite = 5;

        private sealed class Block
        {
            public ulong Address;
            public uint Size;                       // instructions
            public ulong Count;
            public Block Other;                     // the same address, translated with another length
            public Block Next;                      // the block that followed last, and how often it did
            public Edge ToNext;
            public Dictionary<ulong, Edge> Edges;
        }

        private sealed class Edge
        {
            public ulong Count;
        }

        private sealed class Core
        {
            public Core(IMachine machine, string machineName, string name, TranslationCPU cpu)
            {
                this.machine = machine;
                this.machineName = machineName;
                this.name = name;
                this.cpu = cpu;
            }

            public ulong Total => total;

            public void Attach()
            {
                startedAt = Now;
                attached = true;
                cpu.AddHookAtInterruptBegin(OnInterrupt);
                cpu.SetHookAtBlockBegin(OnBlock);
            }

            public void Detach()
            {
                cpu.SetHookAtBlockBegin((Action<ulong, uint>)null);
                attached = false;               // Renode has no way to take the interrupt hook away
            }

            public void Clear()
            {
                lock(counts)
                {
                    counts.Clear();
                    interrupts.Clear();
                    history.Clear();
                    left.Clear();
                    last = null;
                    total = 0;
                    startedAt = Now;
                }
            }

            /// The load over time: instructions so far at a moment. Thinned out when there are many.
            public void Sample()
            {
                lock(counts)
                {
                    var now = Now;
                    if(history.Count > 0 && now < history[history.Count - 1].Item1 + every)
                    {
                        return;
                    }
                    history.Add(Tuple.Create(now, total));
                    if(history.Count > MostSamples)
                    {
                        for(var i = history.Count - 2; i > 0; i -= 2)
                        {
                            history.RemoveAt(i);
                        }
                        every = Math.Max(1, (now - startedAt) / (MostSamples / 2));
                    }
                }
            }

            public void Tell(StringBuilder text)
            {
                lock(counts)
                {
                    var files = ((SystemBus)machine.SystemBus).GetLoadedFingerprints().Select(f => Quoted(f.FileName)).Distinct();
                    text.Append($"{{\"machine\":{Quoted(machineName)},\"name\":{Quoted(name)},\"model\":{Quoted(cpu.Model)},\"architecture\":{Quoted(cpu.Architecture)}");
                    text.Append($",\"mips\":{cpu.PerformanceInMips},\"start_us\":{startedAt},\"now_us\":{Now},\"instructions\":{total}");
                    text.Append(",\"files\":[").Append(string.Join(",", files)).Append("],\"blocks\":[");
                    var first = true;
                    foreach(var head in counts.Values)
                    {
                        for(var block = head; block != null; block = block.Other)
                        {
                            text.Append(first ? "[" : ",[").Append(block.Address).Append(',').Append(block.Size).Append(',').Append(block.Count).Append(']');
                            first = false;
                        }
                    }
                    text.Append("],\"edges\":[");
                    first = true;
                    foreach(var head in counts.Values)
                    {
                        for(var block = head; block != null; block = block.Other)
                        {
                            foreach(var edge in block.Edges)
                            {
                                text.Append(first ? "[" : ",[").Append(block.Address).Append(',').Append(edge.Key).Append(',').Append(edge.Value.Count).Append(']');
                                first = false;
                            }
                        }
                    }
                    text.Append("],\"interrupts\":[");
                    text.Append(string.Join(",", interrupts.Select(i => $"[{i.Key},{i.Value}]")));
                    text.Append("],\"history\":[");
                    text.Append(string.Join(",", history.Select(h => $"[{h.Item1},{h.Item2}]"))).Append("]}");
                }
            }

            private void OnInterrupt(ulong number)
            {
                if(!attached)
                {
                    return;
                }
                lock(counts)
                {
                    interrupted = true;
                    // the code goes on at this address later: what ran before the interrupt leads there, not the handler
                    if(left.Count == MostLeft)
                    {
                        left.RemoveAt(0);
                    }
                    left.Add(Tuple.Create(cpu.PC.RawValue & ~1UL, last));
                }
            }

            private void OnBlock(ulong address, uint size)
            {
                lock(counts)
                {
                    var before = last;
                    if(!interrupted && left.Count > 0)
                    {
                        var at = left.FindLastIndex(l => l.Item1 == address);
                        if(at >= 0)
                        {
                            before = left[at].Item2;
                            left.RemoveAt(at);
                        }
                    }
                    Block block;
                    if(before != null && before.Next != null && before.Next.Address == address && before.Next.Size == size)
                    {
                        block = before.Next;
                    }
                    else
                    {
                        block = Find(address, size);
                    }
                    block.Count++;
                    total += size;
                    if(interrupted)
                    {
                        // not a call by the code that it interrupted
                        interrupts.TryGetValue(address, out var seen);
                        interrupts[address] = seen + 1;
                        interrupted = false;
                    }
                    else if(before != null)
                    {
                        if(before.Next != block)
                        {
                            if(!before.Edges.TryGetValue(address, out var edge))
                            {
                                before.Edges[address] = edge = new Edge();
                            }
                            before.Next = block;
                            before.ToNext = edge;
                        }
                        before.ToNext.Count++;
                    }
                    last = block;
                }
            }

            private Block Find(ulong address, uint size)
            {
                if(!counts.TryGetValue(address, out var head))
                {
                    return counts[address] = new Block { Address = address, Size = size, Edges = new Dictionary<ulong, Edge>() };
                }
                var block = head;
                while(block.Size != size)
                {
                    if(block.Other == null)
                    {
                        block.Other = new Block { Address = address, Size = size, Edges = new Dictionary<ulong, Edge>() };
                    }
                    block = block.Other;
                }
                return block;
            }

            private ulong Now => (ulong)machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds;

            private Block last;
            private ulong total;
            private ulong startedAt;
            private ulong every = 1;
            private bool interrupted;
            private bool attached;

            private readonly IMachine machine;
            private readonly string machineName;
            private readonly string name;
            private readonly TranslationCPU cpu;
            private readonly Dictionary<ulong, Block> counts = new Dictionary<ulong, Block>();
            private readonly Dictionary<ulong, ulong> interrupts = new Dictionary<ulong, ulong>();
            private readonly List<Tuple<ulong, Block>> left = new List<Tuple<ulong, Block>>();
            private readonly List<Tuple<ulong, ulong>> history = new List<Tuple<ulong, ulong>>();

            private const int MostSamples = 600;
            private const int MostLeft = 16;
        }
    }
}
