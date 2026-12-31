// What the emulated chips spend their instructions on: counts every block of code that every core runs, exactly, and
// writes the counts to a file that the Lab's Performance workspace reads (embeddyn/local/codeheat.py). Not hardware.
//
//   include @CodeHeat.cs
//   emulation CodeHeatStart "/tmp/.../heat.json"
//
// The file is written about twice a second while something runs. A file <name>.ask beside it is a request: "flush" writes
// at once, "clear" begins to count anew, "memory" also counts the accesses to memory, "timeline" writes the second file;
// it is deleted when that is done. Cores that Renode does not translate have no blocks to count and are listed under
// "skipped".
//
// The call tree is kept while the code runs: a block at the start of another function is a call, one inside a function
// that is on the stack is the return to it. An interrupt puts the stack aside; its end takes up the one that belongs to the
// address, and the task of the operating system, where the core goes on. The second file, <name>.time, holds when the core
// came to which place of the tree, in the machine's virtual time: the latest moments in full, the changes between tasks,
// interrupts and sleep for much longer.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Threading;

using Antmicro.Renode.Core;
using Antmicro.Renode.Exceptions;
using Antmicro.Renode.Logging;
using Antmicro.Renode.Logging.Profiling;
using Antmicro.Renode.Peripherals.Bus;
using Antmicro.Renode.Peripherals.CPU;

namespace Antmicro.Renode.Embeddyn
{
    public static class CodeHeatExtensions
    {
        public static void CodeHeatStart(this Emulation emulation, string path, string image = "")
        {
            if(meter != null)
            {
                meter.Dispose();
            }
            meter = new CodeHeat(emulation, path, image);
        }

        /// Also counts which function reads and writes which word of memory. Slower.
        public static void CodeHeatMemory(this Emulation emulation, bool on = true)
        {
            if(meter == null)
            {
                throw new RecoverableException("nothing is being measured");
            }
            meter.WatchMemory(on);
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
        public CodeHeat(Emulation emulation, string path, string image)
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
                        cores.Add(new Core(machine, machineName, name, translated, image));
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

        public void WatchMemory(bool on)
        {
            foreach(var core in cores)
            {
                core.WatchMemory(on);
            }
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
                WriteTimes();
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
                if(asked == "memory")
                {
                    WatchMemory(true);
                }
                var total = cores.Aggregate(0UL, (sum, core) => sum + core.Total);
                if(asked != "" || (total != written && ++ticks >= TicksPerWrite) || !File.Exists(path))
                {
                    Write();
                    if(asked != "" || ++writes % WritesPerTimes == 0)
                    {
                        WriteTimes();
                    }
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
            var text = new StringBuilder("{\"version\":2,\"cores\":[");
            for(var i = 0; i < cores.Count; i++)
            {
                text.Append(i > 0 ? "," : "");
                cores[i].Tell(text);
            }
            text.Append("],\"skipped\":[").Append(string.Join(",", skipped.Select(Quoted))).Append("]}");
            Put(path, text);
        }

        private void WriteTimes()
        {
            var text = new StringBuilder("{\"cores\":[");
            for(var i = 0; i < cores.Count; i++)
            {
                text.Append(i > 0 ? "," : "");
                cores[i].TellTimes(text);
            }
            Put(path + ".time", text.Append("]}"));
        }

        private static void Put(string path, StringBuilder text)
        {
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
        private int writes;

        private readonly string path;
        private readonly Timer timer;
        private readonly object writing = new object();
        private readonly List<Core> cores = new List<Core>();
        private readonly List<string> skipped = new List<string>();

        private const int Period = 100;             // ms
        private const int TicksPerWrite = 5;
        private const int WritesPerTimes = 4;

        private sealed class Block
        {
            public ulong Address;
            public uint Size;                       // instructions
            public ulong Count;
            public Block Other;                     // the same address, translated with another length
            public Block Next;                      // the block that followed last, and how often it did
            public Edge ToNext;
            public Dictionary<ulong, Edge> Edges;
            public ulong Function;                  // where its function starts
            public ulong Cycles;                    // when the core counts them
            public bool Returns;                    // from an interrupt, on AVR
        }

        /// A place in the call tree. Under a root (a task, the program without tasks, the interrupts) come functions.
        private sealed class Node
        {
            public int Index;
            public int Kind;                        // 0 function, 1 task or program, 2 interrupts
            public ulong Address;                   // of the function; of the control block of the task, 0 without one
            public Node Parent;
            public Node Root;
            public int Depth;
            public ulong Self;                      // instructions
            public ulong Entered;
            public ulong FirstAt;                   // ns
            public ulong EnteredAt;
            public ulong Longest;                   // ns from the entry to the return, with what came in between
            public ulong LeastApart = ulong.MaxValue; // ns between two entries
            public ulong MostApart;
            public Dictionary<ulong, Loop> Loops;   // of a function that was entered once, such as main
            public Dictionary<ulong, Node> Children = new Dictionary<ulong, Node>();
        }

        /// A loop, by the block that it goes back to.
        private sealed class Loop
        {
            public ulong Count;
            public ulong From;                      // the last block that goes back to it
            public ulong First;                     // ns
            public ulong At;
            public ulong Least = ulong.MaxValue;    // ns for one time round
            public ulong Most;
        }

        private sealed class Aside                  // code that an interrupt put aside
        {
            public ulong Address;
            public Block Last;
            public Node Node;
            public ulong Task;
        }

        /// The latest events: a time in ns and the node that the core came to, -1 for sleep.
        private sealed class Ring
        {
            public Ring(int most)
            {
                times = new ulong[most];
                nodes = new int[most];
            }

            public void Add(ulong time, int node)
            {
                times[next] = time;
                nodes[next] = node;
                next = (next + 1) % times.Length;
                Lost = Lost || count == times.Length;
                count = Math.Min(count + 1, times.Length);
            }

            public void Clear()
            {
                next = count = 0;
                Lost = false;
            }

            /// The events, then one more unless it is empty. A core that never ran has none of its own.
            public void Tell(StringBuilder text, string last)
            {
                for(var i = 0; i < count; i++)
                {
                    var at = (next - count + i + times.Length) % times.Length;
                    text.Append(i > 0 ? ",[" : "[").Append(times[at]).Append(',').Append(nodes[at]).Append(']');
                }
                text.Append(count > 0 && last != "" ? "," : "").Append(last);
            }

            public bool Lost { get; private set; }

            private int next;
            private int count;
            private readonly ulong[] times;
            private readonly int[] nodes;
        }

        private sealed class Cell
        {
            public ulong Reads;
            public ulong Writes;
        }

        private sealed class Edge
        {
            public ulong Count;
        }

        private sealed class Core
        {
            public Core(IMachine machine, string machineName, string name, TranslationCPU cpu, string image)
            {
                this.image = image;
                this.machine = machine;
                this.machineName = machineName;
                this.name = name;
                this.cpu = cpu;
                avr = cpu.Architecture == "avr";
            }

            public ulong Total => total;

            /// What the machine loaded, and an image that went into a flash without its bus.
            private IEnumerable<string> Files => Bus.GetLoadedFingerprints().Select(f => f.FileName).Concat(image == "" ? new string[0] : new[] { image }).Distinct();

            public void Attach()
            {
                startedAt = Now;
                baseTime = NowInNs;
                attached = true;
                // a HEX or BIN file has no names: the ELF file beside it has
                foreach(var file in Files.ToArray())
                {
                    var kind = Path.GetExtension(file).ToLowerInvariant();
                    var elf = Path.ChangeExtension(file, ".elf");
                    if((kind == ".hex" || kind == ".ihex" || kind == ".bin") && File.Exists(elf))
                    {
                        try
                        {
                            machine.SystemBus.LoadSymbolsFrom(new Antmicro.Renode.Utilities.ReadFilePath(elf));
                        }
                        catch(RecoverableException e)
                        {
                            cpu.Log(LogLevel.Warning, "CodeHeat: no names from {0}: {1}", elf, e.Message);
                        }
                    }
                }
                foreach(var variable in TaskVariables)
                {
                    if(Bus.GetLookup(cpu).TryGetSymbolsByName(variable.Item1, out var symbols) && symbols.Count > 0)
                    {
                        taskAt = symbols.First().Start.RawValue + variable.Item2;
                        taskVariable = variable.Item1;
                        break;
                    }
                }
                node = Root(0);
                cpu.AddHookAtInterruptBegin(OnInterrupt);
                // Renode's AVR core has an event of its own for interrupts
                var entered = cpu.GetType().GetEvent("InterruptEntered");
                if(entered != null && entered.EventHandlerType == typeof(Action<int>))
                {
                    entered.AddEventHandler(cpu, (Action<int>)(vector => OnInterrupt((ulong)vector)));
                }
                try
                {
                    cpu.AddHookAtInterruptEnd(OnInterruptEnd);
                    knowsEnds = true;
                }
                catch(RecoverableException)
                {
                    // this architecture does not tell: the address tells where the code goes on
                }
                if(avr)
                {
                    cpu.SetHookAtBlockEnd((_, ran) => finished = ran);
                }
                cpu.SetHookAtBlockBegin(OnBlock);
            }

            public void Detach()
            {
                cpu.SetHookAtBlockBegin((Action<ulong, uint>)null);
                if(avr)
                {
                    cpu.SetHookAtBlockEnd(null);
                }
                attached = false;               // Renode has no way to take the interrupt hooks away
                var state = memoryState;
                WatchMemory(false);
                memoryState = state;
            }

            /// Renode has one place for a hook at memory accesses, and some models of flash memories use it: theirs stays.
            public void WatchMemory(bool on)
            {
                var held = MemoryHook?.GetValue(cpu) as Delegate;
                var ours = held != null && held.Target == this;
                if(on && !ours)
                {
                    if(held != null)
                    {
                        memoryState = "taken";
                        return;
                    }
                    cpu.SetHookAtMemoryAccess(OnMemory);
                    memoryState = "on";
                }
                else if(!on && ours)
                {
                    cpu.SetHookAtMemoryAccess(null);
                    memoryState = memoryState == "on" ? "off" : memoryState;
                }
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
                    nodes.Clear();
                    roots.Clear();
                    waiting.Clear();
                    cells.Clear();
                    moments.Clear();
                    changes.Clear();
                    changedTo = int.MinValue;
                    interruptRoot = null;
                    inInterrupt = 0;
                    ended = false;
                    task = 0;
                    node = Root(0);
                    baseTime = NowInNs;
                    baseTotal = spent = 0;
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
                    history.Add(Tuple.Create(now, Spent));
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
                    var files = Files.Select(Quoted);
                    text.Append($"{{\"machine\":{Quoted(machineName)},\"name\":{Quoted(name)},\"model\":{Quoted(cpu.Model)},\"architecture\":{Quoted(cpu.Architecture)}");
                    text.Append($",\"mips\":{cpu.PerformanceInMips},\"start_us\":{startedAt},\"now_us\":{Now},\"instructions\":{total},\"cycles\":{(avr ? spent : 0)}");
                    text.Append(",\"files\":[").Append(string.Join(",", files)).Append("],\"blocks\":[");
                    var first = true;
                    foreach(var head in counts.Values)
                    {
                        for(var block = head; block != null; block = block.Other)
                        {
                            text.Append(first ? "[" : ",[").Append(block.Address).Append(',').Append(block.Size).Append(',').Append(block.Count);
                            text.Append(avr ? $",{block.Cycles}]" : "]");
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
                    text.Append(string.Join(",", history.Select(h => $"[{h.Item1},{h.Item2}]"))).Append("],\"nodes\":[");
                    text.Append(string.Join(",", nodes.Select(n => $"[{(n.Parent == null ? -1 : n.Parent.Index)},{n.Kind},{n.Address},{n.Self},{n.Entered},{n.Longest},{(n.LeastApart == ulong.MaxValue ? 0 : n.LeastApart)},{n.MostApart},{n.FirstAt},{n.EnteredAt}]")));
                    text.Append("],\"loops\":[");
                    text.Append(string.Join(",", nodes.Where(n => n.Loops != null).SelectMany(n => n.Loops.Select(l => $"[{n.Index},{l.Key},{l.Value.From},{l.Value.Count},{(l.Value.Count < 2 ? 0 : l.Value.Least)},{l.Value.Most},{l.Value.First},{l.Value.At}]"))));
                    text.Append($"],\"task_variable\":{Quoted(taskVariable)},\"tasks\":[");
                    text.Append(string.Join(",", tasks.Select(t => $"[{t.Key},\"{t.Value}\"]")));
                    var held = MemoryHook?.GetValue(cpu) as Delegate;
                    if(attached && memoryState == "on" && (held == null || held.Target != this))
                    {
                        memoryState = "lost";
                    }
                    text.Append($"],\"memory_state\":\"{memoryState}\",\"memory\":[");
                    text.Append(string.Join(",", cells.Select(c => $"[{c.Key.Item1},{c.Key.Item2},{c.Value.Reads},{c.Value.Writes}]")));
                    text.Append("],\"devices\":[").Append(string.Join(",", devices.Select(d => $"[{d.Key},{Quoted(d.Value)}]"))).Append("]}");
                }
            }

            public void TellTimes(StringBuilder text)
            {
                lock(counts)
                {
                    text.Append($"{{\"now_ns\":{Math.Max(NowInNs, latest)},\"moments_lost\":{(moments.Lost ? "true" : "false")},\"changes_lost\":{(changes.Lost ? "true" : "false")},\"moments\":[");
                    // asleep at this moment: Time() notes it only when the core wakes
                    var awake = Math.Max(latest, baseTime + (Spent - baseTotal) * 1000 / cpu.PerformanceInMips);
                    var end = node != null && NowInNs > awake + LeastSleep ? $"[{awake},{Asleep}]" : "";
                    moments.Tell(text, end);
                    text.Append("],\"changes\":[");
                    changes.Tell(text, end);
                    text.Append("]}");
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
                    if(!avr)
                    {
                        Correct();
                    }
                    cpu.SyncTime();
                    var time = Time();
                    if(!ended && !interrupted)      // else no code ran since the last one: what it put aside is still there
                    {
                        // the code goes on at this address later: what ran before the interrupt leads there, not the handler
                        if(left.Count == MostLeft)
                        {
                            left.RemoveAt(0);
                        }
                        left.Add(new Aside { Address = cpu.PC.RawValue & ~1UL, Last = last, Node = node, Task = task });
                        inInterrupt++;
                    }
                    else if(ended)
                    {
                        inInterrupt++;
                    }
                    interrupted = true;
                    ended = false;
                    interruptedAt = time;
                }
            }

            private void OnInterruptEnd(ulong number)
            {
                if(!attached)
                {
                    return;
                }
                lock(counts)
                {
                    if(inInterrupt == 0)
                    {
                        return;                     // it began before the counting did
                    }
                    cpu.SyncTime();
                    Leave(null, Time());
                    inInterrupt--;
                    ended = true;
                    interrupted = false;
                }
            }

            private void OnBlock(ulong address, uint size)
            {
                lock(counts)
                {
                    if(last == null)
                    {
                        ahead = cpu.ExecutedInstructions - total;
                        spent = 0;
                    }
                    else if(avr)
                    {
                        Correct();
                        var now = cpu.ExecutedInstructions - ahead;
                        last.Cycles += now - spent;
                        spent = now;
                        if(last.Returns && inInterrupt > 0 && !interrupted)
                        {
                            Leave(null, Time());
                            inInterrupt--;
                            ended = true;
                        }
                    }
                    else if(address > last.Address && address < last.Address + 4 * last.Size)
                    {
                        Correct();                  // it may have left the block in the middle
                    }
                    var before = last;
                    Aside resumed = null;
                    var goesOn = ended;
                    if(!interrupted && (ended || (!knowsEnds && !avr && left.Count > 0)))
                    {
                        resumed = TakeAside(address);
                        goesOn = ended || resumed != null;
                        if(goesOn)
                        {
                            before = resumed?.Last;
                            if(!knowsEnds && !avr)
                            {
                                Leave(null, Time());
                                inInterrupt = Math.Max(0, inInterrupt - 1);
                            }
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
                    Place(block, resumed, goesOn);
                    if(before != null && address <= before.Address && !goesOn && node.Entered == 1 && !interrupted && before.Function == block.Function)
                    {
                        Round(address, before.Address);
                    }
                    block.Count++;
                    node.Self += size;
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
                    ended = false;
                    last = block;
                }
            }

            /// Where in the call tree this block runs.
            private void Place(Block block, Aside resumed, bool goesOn)
            {
                if(!interrupted && !goesOn && node.Kind == 0 && node.Address == block.Function)
                {
                    return;                         // most blocks
                }
                var time = interrupted ? interruptedAt : Time();
                if(interrupted)
                {
                    interruptRoot = interruptRoot ?? Add(null, 2, 0);
                    node = Enter(interruptRoot, block.Function, time);
                }
                else if(goesOn)
                {
                    if(inInterrupt == 0)
                    {
                        SwitchTask(ReadTask());
                    }
                    if(resumed != null)
                    {
                        node = resumed.Node;
                    }
                    else if(waiting.TryGetValue(task, out var parked))
                    {
                        node = parked;
                        waiting.Remove(task);
                    }
                    else
                    {
                        node = Root(task);
                    }
                    if(node.Kind != 0 || node.Address != block.Function)
                    {
                        Walk(block, time);
                    }
                }
                else
                {
                    Walk(block, time);
                }
                moments.Add(time, node.Index);
                Change(time, node.Root.Kind == 2 ? InterruptOf(node).Index : node.Root.Index);
            }

            /// The loops of a function that is entered once are what a program without an operating system lives in.
            private void Round(ulong head, ulong from)
            {
                node.Loops = node.Loops ?? new Dictionary<ulong, Loop>();
                if(!node.Loops.TryGetValue(head, out var loop))
                {
                    if(node.Loops.Count >= MostLoops)
                    {
                        return;
                    }
                    node.Loops[head] = loop = new Loop();
                }
                var time = Time();
                if(loop.Count > 0)
                {
                    loop.Least = Math.Min(loop.Least, time - loop.At);
                    loop.Most = Math.Max(loop.Most, time - loop.At);
                }
                else
                {
                    loop.First = time;
                }
                loop.Count++;
                loop.From = Math.Max(loop.From, from);
                loop.At = time;
            }

            private void Walk(Block block, ulong time)
            {
                var starts = block.Address == block.Function;
                if(starts && node.Depth < Deepest)
                {
                    node = Enter(node, block.Function, time);
                    return;
                }
                for(var up = node; up != null; up = up.Parent)
                {
                    if(up.Kind == 0 && up.Address == block.Function)
                    {
                        Leave(up, time);
                        node = up;
                        return;
                    }
                }
                if(inInterrupt == 0 && taskAt != 0)
                {
                    var now = ReadTask();
                    if(now != task)                 // some systems change the task without an interrupt
                    {
                        waiting[task] = node;
                        SwitchTask(now);
                        waiting.TryGetValue(now, out var parked);
                        waiting.Remove(now);
                        node = parked ?? Root(now);
                        if(parked == null || parked.Address != block.Function)
                        {
                            Walk(block, time);
                        }
                        return;
                    }
                }
                if(node.Kind == 0 && node.Parent.Kind != 0 && !starts)
                {
                    // it returns to a function that was called before the counting began
                    var root = node.Parent;
                    Leave(root, time);
                    node = Enter(root, block.Function, time);
                    return;
                }
                node = Enter(node.Depth < Deepest ? node : node.Parent, block.Function, time);
            }

            private Node Enter(Node parent, ulong function, ulong time)
            {
                if(!parent.Children.TryGetValue(function, out var child))
                {
                    child = Add(parent, 0, function);
                }
                if(child.Entered > 0)
                {
                    var apart = time - Math.Min(time, child.EnteredAt);
                    child.LeastApart = Math.Min(child.LeastApart, apart);
                    child.MostApart = Math.Max(child.MostApart, apart);
                }
                else
                {
                    child.FirstAt = time;
                }
                child.Entered++;
                child.EnteredAt = time;
                return child;
            }

            /// The calls below this one have returned.
            private void Leave(Node until, ulong time)
            {
                for(var n = node; n != null && n != until && n.Kind == 0; n = n.Parent)
                {
                    n.Longest = Math.Max(n.Longest, time - Math.Min(time, n.EnteredAt));
                }
            }

            private Node Add(Node parent, int kind, ulong address)
            {
                var made = new Node { Index = nodes.Count, Kind = kind, Address = address, Parent = parent, Depth = parent == null ? 0 : parent.Depth + 1 };
                made.Root = parent == null ? made : parent.Root;
                nodes.Add(made);
                if(parent != null)
                {
                    parent.Children[address] = made;
                }
                return made;
            }

            private Node Root(ulong which)
            {
                if(!roots.TryGetValue(which, out var root))
                {
                    roots[which] = root = Add(null, 1, which);
                }
                return root;
            }

            private static Node InterruptOf(Node inside)
            {
                while(inside.Depth > 1)
                {
                    inside = inside.Parent;
                }
                return inside;
            }

            private void Change(ulong time, int to)
            {
                if(changedTo != to)
                {
                    changes.Add(time, to);
                    changedTo = to;
                }
            }

            private Aside TakeAside(ulong address)
            {
                var now = inInterrupt == 0 ? ReadTask() : task;
                if(avr)
                {
                    address = left.Count == 0 ? 0 : left[left.Count - 1].Address;       // it tells only where the handler is
                }
                var at = taskAt == 0 ? -1 : left.FindLastIndex(l => l.Address == address && l.Task == now);
                if(at < 0)
                {
                    at = left.FindLastIndex(l => l.Address == address && (taskAt == 0 || l.Node.Root.Kind == 2));
                }
                if(at < 0)
                {
                    return null;
                }
                var found = left[at];
                left.RemoveAt(at);
                return found;
            }

            private ulong ReadTask()
            {
                return taskAt == 0 ? 0 : machine.SystemBus.ReadDoubleWord(taskAt, cpu);
            }

            private void SwitchTask(ulong now)
            {
                if(now != 0 && !tasks.ContainsKey(now))
                {
                    try
                    {
                        // its name is in there; the debug information of the firmware tells where
                        tasks[now] = string.Concat(machine.SystemBus.ReadBytes(now, TaskBytes, context: cpu).Select(b => b.ToString("x2")));
                    }
                    catch(Exception e) when (e is RecoverableException || e is ArgumentException)
                    {
                        tasks[now] = "";
                    }
                }
                task = now;
            }

            /// The virtual time in ns. Renode notes it at the end of a quantum: since then every instruction has taken its
            /// time. When Renode's clock is ahead of that, the core has slept.
            private ulong Time()
            {
                var awake = baseTime + (Spent - baseTotal) * 1000 / cpu.PerformanceInMips;
                var known = NowInNs;
                if(known > awake + LeastSleep)
                {
                    if(node != null)
                    {
                        moments.Add(Math.Max(latest, awake), Asleep);
                        Change(Math.Max(latest, awake), Asleep);
                    }
                    baseTime = awake = known;
                    baseTotal = Spent;
                }
                return latest = Math.Max(latest, awake);
            }

            private void OnMemory(ulong pc, MemoryOperation operation, ulong virtualAddress, ulong address, uint width, ulong value)
            {
                var writes = operation == MemoryOperation.MemoryWrite || operation == MemoryOperation.MemoryIOWrite;
                if(!writes && operation != MemoryOperation.MemoryRead && operation != MemoryOperation.MemoryIORead)
                {
                    return;
                }
                lock(counts)
                {
                    var word = address & ~3UL;
                    var by = Tuple.Create(word, last == null ? 0 : last.Function);
                    if(!cells.TryGetValue(by, out var cell))
                    {
                        if(cells.Count >= MostCells)
                        {
                            return;
                        }
                        cells[by] = cell = new Cell();
                        if(operation == MemoryOperation.MemoryIOWrite || operation == MemoryOperation.MemoryIORead)
                        {
                            if(!devices.ContainsKey(word))
                            {
                                var device = machine.SystemBus.WhatPeripheralIsAt(word, cpu);
                                devices[word] = device != null && machine.TryGetAnyName(device, out var its) ? its : "";
                            }
                        }
                    }
                    if(writes)
                    {
                        cell.Writes++;
                    }
                    else
                    {
                        cell.Reads++;
                    }
                }
            }

            /// A block can be left before its end: by an interrupt, or on AVR where an instruction is skipped. Renode's own
            /// count tells how much of it ran.
            private void Correct()
            {
                if(last == null || interrupted)
                {
                    return;
                }
                // the AVR core counts clock cycles there, but says at the end of a block how many instructions ran
                var missing = avr ? last.Size - finished : total + ahead - cpu.ExecutedInstructions;
                if(missing == 0 || missing >= last.Size)
                {
                    return;
                }
                last.Count--;
                node.Self -= Math.Min(node.Self, missing);
                total -= missing;
                last = Find(last.Address, last.Size - (uint)missing);
                last.Count++;
            }

            private Block Find(ulong address, uint size)
            {
                if(!counts.TryGetValue(address, out var head))
                {
                    return counts[address] = new Block { Address = address, Size = size, Edges = new Dictionary<ulong, Edge>(), Function = FunctionOf(address), Returns = avr && EndsWithReti(address, size) };
                }
                var block = head;
                while(block.Size != size)
                {
                    if(block.Other == null)
                    {
                        block.Other = new Block { Address = address, Size = size, Edges = new Dictionary<ulong, Edge>(), Function = FunctionOf(address), Returns = avr && EndsWithReti(address, size) };
                    }
                    block = block.Other;
                }
                return block;
            }

            private ulong FunctionOf(ulong address)
            {
                if(machine.SystemBus.TryFindSymbolAt(address, out var _, out var symbol, cpu, true) && symbol.Start.RawValue <= address)
                {
                    return symbol.Start.RawValue;
                }
                // no symbol with a size: what lies close together is taken for one, named by its first block
                var page = address / 256;
                if(!unnamed.TryGetValue(page, out var first))
                {
                    unnamed[page] = first = address;
                }
                return first;
            }

            private bool EndsWithReti(ulong address, uint size)
            {
                ulong code = 0;
                for(var i = 0; i < size; i++)
                {
                    code = machine.SystemBus.ReadWord(address, cpu);
                    address += (code & 0xFE0C) == 0x940C || (code & 0xFC0F) == 0x9000 ? 4UL : 2UL;
                }
                return code == 0x9518;
            }

            /// What the time goes by: instructions, on AVR clock cycles.
            private ulong Spent => avr ? spent : total;

            private SystemBus Bus => (SystemBus)machine.SystemBus;

            private ulong NowInNs => machine.ElapsedVirtualTime.TimeElapsed.TotalNanoseconds;

            private ulong Now => (ulong)machine.ElapsedVirtualTime.TimeElapsed.TotalMicroseconds;

            private Block last;
            private ulong total;
            private ulong spent;
            private uint finished;
            private readonly bool avr;
            private ulong ahead;                    // what the core had executed when the counting began
            private ulong startedAt;
            private ulong every = 1;
            private bool interrupted;
            private bool attached;

            private readonly IMachine machine;
            private readonly string machineName;
            private readonly string name;
            private readonly TranslationCPU cpu;
            private readonly string image;
            private readonly Dictionary<ulong, Block> counts = new Dictionary<ulong, Block>();
            private readonly Dictionary<ulong, ulong> interrupts = new Dictionary<ulong, ulong>();
            private readonly List<Aside> left = new List<Aside>();
            private readonly List<Tuple<ulong, ulong>> history = new List<Tuple<ulong, ulong>>();

            private readonly List<Node> nodes = new List<Node>();
            private readonly Dictionary<ulong, Node> roots = new Dictionary<ulong, Node>();
            private readonly Dictionary<ulong, Node> waiting = new Dictionary<ulong, Node>();
            private readonly Dictionary<ulong, string> tasks = new Dictionary<ulong, string>();
            private readonly Dictionary<ulong, ulong> unnamed = new Dictionary<ulong, ulong>();
            private readonly Dictionary<Tuple<ulong, ulong>, Cell> cells = new Dictionary<Tuple<ulong, ulong>, Cell>();
            private readonly Dictionary<ulong, string> devices = new Dictionary<ulong, string>();
            private readonly Ring moments = new Ring(60000);
            private readonly Ring changes = new Ring(30000);

            private Node node;
            private Node interruptRoot;
            private int inInterrupt;
            private bool ended;
            private bool knowsEnds;
            private ulong interruptedAt;
            private ulong task;
            private ulong taskAt;
            private string taskVariable = "";
            private string memoryState = "off";
            private ulong baseTime;
            private ulong baseTotal;
            private ulong latest;
            private int changedTo = int.MinValue;

            private const int Asleep = -1;
            private const int Deepest = 64;
            private const int TaskBytes = 256;
            private const int MostLoops = 32;
            private const int MostCells = 100000;
            private const ulong LeastSleep = 1000;      // ns
            private const int MostSamples = 600;
            private const int MostLeft = 64;

            private static readonly FieldInfo MemoryHook = typeof(TranslationCPU).GetField("memoryAccessHook", BindingFlags.Instance | BindingFlags.NonPublic);

            // the variable that points at the control block of the running task: FreeRTOS, ThreadX, Zephyr, uC/OS-III, uC/OS-II
            private static readonly Tuple<string, ulong>[] TaskVariables =
            {
                Tuple.Create("pxCurrentTCB", 0UL), Tuple.Create("pxCurrentTCBs", 0UL), Tuple.Create("_tx_thread_current_ptr", 0UL),
                Tuple.Create("_kernel", 8UL), Tuple.Create("OSTCBCurPtr", 0UL), Tuple.Create("OSTCBCur", 0UL),
            };
        }
    }
}
