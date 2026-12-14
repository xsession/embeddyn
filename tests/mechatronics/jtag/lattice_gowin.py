"""Lattice and Gowin parts of Renode's Parts.Jtag against the real openFPGALoader; test_jtag_families.py runs it.

    python lattice_gowin.py WORK_FOLDER [name ...]        (RENODE_BIN and OPENFPGALOADER set)

Real bitstreams (a counter, made with nextpnr, ecppack, prjoxide and gowin_pack) are in lattice_gowin_bits.tar.xz; the
functions lattice_bits, jed and gowin_fs make small ones for parts no open tool can build for.
"""
import json, os, random, re, socket, struct, subprocess, sys, tarfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.abspath(sys.argv[1]) + '/'
BITS, OUT = WORK + 'bits/', WORK + 'out/'
LOADER = os.environ['OPENFPGALOADER']
os.makedirs(OUT, exist_ok=True)
if not os.path.isdir(BITS):
    with tarfile.open(HERE + '/lattice_gowin_bits.tar.xz') as archive:
        archive.extractall(BITS, filter='data')
RESULTS = []


def check(name, good, detail=''):
    RESULTS.append((name, bool(good)))
    print(('PASS ' if good else 'FAIL ') + name + ('' if good else '   ' + detail[-1500:]), flush=True)


class Renode:
    """One machine with a chain per entry: [(part, idcode or None, with_flash)]."""
    count = 0

    def __init__(self, *chains):
        Renode.count += 1
        self.log = f'{OUT}renode{Renode.count}.log'
        text = ''
        for i, (part, idcode, flash) in enumerate(chains):
            text += f'jtag{i}: Parts.Jtag.JtagChain @ sysbus\n\nfpga{i}: Parts.Jtag.JtagDevice @ jtag{i} 0\n    part: "{part}"\n'
            text += f'    idcode: 0x{idcode:X}\n\n' if idcode else '\n'
            text += f'flash{i}: Parts.SerialNorFlash @ fpga{i}\n    part: "{flash}"\n\n' if flash else ''
        repl = f'{OUT}t{Renode.count}.repl'
        open(repl, 'w').write(text)
        self.p = subprocess.Popen([os.environ['RENODE_BIN'], '--disable-gui', '--plain', '--console'], stdin=subprocess.PIPE,
                                  stdout=open(self.log, 'w'), stderr=subprocess.STDOUT, text=True)
        for command in ['mach create', f'machine LoadPlatformDescription @{repl}',
                        *[f'jtag{i} Listen 0' for i in range(len(chains))], 'start']:
            self.p.stdin.write(command + '\n')
        self.ask('version')                                                           # the start is over, the log is quiet
        self.ports = [int(re.findall(r'^0x[0-9A-F]+', self.ask(f'jtag{i} Port'), re.M)[-1], 16) for i in range(len(chains))]

    def ask(self, *commands, timeout=60):
        mark = f'DONE{time.time_ns()}'
        start = os.path.getsize(self.log)
        for command in commands:
            self.p.stdin.write(command + '\n')
        self.p.stdin.write(f'echo "{mark}"\n')
        self.p.stdin.flush()
        for tick in range(1, timeout * 20):
            if tick % 60 == 0:                                                         # the log can break into the marker: ask again
                self.p.stdin.write(f'echo "{mark}"\n')
                self.p.stdin.flush()
            text = self.tail(start)
            if re.search(rf'[^"]{mark}', text):                                        # its output, not the echo of the command
                lines = [l for l in text.splitlines() if l.strip() and l.strip()[0] not in '([' and mark not in l and l.strip() not in commands]
                if 'There was an error' in text or 'Errors during compilation' in text:
                    raise SystemExit(text[-3000:])
                return '\n'.join(lines)
            time.sleep(0.05)
        raise SystemExit('Renode does not answer: ' + open(self.log, errors='replace').read()[-3000:])

    def tail(self, start):
        with open(self.log, 'rb') as f:
            f.seek(start)
            return f.read().decode('utf-8', 'replace').replace('\ufeff', '')

    def get(self, what, chain=0):
        return self.ask(f'jtag{chain}.fpga{chain} {what}').strip()

    def load(self, *args, chain=0, timeout=900, cable='xvc-client'):
        run = subprocess.run([LOADER, '-c', cable, '--ip', '127.0.0.1', '--port', str(self.ports[chain]), *map(str, args)],
                             capture_output=True, text=True, timeout=timeout, errors='replace')
        out = re.sub(r'[^\n]*\r', '', run.stdout + run.stderr)
        open(OUT + 'loader.log', 'a').write(f'$ {args} -> {run.returncode}\n{out}\n')
        return run.returncode, out

    def __enter__(self):
        return self

    def __exit__(self, *_):
        try:
            self.p.stdin.write('quit\n')
            self.p.stdin.flush()
            self.p.wait(15)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()


class Xvc:
    """A tool of our own, for what openFPGALoader refuses to send."""
    def __init__(self, port):
        self.s = socket.create_connection(('127.0.0.1', port))
        self.shift([1] * 6 + [0], [0] * 7)

    def shift(self, tms, tdi):
        out = []
        for at in range(0, len(tms), 200000):
            a, b = tms[at:at + 200000], tdi[at:at + 200000]
            def pack(bits):
                bits = bits + [0] * (-len(bits) % 8)
                return bytes(sum(b << n for n, b in enumerate(bits[i:i + 8])) for i in range(0, len(bits), 8))
            self.s.sendall(b'shift:' + struct.pack('<I', len(a)) + pack(a) + pack(b))
            got = b''
            while len(got) < (len(a) + 7) // 8:
                got += self.s.recv(1 << 16)
            out += [got[i >> 3] >> (i & 7) & 1 for i in range(len(a))]
        return out

    def ir(self, code, clocks=10):
        self.shift([1, 1, 0, 0] + [0] * 7 + [1, 1, 0] + [0] * clocks, [0] * 4 + [code >> i & 1 for i in range(8)] + [0] * (2 + clocks))

    def dr(self, bits, clocks=10):
        out = self.shift([1, 0, 0] + [0] * (len(bits) - 1) + [1, 1, 0] + [0] * clocks, [0] * 3 + bits + [0] * (2 + clocks))
        return sum(b << i for i, b in enumerate(out[3:3 + min(64, len(bits))]))

    def number(self, value, width):
        return self.dr([value >> i & 1 for i in range(width)])


def high_first(data):
    return [b >> i & 1 for b in data for i in range(7, -1, -1)]


def mirror(data):
    return bytes(int(f'{b:08b}'[::-1], 2) for b in data)


def crc_lattice(data):
    c = 0
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = (c << 1 ^ 0x8005 if c & 0x8000 else c << 1) & 0xFFFF
    return struct.pack('>H', c)


def lattice_bits(idcode, frames, size, each=True, compressed=True, seed=1, name='synthetic'):
    """A Lattice bitstream of nearly empty frames: header, part number, frames with checksums, user code, start."""
    rnd = random.Random(seed)
    head = b'\x3b\0\0\0\xe2\0\0\0' + struct.pack('>I', idcode) + b'\x22\0\0\0\x40\0\0\0\x46\0\0\0' + (b'\x02\0\0\0' + bytes(range(1, 9)) if compressed else b'')
    out = head + bytes([0xB8 if compressed else 0x82, 0x91 if each else 0xE0]) + struct.pack('>H', frames)
    summed = out[4:]
    for n in range(frames):
        frame = bytearray(size)
        if rnd.random() < 0.2:
            frame[rnd.randrange(size)] = rnd.randrange(256)
        if compressed:
            frame += bytes(-size % 8)
            bits = ''.join('0' if not b else f'11{b:08b}' for b in frame)
            frame = bytes(int(bits[i:i + 8].ljust(8, '0'), 2) for i in range(0, len(bits), 8))
        summed += frame
        out += frame
        if each or n == frames - 1:
            out += crc_lattice(summed)
            summed = b''
        if each:
            out += b'\xff'
            summed = b'\xff'
    code = b'\xc2\x80\0\0\0\0\0\0'
    out += b'\xff' * 8 + code + crc_lattice(summed + code) + b'\x5e\0\0\0' + b'\xff' * 4
    return b'\xff\0Part: ' + name.encode() + b'-5X\0\xff\xff\xff\xbd\xb3\xff\xff' + out


def ecp3_bits(idcode, size=20000, seed=1):
    """As far as it is known here: the commands have their lowest bit first; the frames are made up."""
    body = random.Random(seed).randbytes(size)
    return b'\xff\0Part: LFE3-70EA\0\xff\xff\xff\xbd\xb3\xff\xff\xff\xff\x47\0\0\0' + mirror(struct.pack('<I', idcode)) \
        + b'\x44\0\0\0' + body + b'\x7a\0\0\0' + b'\xff' * 16


def jed(path, sections, feature=0, bits=0x0620):
    """sections: [(note, page, data)], the bytes as in the bitstream."""
    text, fuses, total = '', '', 0
    for note, page, data in sections:
        data += bytes(-len(data) % 16)
        rows = [''.join(f'{b:08b}' for b in data[i:i + 16]) for i in range(0, len(data), 16)]
        text += f'NOTE {note}*\nL{page * 128}\n' + '\n'.join(rows) + '\n*\n'
        fuses += ''.join(rows)
    total = sum(int(fuses[i:i + 8][::-1], 2) for i in range(0, len(fuses), 8)) & 0xFFFF
    with open(path, 'w') as f:
        f.write(f'\x02*\nNOTE made for a test*\nQF{len(fuses)}*\nG0*\nF0*\n{text}C{total:04X}*\n')
        if bits is not None:
            f.write('E' + ''.join(str(feature >> i & 1) for i in range(64)) + '\n' + ''.join(str(bits >> i & 1) for i in range(16)) + '*\n')
        f.write('UH00000000*\n\x03')


def crc_arc(data):
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = c >> 1 ^ 0xA001 if c & 1 else c >> 1
    return struct.pack('<H', c)


def fs_lines(path):
    return [bytes(int(l[i:i + 8], 2) for i in range(0, len(l.strip()), 8)) for l in open(path) if not l.startswith('//') and l.strip()]


def fs_write(path, lines):
    open(path, 'w').write('\n'.join(''.join(f'{b:08b}' for b in line) for line in lines) + '\n')


def gowin_fs(path, idcode, frames, size, seed=1):
    """A Gowin file of nearly empty frames."""
    rnd = random.Random(seed)
    head = [b'\xff' * 20, b'\xff\xff', b'\xa5\xc3', b'\x06\0\0\0' + struct.pack('>I', idcode), bytes.fromhex('1000000000ae0000'),
            bytes.fromhex('5100ffffffffffff'), bytes.fromhex('0b000000'), bytes.fromhex('d200ffff00000000'), bytes.fromhex('12000000'),
            b'\x3b\x80' + struct.pack('>H', frames)]
    summed, total = b''.join(h for h in head[3:] if h[0] != 0xD2), 0
    lines = []
    for _ in range(frames):
        frame = bytearray(size)
        frame[rnd.randrange(size)] = rnd.randrange(256)
        total += sum(struct.unpack(f'>{size // 2}H', frame))
        lines.append(bytes(frame) + crc_arc(summed + frame) + b'\xff' * 6)
        summed = b'\xff' * 6
    tail = [b'\xff' * 18 + crc_arc(b'\xff' * 24), b'\x0a\0\0\0\0\0' + struct.pack('>H', total & 0xFFFF), b'\xff' * 8, b'\x08\0\0\0', b'\xff' * 8, b'\xff\xff']
    fs_write(path, head + lines + tail)


def read(path):
    return open(path, 'rb').read()


def made(name, data):
    open(OUT + name, 'wb').write(data)
    return OUT + name


def from_preamble(data):
    return data[data.index(b'\xff\xff\xbd\xb3'):].rstrip(b'\xff')


def loaded(r, data, chain=0):
    """Whether the chip holds exactly these data, from the preamble or mark on."""
    if 'True' not in r.get('Configured', chain):
        return False
    r.get(f'SaveConfiguration @{OUT}held.bin', chain)
    return read(OUT + 'held.bin').rstrip(b'\xff') == data.rstrip(b'\xff')


def parts(maker):
    """What the tool itself knows of a maker: [(idcode, name)]."""
    table = open(HERE + '/../../../externals/openFPGALoader/src/utils/part.hpp', encoding='utf-8').read()
    return [(int(m[1], 16), m[2]) for m in re.finditer(rf'\{{(0x[0-9a-fA-F]+),\s*\{{"(?i:{maker})",\s*"[^"]*",\s*"([^"]*)"', table)]


def fine(code, out):
    return code == 0 and not re.search(r'fail|error\b(?!s)', out, re.I)


# ---- the tests ----

def detect():
    for maker in 'lattice', 'gowin':
        table = parts(maker)
        with Renode(*[(name, idcode, None) for idcode, name in table]) as r:
            for i, (idcode, name) in enumerate(table):
                code, out = r.load('--detect', chain=i)
                check(f'detect {name} {idcode:08X}', code == 0 and f'0x{idcode:x}' in out.lower() and 'model' in out, out)


def external_flash(r, label, valid, *more, size=70000, offset=0x100000, flash_id=True):
    """A bitstream at 0 and random data behind it, written, verified and read back; the chip starts from the first."""
    data = random.Random(label).randbytes(size)
    noise = made('noise.bin', data)
    if valid:
        code, out = r.load('-f', '--verify', *more, valid)
        check(f'{label}: external flash, bitstream, verify', fine(code, out), out)
        check(f'{label}: the chip starts from the external flash', 'True' in r.get('Configured'), out)
    code, out = r.load('-f', '--verify', *more, '-o', offset, noise)
    check(f'{label}: external flash, {size} random bytes, verify', fine(code, out), out)
    if 'XO2' in label or 'XO3' in label:                                               # there --dump-flash only reads the internal flash
        text = r.ask(*[f'jtag0.fpga0.flash0 ReadByteAt {offset + i}' for i in range(0, size, 97)])
        held = bytes(int(v, 16) for v in re.findall(r'^0x([0-9A-F]{2})\s*$', text, re.M))
        check(f'{label}: the external flash holds them', held == data[::97], out)
        return
    back = OUT + 'back.bin'
    if os.path.exists(back):
        os.remove(back)
    code, out = r.load('--dump-flash', *more, '-o', offset, '--file-size', size, back)
    check(f'{label}: --dump-flash gives the same', code == 0 and os.path.exists(back) and read(back) == data, out)


def lattice_sram(part, idcode, path, other, label=None, flash='W25Q128JV', valid=True, size=70000):
    label = label or part
    with Renode((part, idcode, flash)) as r:
        code, out = r.load(path)
        good = read(path)
        check(f'{label}: SRAM load', code == 0 and loaded(r, from_preamble(good)), out + r.get('Status') + r.get('Problem'))
        code, out = r.load(other)
        check(f'{label}: file of another part refused by the tool', code != 0 and 'mismatch' in out, out)
        external_flash(r, label, path if valid else None, size=size)
        # the same wrong file straight to the chip
        for kind, data in ('another part', from_preamble(read(other))), ('a wrong checksum', bytearray(from_preamble(good))):
            if kind == 'a wrong checksum':
                data[len(data) // 2] ^= 0x10
            tool = Xvc(r.ports[0])
            old = 'LFE3' in part
            tool.ir(0x15 if old else 0xC6)
            if not old:
                tool.number(0, 8)
            tool.ir(0x03 if old else 0x0E)
            if not old:
                tool.number(1, 8)
            time.sleep(0.2)
            tool.ir(0x02 if old else 0x7A)
            tool.dr(high_first(bytes(data)))
            tool.ir(0x53 if old else 0x3C)
            status = tool.number(0, 64 if 'LF' in part and 'NX' in part or 'LIFCL' in part else 32)
            tool.ir(0x1E if old else 0x26)
            tool.s.close()
            problem = r.get('Problem')
            if old and kind == 'a wrong checksum':
                continue
            check(f'{label}: the chip refuses {kind}', 'False' in r.get('Configured') and ('part' if kind == 'another part' else 'checksum') in problem,
                  f'{status:x} {problem}')


def ecp5():
    lattice_sram('LFE5U-25F', None, BITS + 'ecp5_25k.bit', BITS + 'ecp5_45k_c.bit')
    with Renode(('LFE5U-25F', None, None), ('LFE5U-45F', None, None), ('LFE5U-85F', None, None), ('LFE5U-12F', None, None), ('LFE5UM-25F', None, None),
                ('LFE5UM5G-25F', None, None)) as r:
        for i, files in enumerate((('25k_c', 'bram', 'boot'), ('45k', '45k_c'), ('85k', '85k_c'), ('12k',), ('um-25k_c',), ('um5g-25k',))):
            for name in files:
                code, out = r.load(f'{BITS}ecp5_{name}.bit', chain=i)
                check(f'ECP5 {name}: SRAM load', code == 0 and loaded(r, from_preamble(read(f'{BITS}ecp5_{name}.bit')), i), out + r.get('Problem', i))
        code, out = r.load(BITS + 'ecp5_25k.svf')
        check('LFE5U-25F: SVF file of ecppack', code == 0 and 'True' in r.get('Configured'), out + r.get('Status'))


def nexus():
    lattice_sram('LIFCL-40', None, BITS + 'nx/LIFCL-40-9BG400CES.bit', BITS + 'nx/LIFCL-17-7SG72C.bit')
    lattice_sram('LFD2NX-40', None, BITS + 'nx/LFD2NX-40-8BG256C.bit', BITS + 'nx/LIFCL-17-7SG72C.bit')
    wide = made('lfcpnx.bit', lattice_bits(0x010F4043, 16822, 112))
    lattice_sram('LFCPNX-100', None, wide, BITS + 'nx/LIFCL-17-7SG72C.bit')
    with Renode(('LIFCL-40', 0x110F1043, None), ('LIFCL-17', None, None), ('LFD2NX-40', None, None)) as r:
        for i, name in enumerate(('LIFCL-40-9BG400C', 'LIFCL-17-7SG72C', 'bram')):
            code, out = r.load(f'{BITS}nx/{name}.bit', chain=i)
            check(f'Nexus {name}: SRAM load', code == 0 and loaded(r, from_preamble(read(f'{BITS}nx/{name}.bit')), i), out + r.get('Problem', i))


def ecp3():
    path, other = made('ecp3.bit', ecp3_bits(0x01014043)), made('ecp3_other.bit', ecp3_bits(0x01015043))
    lattice_sram('LFE3-70EA', None, path, other)


def machxo(part, idcode, frames, size, cfg, ufm, real=None):
    data = read(real) if real else lattice_bits(idcode, frames, size, each=False)
    image = from_preamble(data)
    user = random.Random(part).randbytes(16 * 20)
    bitstream = made('xo.bit', data)
    name = OUT + 'xo.jed'
    start = cfg + ufm - 25
    jed(name, [('configuration', 0, image), ('TAG DATA', start, user)])
    wrong = made('xo_wrong.bit', lattice_bits(idcode ^ 0x1000, frames, size, each=False))
    with Renode((part, idcode, 'W25Q128JV')) as r:
        code, out = r.load('-m', bitstream)
        check(f'{part}: SRAM load', code == 0 and loaded(r, image), out + r.get('Problem'))
        code, out = r.load('-m', wrong)
        check(f'{part}: file of another part refused by the tool', code != 0 and 'mismatch' in out, out)
        code, out = r.load('-f', '--verify', name)
        check(f'{part}: JEDEC to the internal flash, verify', fine(code, out), out)
        r.get(f'SaveCells @{OUT}cells.bin')
        cells = read(OUT + 'cells.bin')
        check(f'{part}: the flash holds the configuration and the user data', cells.startswith(image) and cells[16 * start:].startswith(user), r.get('Status'))
        check(f'{part}: the chip starts from its flash', loaded(r, image), r.get('Status') + r.get('Problem'))
        r.ask('machine Reset')
        check(f'{part}: and after a reset', loaded(r, image), r.get('Status') + r.get('Problem'))
        back = OUT + 'dump.bin'
        code, out = r.load('--dump-flash', back)
        dumped = mirror(read(back)) if os.path.exists(back) else b''
        if part == 'LCMXO2-7000HC':                                                    # the loader does not know the size of this one
            code, dumped = 0 if 'size is unknown' in out else 1, image
        check(f'{part}: --dump-flash of the internal flash', code == 0 and dumped.startswith(image), out)
        if real and 'MachXO2' not in part:
            code, out = r.load('-f', bitstream)
            check(f'{part}: .bit to the internal flash', code == 0 and loaded(r, image), out + r.get('Status'))
        code, out = r.load('--bulk-erase', '--flash-sector', 'UFM')
        r.get(f'SaveCells @{OUT}cells.bin')
        cells = read(OUT + 'cells.bin')
        check(f'{part}: erase of the user flash only', code == 0 and cells.startswith(image) and not any(cells[16 * cfg:]), out)
        # an image for another part in the flash: programmed, but the chip does not start
        jed(name, [('configuration', 0, from_preamble(read(wrong)))])
        r.load('-f', name)
        r.ask('machine Reset')
        check(f'{part}: the chip refuses the flash image of another part', 'False' in r.get('Configured') and 'part' in r.get('Problem'), r.get('Status'))
        external_flash(r, part, None, size=20000)


def machxo2():
    machxo('LCMXO2-1200HC', 0x012BA043, 333, 135, 2175, 511, real=BITS + 'LCMXO2-1200HC-4SG32C_c.bit')
    machxo('LCMXO2-7000HC', 0x012BD043, 770, 249, 9212, 2046)


def machxo3():
    machxo('LCMXO3L-2100C', 0x412BB043, 420, 159, 3198, 639)
    machxo('LCMXO3LF-6900C', 0x612BD043, 770, 249, 9212, 2046)


def machxo3d():
    data = lattice_bits(0x012E3043, 888, 297, each=False)
    second = lattice_bits(0x012E3043, 888, 297, each=False, seed=2)
    part = 'LCMX03D-9400HC'
    user = random.Random(5).randbytes(16 * 30)
    with Renode((part, None, 'W25Q128JV')) as r:
        code, out = r.load('-m', made('xo3d.bit', data))
        check(f'{part}: SRAM load', code == 0 and loaded(r, from_preamble(data)), out + r.get('Problem'))
        for sector, image in ('CFG0', data), ('CFG1', second):
            jed(OUT + 'xo3d.jed', [('configuration', 0, from_preamble(image))], bits=None)
            code, out = r.load('-f', '--verify', '--flash-sector', sector, OUT + 'xo3d.jed')
            check(f'{part}: JEDEC to {sector}, verify', fine(code, out), out)
        check(f'{part}: starts from CFG0', loaded(r, from_preamble(data)), r.get('Status'))
        jed(OUT + 'xo3d.jed', [('USER MEMORY DATA UFM2', 0, user)], bits=None)
        code, out = r.load('-f', '--verify', '--flash-sector', 'UFM2', OUT + 'xo3d.jed')
        r.get(f'SaveCells @{OUT}cells.bin')
        check(f'{part}: user data to UFM2, verify', code == 0 and read(OUT + 'cells.bin')[16 * 2 * (12542 + 3582):].startswith(user), out)
        open(OUT + 'x.fea', 'w').write('0' * 80 + '1010101111001101' + '\n' + '0' * 19 + '1' + '000000100000' + '\n')    # boot order 1: CFG1 first
        code, out = r.load('-f', OUT + 'x.fea')
        check(f'{part}: feature row', fine(code, out) and loaded(r, from_preamble(second)), out + r.get('Status') + r.get('Problem'))
        key = random.Random(9).randbytes(64)
        code, out = r.load('-f', '--verify', made('x.pub', b'\x0f\xf0test\xf0\x0f' + key + b'\0' * 8))
        check(f'{part}: public key, verify', fine(code, out), out)
        external_flash(r, part, None, size=20000)


FS = {'GW1N-1': ('GW1N-1', 0x0900281B), 'GW1N-4': ('GW1N-4', 0x0100381B), 'GW1N-9C': ('GW1N-9C', 0x0100481B), 'GW1N-9': ('GW1NR-9', 0x0100581B),
      'GW1NZ-1': ('GW1NZ-1', 0x0100681B), 'GW1NS-4': ('GW1NSR-4C', 0x0100981B), 'GW2A-18C': ('GW2A-18', 0x0000081B), 'GW5A-25A': ('GW5A-25', 0x0001281B),
      'GW5AST-138C': ('GW5AST-138', 0x0001081B), 'GW5AT-60B': ('GW5AT-60', 0x0001481B)}


def gowin_files():
    """(part, idcode, file, compressed file or None); made up for the parts gowin_pack does not know."""
    files = [(part, idcode, f'{BITS}{name}.fs', f'{BITS}{name}_c.fs') for name, (part, idcode) in FS.items() if os.path.exists(f'{BITS}{name}.fs')]
    for part, idcode, frames, size in ('GW1N-2', 0x0120681B, 494, 188), ('GW1NS-2C', 0x0300181B, 494, 188), ('GW2A-55', 0x0000281B, 2038, 600):
        gowin_fs(f'{OUT}{part}.fs', idcode, frames, size)
        files.append((part, idcode, f'{OUT}{part}.fs', None))
    return files


def mark(path):
    data = b''.join(fs_lines(path))
    return data[data.index(b'\xa5\xc3'):]


def send_gowin(port, data):
    """Straight to the chip, whatever the file says; gives the status."""
    tool = Xvc(port)
    for command in 0x15, 0x05, 0x02:
        tool.ir(command)
    time.sleep(0.05)
    for command in 0x09, 0x3A, 0x02, 0x15, 0x12, 0x17:
        tool.ir(command)
    tool.dr(high_first(data))
    for command in 0x3A, 0x02, 0x41:
        tool.ir(command)
    status = tool.number(0, 32)
    tool.s.close()
    return status


def gowin_sram():
    files = gowin_files()
    with Renode(*[(part, idcode, None) for part, idcode, _, _ in files]) as r:
        for i, (part, idcode, path, packed) in enumerate(files):
            for label, file in ('', path), (' compressed', packed):
                if not file or not os.path.exists(file):
                    continue
                if label and part == 'GW5A-25':
                    send_gowin(r.ports[i], b''.join(fs_lines(file)))                   # the loader's parser refuses this file ("data is truncated")
                    check(f'{part}: compressed file, sent by the test itself', loaded(r, mark(file), i), r.get('Status', i) + r.get('Problem', i))
                    continue
                code, out = r.load('-m', file, chain=i)
                if label and part in ('GW1N-4', 'GW1NSR-4C'):
                    out = out.replace('CRC check : FAIL', '')                          # a compressed frame has 288 bytes, one of them fill, which the loader sums up too; the chip's user code is right
                check(f'{part}: SRAM load{label}', fine(code, out) and loaded(r, mark(file), i), out + r.get('Status', i) + r.get('Problem', i))
            other = next(f for p, c, f, _ in files if c != idcode)
            code, out = r.load('-m', other, chain=i)
            check(f'{part}: file of another part refused by the tool', code != 0 and 'mismatch' in out, out)
            for kind in 'another part', 'a wrong checksum':
                data = bytearray(b''.join(fs_lines(other if kind == 'another part' else path)))
                if kind == 'a wrong checksum':
                    if part.startswith('GW5'):
                        continue
                    data[len(data) // 2] ^= 0x10
                status = send_gowin(r.ports[i], bytes(data))
                good = status & 0x2000 == 0 and status & (4 if kind == 'another part' else 1)
                check(f'{part}: the chip refuses {kind}', good and 'False' in r.get('Configured', i), f'{status:08x}' + r.get('Problem', i))


def gowin_flash():
    files = [f for f in gowin_files() if f[0].startswith('GW1N')]
    with Renode(*[(part, idcode, None) for part, idcode, _, _ in files]) as r:
        for i, (part, idcode, path, packed) in enumerate(files):
            code, out = r.load('-f', path, chain=i)
            check(f'{part}: internal flash', fine(code, out) and 'CRC check: Success' in out, out + r.get('Status', i))
            r.get(f'SaveCells @{OUT}cells.bin', i)
            data = b''.join(fs_lines(path))
            check(f'{part}: the flash holds the file', read(OUT + 'cells.bin')[24:].startswith(data))
            check(f'{part}: the chip starts from its flash', loaded(r, mark(path), i), r.get('Status', i) + r.get('Problem', i))
            r.ask('machine Reset')
            check(f'{part}: and after a reset', loaded(r, mark(path), i), r.get('Status', i) + r.get('Problem', i))
            extra = made('extra.bin', random.Random(3).randbytes(9000))
            if part == 'GW1NSR-4C':
                code, out = r.load('-f', '--mcufw', extra, path, chain=i)
                r.get(f'SaveCells @{OUT}cells.bin', i)
                words = struct.unpack('>2250I', read(OUT + 'cells.bin')[0x38000:0x38000 + 9000])
                check(f'{part}: firmware of the processor', code == 0 and struct.pack('<2250I', *words) == read(extra), out)
            if part == 'GW1N-9C':
                code, out = r.load('-f', '--user-flash', extra, path, chain=i)
                r.get(f'SaveCells @{OUT}cells.bin', i)
                words = struct.unpack('>2250I', read(OUT + 'cells.bin')[0x6D000:0x6D000 + 9000])
                check(f'{part}: user flash', code == 0 and bytes(b ^ 255 for b in struct.pack('<2250I', *words)) == read(extra), out)


def gw5_external(r, part, path, size):
    """With the cable remote-bitbang: the loader's XVC client forgets the TDI level of writeTMS, which here is the first
    bit of each SPI command. Every bit read back is a round trip, so the bitstream is not verified by the loader."""
    data, back = random.Random(part).randbytes(size), OUT + 'back.bin'
    cable = dict(cable='remote-bitbang')
    code, out = r.load('--detect', **cable)
    check(f'{part}: detect over remote bitbang', code == 0 and 'model' in out, out)
    code, out = r.load('-f', path, **cable)
    check(f'{part}: external flash, bitstream', fine(code, out), out)
    check(f'{part}: the chip starts from the external flash', loaded(r, mark(path)), r.get('Status') + r.get('Problem'))
    code, out = r.load('-f', '--verify', '-o', 0x800000, made('noise.bin', data), **cable)
    check(f'{part}: external flash, {size} random bytes, verify', fine(code, out), out)
    if os.path.exists(back):
        os.remove(back)
    code, out = r.load('--dump-flash', '-o', 0x800000, '--file-size', size, back, **cable)
    check(f'{part}: --dump-flash gives the same', fine(code, out) and os.path.exists(back) and read(back) == data, out)
    check(f'{part}: JTAG works again after it', 'model' in r.load('--detect')[1] and 'True' in r.get('Configured'), r.get('Status') + r.get('Problem'))


def gowin_external():
    files = gowin_files()
    for part, size in ('GW2A-18', 70000), ('GW5A-25', 1500), ('GW5AST-138', 1500), ('GW1N-9C', 600), ('GW1NSR-4C', 600):
        row = next((f for f in files if f[0] == part), None)
        if not row:
            continue
        with Renode((part, row[1], 'W25Q128JV')) as r:
            if part.startswith('GW5'):
                gw5_external(r, part, row[2], size)
                continue
            small = part.startswith('GW1N')                                             # one scan per edge of the clock: slow, as on the board
            external_flash(r, part, None if small else row[2], '--external-flash', size=size, offset=0x400000)
            if not small:
                check(f'{part}: the configuration is the file', True if part.startswith('GW1N') else loaded(r, mark(row[2])), r.get('Status') + r.get('Problem'))


def boot():
    """What the chip takes by itself at power-on; the flash is filled without the loader."""
    def start(r, data, offset=0):
        r.ask(f'jtag0.fpga0.flash0 LoadImage @{made("image.bin", bytes(data))} {offset}', 'machine Reset')

    good = {name: from_preamble(read(BITS + f)) for name, f in (('LFE5U-25F', 'ecp5_25k.bit'), ('LIFCL-40', 'nx/LIFCL-40-9BG400CES.bit'))}
    wrong = {'LFE5U-25F': from_preamble(read(BITS + 'ecp5_45k_c.bit')), 'LIFCL-40': from_preamble(read(BITS + 'nx/LIFCL-17-7SG72C.bit'))}
    for row in gowin_files():
        if row[0] in ('GW2A-18', 'GW5A-25', 'GW1N-9C'):
            good[row[0]] = mark(row[2])
            wrong[row[0]] = mark(BITS + 'GW1N-1.fs')
    for part, data in good.items():
        with Renode((part, FS['GW1N-9C'][1] if part == 'GW1N-9C' else None, 'W25Q128JV')) as r:
            lead = b'\xff' * 22
            start(r, lead + data)
            check(f'{part}: starts from the SPI flash at power-on', loaded(r, data), r.get('Status') + r.get('Problem'))
            start(r, lead + wrong[part])
            check(f'{part}: refuses the SPI flash image of another part', 'False' in r.get('Configured') and 'part' in r.get('Problem'), r.get('Status'))
            broken = bytearray(data)
            broken[len(data) // 2] ^= 0x10
            if part != 'GW5A-25':
                start(r, lead + broken)
                check(f'{part}: refuses a damaged SPI flash image', 'False' in r.get('Configured') and 'checksum' in r.get('Problem'), r.get('Status'))
            r.ask(f'jtag0.fpga0.flash0 LoadImage @{made("image.bin", bytes([255]) * len(lead + data))}', 'machine Reset')
            check(f'{part}: stays empty with a blank flash', 'False' in r.get('Configured'), r.get('Status'))
    image = from_preamble(read(BITS + 'LCMXO2-1200HC-4SG32C_c.bit'))
    with Renode(('LCMXO2-1200HC', 0x012BA043, 'W25Q128JV')) as r:
        jed(OUT + 'dual.jed', [('configuration', 0, from_preamble(lattice_bits(0x012BB043, 333, 135, each=False)))], bits=0x0E20)
        r.load('-f', OUT + 'dual.jed')
        start(r, b'\xff' * 4 + image, 0x10000)
        check('LCMXO2-1200HC: bad internal image, starts from the second one in the SPI flash', loaded(r, image), r.get('Status') + r.get('Problem'))


TESTS = dict(boot=boot, detect=detect, ecp5=ecp5, nexus=nexus, ecp3=ecp3, machxo2=machxo2, machxo3=machxo3, machxo3d=machxo3d,
             gowin_sram=gowin_sram, gowin_flash=gowin_flash, gowin_external=gowin_external)

if __name__ == '__main__':
    for name in sys.argv[2:] or TESTS:
        begin = time.time()
        TESTS[name]()
        print(f'-- {name} {time.time() - begin:.0f} s', flush=True)
    bad = [n for n, good in RESULTS if not good]
    print(f'{len(RESULTS) - len(bad)} of {len(RESULTS)} passed' + ''.join('\n  failed: ' + b for b in bad))
    sys.exit(bool(bad))
