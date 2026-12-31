// The debugger inside a compiled FPGA design: it reads and writes every signal by its name, and stops the design at an exact
// clock edge. One text line asks, one JSON line answers; debug.py is the other side.
//
//   signals                          [[name, bits, first, count, constant], ...]; count 0: not an array
//   read NAME ...                    values in hexadecimal; NAME[3] is one word of an array
//   words NAME FIRST COUNT           a piece of an array
//   write NAME HEX ...               one value, or the words of an array from NAME[n] on
//   break ID NAME OP HEX [NAME OP HEX ...]     stop when all of it becomes true (OP: == != < <= > >= changes)
//   unbreak ID
//   core next|now SHIFT LAUNCH PC TRAP [VALID READY INSTRUCTION ADDRESS STROBES READS]     the processor's signals, "-" for one that it
//                                    has not; PC is shifted left by SHIFT. next: LAUNCH is high before the clock edge after which PC is
//                                    the address of the next instruction; now: LAUNCH and that PC are there together after the edge
//   pcs HEX ...                      stop before the instructions at these addresses (the whole list)
//   guards KIND LOW HIGH ...         stop after a memory access (the whole list; KIND r, w or a)
//   capture DEPTH NAME ...           keep these signals of the last DEPTH clocks; wave gives them
//   run | run clocks N | run step [LOW HIGH] | run to HEX | pause | halt | detach
//   reset [NAME ...]                 the design as after loading, with these arrays kept
//   gather FILE                      signals put together from pieces of others (netlist.py), such as a memory from its RAM cells
//   clock N                          look at the edges of this clock (a design with several, pins.cpp)
//   status
//
// A step of the processor ends at the clock edge that begins the next instruction: the one before has written its result.
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#include "verilated_syms.h"

namespace fpga {
struct Signal {
    std::string name;
    uint8_t* data;
    int bits, first, count;
    size_t size;
    bool constant;
    int gathered = -1;                  // which of the gathered ones, whose bits are elsewhere
    bool piece = false;                 // only a part of a gathered one: not in the list
};

// `bits` bits of a word from its bit `to` on are those of another signal from bit `from` on.
struct Piece { int to, bits, signal, element, from; };
using Pieces = std::vector<std::vector<Piece>>;     // of each word; a bit that is there twice (a copy for a second reader) too

struct Place { int signal = -1, element = 0; const uint8_t* at = nullptr; size_t size = 0; };
enum class Is { equal, unequal, less, notMore, more, notLess, changing };
struct Term { Place at; Is op; uint64_t value, last; };
struct Break { std::vector<Term> terms; bool was; };
struct Guard { char kind; uint32_t low, high; };

class Debugger {
public:
    bool stopped = false;
    bool active = false;                // something to look at after every clock
    uint64_t clock = 0;
    int domain = 0, domains = 1;        // which clock is looked at, where there are several

    // Again after a reset: the same signals at other addresses.
    void attach(VerilatedContext& context, const std::string& top)
    {
        const std::string TOP = "TOP." + top;
        signals.clear();
        const auto* scopes = context.scopeNameMap();
        if (!scopes) return;
        for (const auto& scope : *scopes) {
            const std::string path = scope.first;
            if (path.compare(0, TOP.size(), TOP) || (path.size() > TOP.size() && path[TOP.size()] != '.')) continue;
            const std::string prefix = path.size() > TOP.size() ? path.substr(TOP.size() + 1) + "." : "";
            const auto* variables = scope.second->varsp();
            if (!variables) continue;
            for (const auto& entry : *variables) {
                const auto& v = entry.second;
                const auto type = v.vltype();
                if (type != VLVT_UINT8 && type != VLVT_UINT16 && type != VLVT_UINT32 && type != VLVT_UINT64 && type != VLVT_WDATA) continue;
                int count = v.udims() ? 1 : 0, first = 0;
                for (int d = 1; d <= v.udims(); d++) count *= v.elements(d);
                if (v.udims() == 1) first = std::min(v.left(1), v.right(1));
                signals.push_back({plain(prefix + entry.first), static_cast<uint8_t*>(v.datap()), int(v.entBits()), first, count, v.entSize(), v.isParam()});
            }
        }
        byName.clear();
        for (size_t i = 0; i < signals.size(); i++) byName[signals[i].name] = int(i);
        if (!gatheredFrom.empty()) gather(gatheredFrom);
        for (auto* p : {&launch, &pc, &trap, &valid, &ready, &instruction, &address, &strobes, &reads}) aim(*p);
        for (auto& p : captured) aim(p);
        for (auto& [id, b] : breaks) for (auto& t : b.terms) aim(t.at);
        launched = false;
        guarded = false;
        trapped = trap.signal >= 0 && value(trap);
    }

    void before()                       // the clock edge comes next
    {
        if (launch.signal < 0 || together) return;
        launched = value(launch);
        if (!guards.empty()) guard();
    }

    void after()                        // the edge is over; decides whether the design stops here
    {
        why.clear();
        if (!captured.empty()) {
            for (size_t i = 0; i < captured.size(); i++) ring[(clock % depth) * captured.size() + i] = value(captured[i]);
            kept = std::min(kept + 1, depth);
        }
        for (auto& [id, b] : breaks) {
            bool all = true, moment = false;
            for (auto& t : b.terms) {
                const auto now = value(t.at);
                const bool yes = t.op == Is::changing ? now != t.last : compare(now, t.op, t.value);
                moment |= t.op == Is::changing;
                t.last = now;
                all &= yes;
            }
            if (all && (moment || !b.was) && why.empty()) { why = "break"; which = id; }
            b.was = all;
        }
        if (launch.signal >= 0) {
            if (together) {
                launched = value(launch);
                if (!guards.empty()) guard();
            }
            if (launched) {
                const auto at = uint32_t(value(pc) << shift);
                if (guarded) why = "guard";
                else if (std::binary_search(pcs.begin(), pcs.end(), at)) why = "pc";
                else if (target && at == targetAddress) why = "step";
                else if (stepping && !(at >= low && at < high)) why = "step";
                guarded = false;
            }
            const bool now = trap.signal >= 0 && value(trap);
            if (now && (!trapped || stepping)) why = "trap";
            trapped = now;
        }
        if (left && --left == 0 && why.empty()) why = "clocks";
        if (!why.empty()) stop();
    }

    // The answer to one line. `restart` makes the design anew.
    template <class Restart> const char* ask(const char* line, Restart restart)
    {
        try { answer = work(line, restart); }
        catch (const std::exception& e) { answer = "{\"error\": " + quoted(e.what()) + "}"; }
        refresh();
        return answer.c_str();
    }

private:
    std::vector<Signal> signals;
    std::map<std::string, int> byName;
    std::map<int, Break> breaks;
    std::vector<uint32_t> pcs;
    std::vector<Guard> guards;
    std::vector<Place> captured;
    std::vector<std::string> capturedNames;
    std::vector<uint64_t> ring;
    uint64_t depth = 1, kept = 0, left = 0;
    std::vector<Pieces> pieces;
    std::map<const uint8_t*, std::vector<Piece>> behind;    // the flip-flops that drive a net of a netlist, by the net's place
    std::string gatheredFrom;
    Place launch, pc, trap, valid, ready, instruction, address, strobes, reads;
    int shift = 0;
    bool together = false;              // "now" of the core command
    bool launched = false, trapped = false, stepping = false, target = false, guarded = false;
    uint32_t low = 0, high = 0, targetAddress = 0, guardAddress = 0;
    std::string why, answer;
    int which = 0;

    void stop() { stopped = true; stepping = target = false; left = 0; low = high = 0; }
    void refresh() { active = !breaks.empty() || launch.signal >= 0 || !captured.empty() || left; }

    void aim(Place& p) const            // where the value is, so that a look at it each clock costs little
    {
        if (p.signal < 0) return;
        const auto& s = signals[p.signal];
        p.size = s.gathered < 0 && s.size <= 8 ? s.size : 0;
        p.at = p.size ? s.data + s.size * p.element : nullptr;
    }
    uint64_t value(const Place& p) const
    {
        switch (p.size) {
        case 1: return *p.at;
        case 2: { uint16_t v; std::memcpy(&v, p.at, 2); return v; }
        case 4: { uint32_t v; std::memcpy(&v, p.at, 4); return v; }
        case 8: { uint64_t v; std::memcpy(&v, p.at, 8); return v; }
        default: return get(signals[p.signal], p.element);
        }
    }
    static uint64_t mask(int bits) { return bits >= 64 ? ~0ULL : (1ULL << bits) - 1; }
    uint64_t get(const Signal& s, int element) const        // at most 64 bits
    {
        uint64_t v = 0;
        if (s.gathered < 0) std::memcpy(&v, s.data + s.size * element, std::min<size_t>(s.size, 8));
        else for (const auto& p : pieces[s.gathered][element]) {
            const uint64_t part = get(signals[p.signal], p.element) >> p.from & mask(p.bits);
            v = (v & ~(mask(p.bits) << p.to)) | part << p.to;
        }
        return v;
    }
    void set(const Signal& s, int element, uint64_t v)
    {
        if (s.gathered < 0) {
            v &= mask(s.bits);
            std::memcpy(s.data + s.size * element, &v, std::min<size_t>(s.size, 8));
            if (const auto it = behind.find(s.data); it != behind.end() && !s.count)
                for (const auto& p : it->second) set(signals[p.signal], 0, v >> p.to);
        }
        else for (const auto& p : pieces[s.gathered][element]) {
            const auto& to = signals[p.signal];
            const uint64_t there = get(to, p.element) & ~(mask(p.bits) << p.from);
            set(to, p.element, there | (v >> p.to & mask(p.bits)) << p.from);
        }
    }

    // "@ NAME BITS FIRST COUNT" begins one; "WORD TO BITS SIGNAL ELEMENT FROM" is a piece of it.
    void gather(const std::string& path)
    {
        std::ifstream file(path);
        if (!file) throw std::invalid_argument("cannot read " + path);
        pieces.clear();
        behind.clear();
        std::string word, name;
        std::vector<Piece>* net = nullptr;
        while (file >> word) {
            if (word == "=") {                                      // "= NET", and then its pieces are flip-flops
                file >> name;
                if (!byName.count(name)) throw std::invalid_argument("no signal " + name);
                net = &behind[signals[byName[name]].data];
                continue;
            }
            if (word == "@") {
                net = nullptr;
                int bits = 0, first = 0, count = 0;
                file >> name >> bits >> first >> count;
                if (byName.count(name) || bits < 1 || bits > 64 || count < 1) throw std::invalid_argument("cannot gather " + name);
                byName[name] = int(signals.size());
                signals.push_back({name, nullptr, bits, first, count, 8, false, int(pieces.size())});
                pieces.emplace_back(count);
                continue;
            }
            Piece p{};
            file >> p.to >> p.bits >> name >> p.element >> p.from;
            const auto it = byName.find(name);
            if (it == byName.end()) throw std::invalid_argument("no signal " + name);
            p.signal = it->second;
            auto& s = signals[p.signal];
            if ((pieces.empty() && !net) || p.element < 0 || p.element >= std::max(1, s.count) || p.bits < 1 || p.from < 0 || p.from + p.bits > s.bits || s.bits > 64 || s.gathered >= 0)
                throw std::invalid_argument("not a piece of " + name);
            s.piece = true;
            if (net) net->push_back(p);
            else pieces.back().at(std::stoul(word)).push_back(p);
        }
        for (const auto& whole : signals) if (whole.gathered >= 0)      // what else its cells have, such as an unused lane
            for (auto it = byName.lower_bound(whole.name + "."); it != byName.end() && !it->first.compare(0, whole.name.size() + 1, whole.name + "."); ++it) signals[it->second].piece = true;
        gatheredFrom = path;
    }

    void guard()                        // does the processor use a watched address in this clock?
    {
        if (!value(valid) || (ready.signal >= 0 && !value(ready)) || (instruction.signal >= 0 && value(instruction))) return;
        const auto a = uint32_t(value(address));
        const bool writes = value(strobes) != 0, read = reads.signal >= 0 ? value(reads) != 0 : !writes;
        for (const auto& g : guards)
            if (a + 3 >= g.low && a < g.high && ((g.kind != 'r' && writes) || (g.kind != 'w' && read))) { guarded = true; guardAddress = std::max(a, g.low); }
    }

    static bool compare(uint64_t a, Is op, uint64_t b)
    {
        switch (op) {
        case Is::equal: return a == b;
        case Is::unequal: return a != b;
        case Is::less: return a < b;
        case Is::notMore: return a <= b;
        case Is::more: return a > b;
        default: return a >= b;
        }
    }
    static std::string plain(std::string name)     // without the \ and the space of a Verilog name such as "\\a[0] "
    {
        name.erase(std::remove_if(name.begin(), name.end(), [](char c) { return c == '\\' || c == ' '; }), name.end());
        return name;
    }
    static std::string hex(uint64_t v) { char text[20]; std::snprintf(text, sizeof text, "%llx", (unsigned long long)v); return text; }
    static uint64_t number(const std::string& text)
    {
        size_t used = 0;
        const auto v = std::stoull(text, &used, 16);
        if (used != text.size()) throw std::invalid_argument("not a hexadecimal number: " + text);
        return v;
    }
    static std::string quoted(const std::string& text)
    {
        std::string out = "\"";
        for (char c : text) { if (c == '"' || c == '\\') out += '\\'; out += c; }
        return out + "\"";
    }
    static std::vector<std::string> rest(std::istringstream& in)
    {
        std::vector<std::string> out;
        for (std::string word; in >> word;) out.push_back(word);
        return out;
    }

    std::string shown(const Signal& s, int element) const
    {
        if (s.bits <= 64) return "\"" + hex(get(s, element)) + "\"";
        std::string text = "\"";
        for (int word = int(s.size / 4) - 1; word >= 0; word--) {
            uint32_t part;
            std::memcpy(&part, s.data + s.size * element + 4 * word, 4);
            char digits[10];
            std::snprintf(digits, sizeof digits, "%08x", part);
            text += digits;
        }
        return text + "\"";
    }

    Place find(const std::string& name, bool narrow = false) const
    {
        Place p;
        auto it = byName.find(name);
        int index = 0;
        bool indexed = false;
        if (it == byName.end() && !name.empty() && name.back() == ']') {
            const auto open = name.rfind('[');
            it = byName.find(name.substr(0, open));
            index = std::stoi(name.substr(open + 1));
            indexed = true;
        }
        if (it == byName.end()) throw std::invalid_argument("no signal " + name);
        const auto& s = signals[it->second];
        if (indexed && (!s.count || index < s.first || index >= s.first + s.count)) throw std::invalid_argument("outside of the array: " + name);
        if (narrow && s.bits > 64) throw std::invalid_argument(name + " is wider than 64 bits");
        if (narrow && s.count && !indexed) throw std::invalid_argument(name + " is an array: name one word of it, such as " + name + "[" + std::to_string(s.first) + "]");
        p.signal = it->second;
        p.element = indexed ? index - s.first : 0;
        aim(p);
        return p;
    }
    Place optional(const std::string& name) const { return name == "-" ? Place() : find(name, true); }

    void put(const Signal& s, int element, const std::string& text)
    {
        if (s.constant) throw std::invalid_argument(s.name + " is a constant");
        if (s.bits <= 64) {
            set(s, element, number(text));
            return;
        }
        std::string digits = std::string(2 * s.size > text.size() ? 2 * s.size - text.size() : 0, '0') + text;
        for (size_t word = 0; word < s.size / 4; word++) {
            const auto part = uint32_t(number(digits.substr(digits.size() - 8 * (word + 1), 8)));
            std::memcpy(s.data + s.size * element + 4 * word, &part, 4);
        }
    }

    std::string status() const
    {
        std::string out = std::string("{\"stopped\": ") + (stopped ? "true" : "false") + ", \"clock\": " + std::to_string(clock);
        if (stopped) out += ", \"why\": " + quoted(why);
        if (stopped && why == "break") out += ", \"id\": " + std::to_string(which);
        if (stopped && why == "guard") out += ", \"address\": " + std::to_string(guardAddress);
        return out + "}";
    }

    template <class Restart> std::string work(const std::string& line, Restart restart)
    {
        std::istringstream in(line);
        std::string what;
        in >> what;
        if (what == "status") return status();
        if (what == "signals") {
            std::string out = "[";
            for (const auto& s : signals) if (!s.piece)
                out += (out.size() > 1 ? ", [" : "[") + quoted(s.name) + ", " + std::to_string(s.bits) + ", " + std::to_string(s.first) + ", "
                       + std::to_string(s.count) + ", " + (s.constant ? "1]" : "0]");
            return out + "]";
        }
        if (what == "read") {
            std::string out = "[";
            for (const auto& name : rest(in)) { const auto p = find(name); out += (out.size() > 1 ? ", " : "") + shown(signals[p.signal], p.element); }
            return out + "]";
        }
        if (what == "words") {
            std::string name, out = "[";
            int from = 0, count = 0;
            in >> name >> from >> count;
            const auto& s = signals[find(name).signal];
            if (count < 1 || from < s.first || from + count > s.first + s.count) throw std::invalid_argument("outside of the array: " + name);
            for (int i = 0; i < count; i++) out += (i ? ", " : "") + shown(s, from - s.first + i);
            return out + "]";
        }
        if (what == "write") {
            std::string name;
            in >> name;
            const auto p = find(name);
            const auto& s = signals[p.signal];
            const auto values = rest(in);
            if (values.empty() || (values.size() > 1 && p.element + int(values.size()) > s.count)) throw std::invalid_argument("outside of the array: " + name);
            for (size_t i = 0; i < values.size(); i++) put(s, p.element + int(i), values[i]);
            restart(false);
            return "{}";
        }
        if (what == "break") {
            int id = 0;
            in >> id;
            const auto words = rest(in);
            Break b;
            if (words.empty() || words.size() % 3) throw std::invalid_argument("break ID NAME OP HEX ...");
            for (size_t i = 0; i < words.size(); i += 3) {
                static const std::map<std::string, Is> known{{"==", Is::equal}, {"!=", Is::unequal}, {"<", Is::less}, {"<=", Is::notMore}, {">", Is::more}, {">=", Is::notLess}, {"changes", Is::changing}};
                const auto op = known.find(words[i + 1]);
                if (op == known.end()) throw std::invalid_argument("unknown comparison " + words[i + 1]);
                Term t{find(words[i], true), op->second, number(words[i + 2]), 0};
                t.last = value(t.at);
                b.terms.push_back(t);
            }
            b.was = std::all_of(b.terms.begin(), b.terms.end(), [&](const Term& t) { return t.op != Is::changing && compare(t.last, t.op, t.value); });
            breaks[id] = b;
            return "{}";
        }
        if (what == "unbreak") { int id = 0; in >> id; breaks.erase(id); return "{}"; }
        if (what == "core") {
            std::string when;
            int by = 0;
            in >> when >> by;
            auto names = rest(in);
            if (names.size() < 3 || (when != "now" && when != "next") || by < 0 || by > 4) throw std::invalid_argument("core next|now SHIFT LAUNCH PC TRAP ...");
            names.resize(9, "-");
            const auto l = find(names[0], true), p = find(names[1], true), t = optional(names[2]);
            const auto v = optional(names[3]), r = optional(names[4]), i = optional(names[5]), a = optional(names[6]), s = optional(names[7]), k = optional(names[8]);
            together = when == "now"; shift = by; reads = k;
            launch = l; pc = p; trap = t; valid = v; ready = r; instruction = i; address = a; strobes = s;
            trapped = trap.signal >= 0 && value(trap);
            launched = false;
            return "{}";
        }
        if (what == "pcs") {
            std::vector<uint32_t> next;
            for (const auto& text : rest(in)) next.push_back(uint32_t(number(text)));
            std::sort(next.begin(), next.end());
            pcs = next;
            return "{}";
        }
        if (what == "guards") {
            const auto words = rest(in);
            if (words.size() % 3) throw std::invalid_argument("guards KIND LOW HIGH ...");
            if (!words.empty() && (valid.signal < 0 || address.signal < 0 || strobes.signal < 0)) throw std::invalid_argument("the processor's memory bus is not known");
            std::vector<Guard> next;
            for (size_t i = 0; i < words.size(); i += 3) next.push_back({words[i][0], uint32_t(number(words[i + 1])), uint32_t(number(words[i + 2]))});
            guards = next;
            guarded = false;
            return "{}";
        }
        if (what == "capture") {
            uint64_t clocks = 0;
            in >> clocks;
            const auto names = rest(in);
            if (names.size() > 32 || clocks > 65536 || (!names.empty() && !clocks)) throw std::invalid_argument("at most 32 signals and 65536 clocks");
            std::vector<Place> next;
            for (const auto& name : names) next.push_back(find(name, true));
            captured = next;
            capturedNames = names;
            depth = std::max<uint64_t>(clocks, 1);
            kept = 0;
            ring.assign(depth * captured.size(), 0);
            if (!captured.empty()) {                    // the clock where the design is now is the first one
                for (size_t i = 0; i < captured.size(); i++) ring[(clock % depth) * captured.size() + i] = value(captured[i]);
                kept = 1;
            }
            return "{}";
        }
        if (what == "wave") {
            std::string out = "{\"last\": " + std::to_string(clock) + ", \"first\": " + std::to_string(kept ? clock + 1 - kept : clock) + ", \"signals\": [";
            for (size_t i = 0; i < captured.size(); i++) {
                out += (i ? ", [" : "[") + quoted(capturedNames[i]) + ", " + std::to_string(signals[captured[i].signal].bits) + ", [";
                uint64_t last = 0;
                for (uint64_t n = 0; n < kept; n++) {
                    const uint64_t at = clock + 1 - kept + n, v = ring[(at % depth) * captured.size() + i];
                    if (n && v == last) continue;
                    out += (n ? ", [" : "[") + std::to_string(at) + ", \"" + hex(v) + "\"]";
                    last = v;
                }
                out += "]]";
            }
            return out + "]}";
        }
        if (what == "run") {
            std::string how, a, b;
            in >> how >> a >> b;
            stepping = target = false;
            left = 0;
            low = high = 0;
            if (how == "clocks") left = std::max<uint64_t>(1, std::stoull(a));
            else if (how == "step" || how == "to") {
                if (launch.signal < 0) throw std::invalid_argument("no processor is known in this design");
                if (how == "to") { target = true; targetAddress = uint32_t(number(a)); }
                else {
                    if (!b.empty()) { low = uint32_t(number(a)); high = uint32_t(number(b)); }
                    stepping = true;
                }
            }
            else if (!how.empty()) throw std::invalid_argument("run clocks, step or to");
            stopped = false;
            return status();
        }
        if (what == "pause" || what == "halt") {
            if (!stopped) { stop(); why = what == "halt" ? "start" : "pause"; }
            return status();
        }
        if (what == "gather") {
            if (!gatheredFrom.empty()) return "{}";
            std::string path;
            std::getline(in >> std::ws, path);
            gather(path);
            return "{}";
        }
        if (what == "clock") {
            int n = 0;
            in >> n;
            if (n < 0 || n >= domains) throw std::invalid_argument("the design has " + std::to_string(domains) + " clocks");
            if (n != domain) { domain = n; clock = kept = 0; launched = false; }
            return "{}";
        }
        if (what == "detach") {
            breaks.clear(); pcs.clear(); guards.clear(); captured.clear(); capturedNames.clear();
            launch = Place();
            stepping = target = stopped = false;
            left = 0;
            return status();
        }
        if (what == "reset") {
            std::vector<std::pair<int, std::vector<std::string>>> saved;
            for (const auto& name : rest(in)) {
                const auto n = find(name).signal;
                const auto& s = signals[n];
                saved.push_back({n, {}});
                for (int i = 0; i < std::max(1, s.count); i++) { const auto text = shown(s, i); saved.back().second.push_back(text.substr(1, text.size() - 2)); }
            }
            restart(true);
            for (const auto& [n, texts] : saved) for (size_t i = 0; i < texts.size(); i++) put(signals[n], int(i), texts[i]);
            restart(false);
            for (auto& [id, b] : breaks) { b.was = false; for (auto& t : b.terms) t.last = value(t.at); }
            kept = 0;
            return status();
        }
        throw std::invalid_argument("unknown command " + what);
    }
};
}
