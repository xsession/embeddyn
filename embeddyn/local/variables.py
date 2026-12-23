"""The variables of a firmware by name: where they lie in memory, and what their bytes mean.

``variables(elf)`` reads the debug information (DWARF) of an ELF file: global and static variables with their types, also
the members of structures and the elements of arrays (``pid.limit[2]``). Without debug information the symbol table still
gives names and sizes. ``resolve`` gives a place in memory, ``decode`` a number from its bytes, ``encode`` the bytes for a value.
"""

from __future__ import annotations

import io
import math
import re
import struct
import threading
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

try:
    from elftools.elf.elffile import ELFFile
except ImportError:  # pragma: no cover
    ELFFile = None

# their data addresses are not those of the bus: C2000 counts 16-bit words, AVR adds 0x800000
UNSUPPORTED = {"EM_TI_C2000": "C2000 (its addresses count 16-bit words)", "EM_AVR": "AVR (its data addresses are shifted)"}
QUALIFIERS = {"DW_TAG_typedef", "DW_TAG_const_type", "DW_TAG_volatile_type", "DW_TAG_restrict_type", "DW_TAG_atomic_type"}
RECORDS = {"DW_TAG_structure_type", "DW_TAG_union_type", "DW_TAG_class_type"}
STEP = re.compile(r"\.([A-Za-z_]\w*)|\[(\d+)\]")


@dataclass
class Variable:
    """A place in memory. ``kind``: int, uint, float, bool, enum, pointer; or struct and array, which hold others."""

    name: str
    address: int
    size: int
    kind: str
    type: str
    writable: bool = True
    big: bool = False                                            # byte order
    bits: tuple[int, int] | None = None                          # of a bit field: the lowest bit and the number of bits
    signed: bool = False                                         # of an enum
    names: dict[int, str] = field(default_factory=dict)          # of an enum
    die: Any = None
    depth: int = 0                                               # of a table in a table

    @property
    def leaf(self) -> bool:
        return self.kind not in ("struct", "array")

    def decode(self, data: bytes) -> int | float | bool:
        if self.kind == "float":
            return struct.unpack((">" if self.big else "<") + {2: "e", 4: "f", 8: "d"}[self.size], data)[0]
        signed = self.kind == "int" or (self.kind == "enum" and self.signed)
        number = int.from_bytes(data, "big" if self.big else "little", signed=signed and not self.bits)
        if self.bits:
            low, count = self.bits
            number = number >> low & (1 << count) - 1
            if signed and number >> count - 1:
                number -= 1 << count
        return bool(number) if self.kind == "bool" else number

    def encode(self, value: Any, before: bytes = b"") -> bytes:
        """The bytes for a value; ``before`` are the bytes there now, which a bit field needs."""
        order = "big" if self.big else "little"
        if self.kind == "float":
            try:
                number = float(value)
                return struct.pack((">" if self.big else "<") + {2: "e", 4: "f", 8: "d"}[self.size], number)
            except (TypeError, ValueError, OverflowError) as error:
                raise ValueError(f"{self.name} takes a number that fits {self.type}, not {value!r}") from error
        whole = self._whole(value)
        count = self.bits[1] if self.bits else 8 * self.size
        signed = self.kind == "int" or (self.kind == "enum" and self.signed)
        low, high = (-(1 << count - 1), (1 << count - 1) - 1) if signed else (0, (1 << count) - 1)
        if self.kind == "bool":
            high = 1
        if not low <= whole <= high:
            raise ValueError(f"{self.name} ({self.type}) takes {low} to {high}, not {whole}")
        if self.bits:
            mask = (1 << count) - 1 << self.bits[0]
            whole = int.from_bytes(before, order) & ~mask | whole << self.bits[0] & mask
            return whole.to_bytes(self.size, order)
        return whole.to_bytes(self.size, order, signed=signed)

    def _whole(self, value: Any) -> int:
        if isinstance(value, str):
            text = value.strip()
            for number, name in self.names.items():
                if name == text:
                    return number
            if self.kind == "bool" and text.lower() in ("true", "false", "on", "off"):
                return int(text.lower() in ("true", "on"))
            try:
                return int(text, 0)
            except ValueError:
                try:
                    value = float(text)
                except ValueError as error:
                    known = f" or one of {', '.join(list(self.names.values())[:12])}" if self.names else ""
                    raise ValueError(f"{self.name} takes a whole number{known}, not {text!r}") from error
        if isinstance(value, float) and math.isfinite(value) and value == int(value):
            value = int(value)
        if not isinstance(value, int):
            raise ValueError(f"{self.name} takes a whole number, not {value!r}")
        return int(value)

    def text(self, value: int | float | bool) -> str:
        """What a person wants to read, where that is not the number itself."""
        if self.kind == "enum":
            return self.names.get(int(value), "")
        if self.kind == "pointer":
            return f"0x{int(value):0{2 * self.size}x}"
        return ""

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "type": self.type, "kind": self.kind, "size": self.size, "address": self.address,
                "writable": self.writable, "leaf": self.leaf, "names": list(self.names.values())[:200]}


class Variables:
    """The variables of one ELF file. The types are read when somebody asks for them."""

    def __init__(self, path: str | Path):
        elf = ELFFile(io.BytesIO(Path(path).read_bytes()))
        machine = elf["e_machine"]
        if machine in UNSUPPORTED:
            raise ValueError(f"variables of {UNSUPPORTED[machine]} cannot be watched yet")
        self.lock = threading.RLock()                            # the types are read from one stream
        self.big = not elf.little_endian
        self.debug = elf.has_dwarf_info()
        self.roots: dict[str, Variable] = {}
        self._members_read: list[Variable] | None = None
        self._places = [(int(s["sh_addr"]), int(s["sh_addr"]) + int(s["sh_size"]), bool(s["sh_flags"] & 1))
                        for s in elf.iter_sections() if s["sh_flags"] & 2 and not s["sh_flags"] & 0x400 and s["sh_size"]]
        objects = self._objects(elf)
        found: list[tuple[str, str, Variable]] = []
        if self.debug:
            found = list(self._from_debug(elf.get_dwarf_info(), {address for address, _, _ in objects}))
        known = {variable.address for _, _, variable in found}
        for address, size, name in objects:
            if address not in known and size and (writable := self._writable(address)) is not None:
                found.append((name, "", self._plain(name, address, size, writable)))
        names: dict[str, list[tuple[str, Variable]]] = {}
        for name, file, variable in found:
            names.setdefault(name, []).append((file, variable))
        for name, same in names.items():                         # static variables of different files may share a name
            for file, variable in same:
                full = name if len(same) == 1 else f"{file or 'other'}:{name}"
                variable.name = full if full not in self.roots else f"{full}@{variable.address:x}"
                self.roots[variable.name] = variable
        self.code = [(int(s["sh_addr"]) + at, s.data()[at:at + 64]) for s in elf.iter_sections()
                     if s["sh_flags"] & 4 and s["sh_type"] == "SHT_PROGBITS" and s["sh_size"] >= 64
                     for at in {0, (int(s["sh_size"]) // 2 & ~3) - 32 if s["sh_size"] >= 256 else 0}][:4]

    # -- reading the file -----------------------------------------------------------------------------------------
    @staticmethod
    def _objects(elf: Any) -> list[tuple[int, int, str]]:
        found = {}
        for section in elf.iter_sections():
            if hasattr(section, "iter_symbols"):
                for symbol in section.iter_symbols():
                    if symbol["st_info"]["type"] == "STT_OBJECT" and symbol["st_shndx"] != "SHN_UNDEF" and symbol.name:
                        found[int(symbol["st_value"]), symbol.name] = int(symbol["st_size"])
        return [(address, size, name) for (address, name), size in found.items()]

    def _writable(self, address: int) -> bool | None:
        """None: nothing of the firmware lies there."""
        return next((writable for start, end, writable in self._places if start <= address < end), None)

    def _plain(self, name: str, address: int, size: int, writable: bool) -> Variable:
        if size in (1, 2, 4, 8):
            return Variable(name, address, size, "uint", f"{size} byte{'s' * (size > 1)}, type unknown", writable, self.big)
        return Variable(name, address, size, "array", f"{size} bytes, type unknown", writable, self.big)

    def _from_debug(self, dwarf: Any, objects: set[int]) -> Iterator[tuple[str, str, Variable]]:
        seen = set()
        for unit in dwarf.iter_CUs():
            top = unit.get_top_DIE()
            file = _text(top, "DW_AT_name").replace("\\", "/").rsplit("/", 1)[-1]
            for function, die in _walk(top, ""):
                address = self._place(die, unit, dwarf)
                # what the linker threw away keeps an address near 0: only the symbol table tells it from a real one
                if address is None or address in seen or (objects and address not in objects):
                    continue
                writable = self._writable(address)
                source = _declaration(die)
                name = _text(source, "DW_AT_name")
                if writable is None or not name:
                    continue
                seen.add(address)
                variable = self._typed(name, address, _type_of(die) or _type_of(source), writable)
                if variable is not None:
                    yield function + _scope(source) + name, file, variable

    @staticmethod
    def _place(die: Any, unit: Any, dwarf: Any) -> int | None:
        location = die.attributes.get("DW_AT_location")
        if location is None or not isinstance(location.value, (list, bytes)):
            return None
        code = bytes(location.value)
        size = unit["address_size"]
        if code[:1] == b"\x03" and len(code) >= 1 + size:                                        # DW_OP_addr
            address, rest = int.from_bytes(code[1:1 + size], "little" if dwarf.config.little_endian else "big"), code[1 + size:]
        elif code[:1] == b"\xa1":                                                                # DW_OP_addrx
            index, rest = _uleb(code[1:])
            address = dwarf.get_addr(unit, index)
        else:
            return None
        if rest[:1] == b"\x23":                                                                  # DW_OP_plus_uconst
            more, rest = _uleb(rest[1:])
            address += more
        return address if not rest else None

    # -- types ----------------------------------------------------------------------------------------------------
    def _typed(self, name: str, address: int, die: Any, writable: bool = True) -> Variable | None:
        shown, constant = "", False
        while die is not None and die.tag in QUALIFIERS:
            if die.tag == "DW_TAG_typedef" and not shown:
                shown = _text(die, "DW_AT_name")
            constant |= die.tag == "DW_TAG_const_type"
            die = _type_of(die)
        if die is None:
            return None
        size = _number(die, "DW_AT_byte_size")
        make = lambda kind, text, **more: Variable(name, address, size, kind, shown or text, writable and not constant, self.big, die=die, **more)  # noqa: E731
        label = _text(die, "DW_AT_name")
        if die.tag == "DW_TAG_base_type":
            encoding = _number(die, "DW_AT_encoding")
            if encoding == 4 and size in (2, 4, 8):
                return make("float", label)
            kind = {2: "bool", 5: "int", 6: "int", 7: "uint", 8: "uint", 0x10: "uint"}.get(encoding)
            return make(kind, label) if kind and 0 < size <= 8 else None
        if die.tag == "DW_TAG_enumeration_type":
            names = {}
            for child in die.iter_children():
                if child.tag == "DW_TAG_enumerator" and "DW_AT_const_value" in child.attributes:
                    names[_number(child, "DW_AT_const_value")] = _text(child, "DW_AT_name")
            return make("enum", f"enum {label}".strip(), names=names, signed=any(n < 0 for n in names)) if 0 < size <= 8 else None
        if die.tag in ("DW_TAG_pointer_type", "DW_TAG_reference_type", "DW_TAG_rvalue_reference_type"):
            size = size or die.cu["address_size"]
            return make("pointer", "pointer")
        if die.tag in RECORDS:
            return make("struct", f"{die.tag[7:-5].replace('structure', 'struct')} {label}".strip()) if size else None
        if die.tag == "DW_TAG_array_type":
            counts = _counts(die)
            element = self._typed("", 0, _type_of(die))
            if element is None or not counts or not math.prod(counts):
                return None
            size = element.size * math.prod(counts)
            return make("array", element.type + "".join(f"[{n}]" for n in counts))
        return None

    def children(self, parent: Variable) -> Iterator[Variable]:
        """The members of a structure or the elements of an array, one level down."""
        if parent.kind == "struct":
            yield from self._members(parent, parent.die, parent.address)
        elif parent.kind == "array":
            for index in range(self._length(parent)):
                if (one := self._element(parent, index)) is not None:
                    yield one

    def _members(self, parent: Variable, die: Any, base: int) -> Iterator[Variable]:
        for child in die.iter_children():
            if child.tag not in ("DW_TAG_member", "DW_TAG_inheritance") or "DW_AT_external" in child.attributes or "DW_AT_const_value" in child.attributes:
                continue
            offset, name = _number(child, "DW_AT_data_member_location"), _text(child, "DW_AT_name")
            if not name:                                         # an unnamed struct or union, or the base class: its members count as ours
                inner = self._typed("", 0, _type_of(child))
                if inner is not None and inner.kind == "struct":
                    yield from self._members(parent, inner.die, base + offset)
                continue
            one = self._typed(f"{parent.name}.{name}", base + offset, _type_of(child), parent.writable)
            if one is None:
                continue
            if "DW_AT_bit_size" in child.attributes:
                self._bit_field(one, child, base, offset)
            yield one

    def _bit_field(self, one: Variable, die: Any, base: int, offset: int) -> None:
        count = _number(die, "DW_AT_bit_size")
        if "DW_AT_data_bit_offset" in die.attributes or "DW_AT_bit_offset" not in die.attributes:
            first = 8 * offset + _number(die, "DW_AT_data_bit_offset")
            width = next((w for w in (1, 2, 4, 8) if first // (8 * w) == (first + count - 1) // (8 * w)), 8)
            start = first // (8 * width) * width
            low = first - 8 * start
            if self.big:
                low = 8 * width - low - count
        else:                                                    # DWARF 2 and 3 count from the highest bit
            width, start = _number(die, "DW_AT_byte_size") or one.size, offset
            low = 8 * width - _number(die, "DW_AT_bit_offset") - count
        one.address, one.size, one.bits, one.type = base + start, width, (low, count), f"{one.type}, {count} bit{'s' * (count > 1)}"

    def _length(self, array: Variable) -> int:
        if array.die is None:
            return array.size // (1 if array.size % 4 else 4)
        counts = _counts(array.die)[array.depth:]
        return counts[0]

    def _element(self, array: Variable, index: int) -> Variable | None:
        name = f"{array.name}[{index}]"
        if array.die is None:                                    # no debug information: words, or bytes
            size = 1 if array.size % 4 else 4
            return self._plain(name, array.address + index * size, size, array.writable)
        depth = array.depth
        rest = _counts(array.die)[depth + 1:]
        element = self._typed(name, 0, _type_of(array.die), array.writable)
        if element is None:
            return None
        size = element.size * math.prod(rest)
        element.address = array.address + index * size
        if rest:
            kind = element.type + "".join(f"[{n}]" for n in rest)
            element = Variable(name, element.address, size, "array", kind, element.writable, self.big, die=array.die, depth=depth + 1)
        return element

    # -- asking ---------------------------------------------------------------------------------------------------
    def resolve(self, path: str) -> Variable:
        """The variable, member or element called ``path``; ValueError when there is none."""
        path = path.strip()
        with self.lock:
            root = next((path[:end] for end in range(len(path), 0, -1)
                         if (end == len(path) or path[end] in ".[") and path[:end] in self.roots), None)
            if root is None:
                raise ValueError(f"the firmware has no variable {path!r}")
            one, at = self.roots[root], len(root)
            while at < len(path):
                step = STEP.match(path, at)
                following = None
                if step and step[2] and one.kind == "array" and int(step[2]) < self._length(one):
                    following = self._element(one, int(step[2]))
                elif step and step[1] and one.kind == "struct":
                    following = next((m for m in self.children(one) if m.name == f"{one.name}.{step[1]}"), None)
                if following is None:
                    raise ValueError(f"{one.name} ({one.type}) has no {path[at:]}")
                one, at = following, step.end()
            return one

    def search(self, query: str, limit: int = 60) -> dict[str, Any]:
        """Variables whose name holds the query, the best matches first; ``pid.`` and ``table[`` list what is inside."""
        query = query.strip()
        with self.lock:
            inside = re.fullmatch(r"(.+?)(\.\w*|\[\d*)", query)
            if inside and query not in self.roots:
                try:
                    parent = self.resolve(inside[1])
                except ValueError:
                    parent = None
                if parent is not None and not parent.leaf:
                    found, wanted = [], (parent.name + inside[2]).lower()
                    for one in self.children(parent):
                        if one.name.lower().startswith(wanted):
                            found.append(one)
                            if len(found) > limit:
                                break
                    return {"variables": [one.as_dict() for one in found[:limit]], "more": len(found) > limit}
            low = query.lower()
            names = [name for name in self.roots if low in name.lower()]
            if not names:                                        # a whole path: ``table[1]``, ``pid.limit[2]``
                try:
                    return {"variables": [self.resolve(query).as_dict()], "more": False}
                except ValueError:
                    pass
            names.sort(key=lambda n: (n.lower() != low, not n.lower().startswith(low), not self.roots[n].writable, n.startswith("_"), n.lower()))
            found = [self.roots[name] for name in names[:limit]]
            more = len(names) > limit
            if low and not more:                                 # ``speed`` finds motor.speed too
                inner = [one for one in self._inner() if low in one.name.rsplit(".", 1)[-1].lower()]
                more, found = len(found) + len(inner) > limit, [*found, *inner][:limit]
            return {"variables": [one.as_dict() for one in found], "more": more}

    def _inner(self) -> list[Variable]:
        """The members of all structures (not those in tables), three levels deep; read once."""
        if self._members_read is None:
            self._members_read = found = []
            level = [one for one in self.roots.values() if one.kind == "struct"]
            for _ in range(3):
                level = [member for one in level for member in self.children(one)]
                found += level
                level = [one for one in level if one.kind == "struct"]
                if len(found) > 50000:
                    break
        return self._members_read


def _walk(die: Any, function: str) -> Iterator[tuple[str, Any]]:
    """The variables of a unit; static ones of a function carry its name: ``main.count``."""
    for child in die.iter_children():
        if child.tag == "DW_TAG_variable":
            yield function, child
        elif child.tag == "DW_TAG_namespace" or child.tag in ("DW_TAG_lexical_block", "DW_TAG_inlined_subroutine"):
            yield from _walk(child, function)
        elif child.tag == "DW_TAG_subprogram":
            yield from _walk(child, (_text(_declaration(child), "DW_AT_name") or "function") + ".")


def _declaration(die: Any) -> Any:
    for _ in range(4):
        link = next((a for a in ("DW_AT_specification", "DW_AT_abstract_origin") if a in die.attributes), None)
        if link is None:
            break
        die = die.get_DIE_from_attribute(link)
    return die


def _scope(die: Any) -> str:
    names = []
    while (die := die.get_parent()) is not None:
        if die.tag == "DW_TAG_namespace" or die.tag in RECORDS:
            names.append(_text(die, "DW_AT_name") or "(anonymous)")
    return "".join(f"{name}::" for name in reversed(names))


def _type_of(die: Any) -> Any:
    return die.get_DIE_from_attribute("DW_AT_type") if "DW_AT_type" in die.attributes else None


def _text(die: Any, name: str) -> str:
    value = die.attributes.get(name)
    return value.value.decode("utf-8", "replace") if value is not None and isinstance(value.value, bytes) else ""


def _number(die: Any, name: str) -> int:
    value = die.attributes.get(name)
    if value is None:
        return 0
    if isinstance(value.value, (list, bytes)):                   # DWARF 2: DW_OP_plus_uconst
        code = bytes(value.value)
        return _uleb(code[1:])[0] if code[:1] == b"\x23" else 0
    return int(value.value)


def _counts(array: Any) -> list[int]:
    counts = []
    for child in array.iter_children():
        if child.tag == "DW_TAG_subrange_type":
            fixed = [a for a in ("DW_AT_count", "DW_AT_upper_bound") if a in child.attributes and isinstance(child.attributes[a].value, int)
                     and not child.attributes[a].form.startswith("DW_FORM_ref")]
            counts.append(_number(child, fixed[0]) + (fixed[0] == "DW_AT_upper_bound") if fixed else 0)
    return counts


def _uleb(data: bytes) -> tuple[int, bytes]:
    number = 0
    for index, byte in enumerate(data):
        number |= (byte & 0x7F) << 7 * index
        if not byte & 0x80:
            return number, data[index + 1:]
    return number, b""


def variables(path: str | Path | None) -> Variables:
    """The variables of an ELF file; ValueError when it has none that can be read."""
    if ELFFile is None:
        raise ValueError("pyelftools is needed to read variables")
    if path is None:
        raise ValueError("choose the firmware as an ELF file: the names of variables are in it")
    file = Path(path)
    with file.open("rb") as handle:
        if handle.read(4) != b"\x7fELF":
            raise ValueError("this firmware is no ELF file: HEX and BIN files hold no names of variables")
    stat = file.stat()
    return _variables(str(file), stat.st_mtime_ns, stat.st_size)


@lru_cache(maxsize=4)
def _variables(path: str, _changed: int, _size: int) -> Variables:
    try:
        return Variables(path)
    except ValueError:
        raise
    except Exception as error:                                   # noqa: BLE001 - a damaged or foreign file
        raise ValueError(f"the variables of this ELF file cannot be read ({type(error).__name__}: {error})") from error
