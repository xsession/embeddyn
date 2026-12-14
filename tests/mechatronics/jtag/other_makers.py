"""Altera, Efinix, Anlogic, GateMate and Xilinx CPLD/PROM parts of Renode's Parts.Jtag against the real openFPGALoader.

    python other_makers.py WORK_FOLDER [name ...]        (RENODE_BIN and OPENFPGALOADER set); test_jtag_families.py runs it.

The bridge files of the tool (OPENFPGALOADER_SOJ_DIR) are the real bitstreams; where none exists the files here are made up in
the layout the tool reads. The tool may crash: XVC_client::writeTDI copies from a null pointer when a driver gives no data
(1.1.11; Altera, Efinix, XC9500XL, XCF). Such a case ends with exit code 77, "skipped". gatemate_counter.bit is our own design.
"""
import gzip, os, random, re, socket, struct, subprocess, sys, time, traceback
R = os.environ['RENODE_BIN']
HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.abspath(sys.argv[1])
LOADER = os.environ['OPENFPGALOADER']
BRIDGES = os.environ.get('OPENFPGALOADER_SOJ_DIR', '')
TREES = (os.path.dirname(R), os.path.join(HERE, '../../../externals/renode'))          # the part table of the Renode that runs
PARTS = next((p for p in (t + '/src/Infrastructure/src/Emulator/Peripherals/Peripherals/Parts/Jtag/JtagParts.cs' for t in TREES) if os.path.isfile(p)), '')
OUT = WORK + '/out'; os.makedirs(OUT, exist_ok=True)
LOG = WORK + '/renode.log'
RESULTS = []


class Skip(Exception):
    pass


class Board:
    """One Renode with one chain; devices: (part, flash or None, idcode or 0)."""
    def __init__(self, *devices, extra=''):
        repl = 'jtag: Parts.Jtag.JtagChain @ sysbus\n'
        for i, (part, flash, idcode) in enumerate(devices):
            repl += f'\nd{i}: Parts.Jtag.JtagDevice @ jtag {i}\n    part: "{part}"\n' + (f'    idcode: 0x{idcode:08X}\n' if idcode else '')
            if flash: repl += f'\nf{i}: Parts.SerialNorFlash @ d{i}\n    part: "{flash}"\n'
        open(WORK + '/t.repl', 'w').write(repl + extra)
        self.p = subprocess.Popen([R, '--disable-gui', '--plain', '--console'], stdin=subprocess.PIPE, stdout=open(LOG, 'w'), stderr=subprocess.STDOUT, text=True)
        for c in ['mach create', f'machine LoadPlatformDescription @{WORK}/t.repl', 'jtag Listen 0', 'echo "PORT"', 'jtag Port', 'start']: self.p.stdin.write(c + '\n')
        self.p.stdin.flush()
        for _ in range(900):
            t = open(LOG).read(); m = None if 'Could not compile' in t else re.search(r'PORT\s*\n(?:[^\n]*\n)*?(0x[0-9A-Fa-f]+)\s*\n', t)
            if m: self.port = int(m[1], 16); return
            if 'There was an error' in t or 'Could not compile' in t or 'rror E' in t: break
            time.sleep(0.1)
        self.p.kill(); raise RuntimeError('Renode: ' + open(LOG).read()[-2500:])
    def __enter__(self): return self
    def __exit__(self, *_):
        try: self.p.stdin.write('quit\n'); self.p.stdin.flush(); self.p.wait(20)
        except Exception: self.p.kill()
    def load(self, *args, timeout=600):
        t = time.time()
        r = subprocess.run([LOADER, '-c', 'xvc-client', '--ip', '127.0.0.1', '--port', str(self.port), *map(str, args)], capture_output=True, timeout=timeout, env=os.environ)
        out = re.sub(r'(?m)^[^\n]*\r', '', (r.stdout + r.stderr).decode('latin1'))
        print('  $', ' '.join(str(a).replace(OUT, 'out') for a in args), '->', r.returncode, f'{time.time() - t:.1f}s', flush=True)
        if r.returncode < 0: raise Skip(f'this openFPGALoader crashes (signal {-r.returncode}): ' + ' '.join(map(str, args)))
        self.out = out; self.code = r.returncode
        return out
    def ask(self, *commands):
        n = len(open(LOG).read()); tag = f'DONE{n}'
        for c in commands: self.p.stdin.write(c + '\n')
        self.p.stdin.write(f'echo "{tag}"\n'); self.p.stdin.flush()
        for _ in range(600):
            t = open(LOG).read()[n:]
            if re.search('(?<!")' + tag, t): return re.sub(r'\n\s*\n', '\n', re.sub(r'echo "DONE.*|DONE\d+', '', t)).strip()
            time.sleep(0.05)
        raise RuntimeError('no answer')
    def status(self, i=0): return self.ask(f'jtag.d{i} Configured', f'jtag.d{i} Status', f'jtag.d{i} Problem', f'jtag.d{i} Bridge')
    def configuration(self, i=0): return self.file(f'jtag.d{i} SaveConfiguration')
    def cells(self, i=0): return self.file(f'jtag.d{i} SaveCells')
    def file(self, command):
        f = f'{OUT}/got.bin'
        if os.path.exists(f): os.remove(f)
        self.ask(f'{command} @{f}'); return open(f, 'rb').read()


def check(name, good, detail=''):
    RESULTS.append((name, bool(good))); print('  PASS' if good else '  FAIL', name, '' if good else str(detail)[-700:], flush=True)
def rnd(n, seed=1): return random.Random(seed).randbytes(n)
def put(name, data):
    open(f'{OUT}/{name}', 'wb').write(data); return f'{OUT}/{name}'
def bridge(name):
    if not os.path.isfile(f'{BRIDGES}/{name}.gz'): raise Skip('needs the bridge files: OPENFPGALOADER_SOJ_DIR')
    return put(name, gzip.open(f'{BRIDGES}/{name}.gz').read())
REV = bytes(int(f'{i:08b}'[::-1], 2) for i in range(256))
def parts(*makers):
    for m in re.finditer(r'JtagPart\((0x\w+), "([^"]+)", "([^"]+)", \d+, "([^"]+)"', open(PARTS).read()):
        if any((m[2] + '/' + m[3]).startswith(x) for x in makers): yield int(m[1], 16), m[2], m[3], m[4]


def external(b, label, part, size=200000):
    """Erase, write, verify and read back the SPI flash."""
    data = rnd(size); f = put('r.bin', data)
    out = b.load(*part, '-f', '--verify', f); check(f'{label}: external flash write and verify', b.code == 0 and 'Fail' not in out and 'FAIL' not in out and 'rror' not in out, out)
    d = f'{OUT}/d.bin'; os.path.exists(d) and os.remove(d)
    out = b.load(*part, '--dump-flash', '--file-size', size, d)
    check(f'{label}: external flash read back', os.path.exists(d) and open(d, 'rb').read() == data, out)


def t_detect():
    """Every part of these families answers --detect; eight devices at a time, each told by its name in the output."""
    todo = list(parts('altera', 'efinix', 'anlogic', 'colognechip', 'xilinx/xc9500xl', 'xilinx/xc2c', 'xilinx/xcf'))
    for at in range(0, len(todo), 8):
        some = todo[at:at + 8]
        with Board(*((p[3], None, p[0]) for p in some)) as b:
            b.load('--detect')
            got = [int(x, 16) for x in re.findall(r'idcode +(0x[0-9a-f]+)\s', b.out)]
            if 'cortex' in b.out: check('detect: the SoC parts show their processors', got.count(0x4BA00477) == sum('oc' in p[2].lower() for p in some), b.out)
            for p in some: check(f'detect {p[1]} {p[2]} {p[3]} 0x{p[0]:08X}', p[0] in got, b.out)
            check(f'detect: the order of chain {at // 8}', [g for g in got if g != 0x4BA00477] == [p[0] for p in some], got)


def altera(part, device, flash, name, other):
    f = bridge(f'spiOverJtag_{name}.rbf'); data = open(f, 'rb').read()
    with Board((device, flash, 0)) as b:
        b.load(f); s = b.status(); check(f'{device}: SRAM load', b.code == 0 and 'True' in s and 'spiOverJtag' in s and b.configuration() == data, s)
        bad = bytearray(data); bad[len(data) // 2] ^= 0x10
        if not name.startswith('5'):
            b.load(put('bad.rbf', bytes(bad))); s = b.status(); check(f'{device}: a wrong frame checksum is refused', 'False' in s and 'checksum of the frame' in s, s)
        bad = bytearray(data); bad[0x90 if name.startswith('5') else 0x30] ^= 1
        b.load(put('bad.rbf', bytes(bad))); s = b.status(); check(f'{device}: a wrong header checksum is refused', 'False' in s and 'checksum of the header' in s, s)
        b.load(bridge(f'spiOverJtag_{other}.rbf')); s = b.status(); check(f'{device}: a file for another part is refused', 'False' in s and 'another part' in s, s)
        external(b, device, ('--fpga-part', part))
        b.load('--fpga-part', part, '-f', f); s = b.status()
        end = len(data.rstrip(b'\xff')); check(f'{device}: configures itself from the flash after the reset', b.code == 0 and 'True' in s and b.configuration() == data[:end], s + b.out)
def t_cyclone4(): altera('ep4ce2217', 'EP4CE22F17C6N', 'EPCS64', 'ep4ce2217', 'ep4ce622')
def t_cyclone10(): altera('10cl025256', '10CL025YU256', 'W25Q128', '10cl025256', 'ep4ce11523')
def t_cyclone5(): altera('5ce223', '5CEBA2F23C8', 'W25Q128', '5ce223', '5ce523')
def t_cyclone5_a5(): altera('5ce523', '5CEFA5F23I7', 'MT25QL256', '5ce523', '5ce223')
def t_stratix5(): altera('5sgsd5', '5SGSD5', 'MT25QU512', '5sgsd5', '5ce523')
def t_altera_plain():
    """Parts without a bridge: a made-up file, as there is none to check."""
    data = b'\xff' * 64 + b'\x6a' * 4 + rnd(100000)          # behind the processor's bypass bit the preamble shows where the bytes begin
    for device in ('EP2C5', '10AX115', '10AS066', '5CSEBA6', 'EP4CGX150'):
        f = put('x.rbf', data)
        if device == '5CSEBA6': f = put('x.rbf', open(bridge('spiOverJtag_5ce223.rbf'), 'rb').read())
        with Board((device, None, 0)) as b:
            b.load(f); s = b.status(); check(f'{device}: SRAM load', b.code == 0 and 'True' in s and b.configuration() == open(f, 'rb').read(), s)
def t_agilex():
    data = rnd(4096 * 40)
    for device in ('A3CY100', 'A3CZ135', 'A5EC008B'):
        with Board((device, None, 0)) as b:
            out = b.load(put('x.rbf', data)); s = b.status(); check(f'{device}: SRAM load', b.code == 0 and 'rror' not in out and 'True' in s and b.configuration() == data, out + s)


def pof(ufm, cfm, icb):
    """A .pof with the sections the loader reads (laid out from pofParser.cpp, no Quartus here)."""
    body = b'\0' * 12 + ufm + cfm + icb
    offs = [(0, 'UFM', len(ufm)), (len(ufm), 'CFM0', len(cfm)), (len(ufm) + len(cfm), 'ICB', len(icb))]
    table = b'\0' * 12 + ';'.join(f'{chr(65 + i)}{n} {o:08X} {l * 8:08X}' for i, (o, n, l) in enumerate(offs)).encode()
    out = b'POF\0' + b'\0' * 8
    for flag, d in ((0x02, b'10M08SAE144\0'), (0x11, body), (0x1a, table), (0x08, b'\0\0')): out += flag.to_bytes(2, 'little') + len(d).to_bytes(4, 'little') + d
    return out
def max10(device, dsm, ufm, cfm):
    icb = bytearray(b'\xff' * dsm * 4); icb[0:8] = bytes.fromhex('0123456789abcdef')
    U, C = rnd(ufm * 4 * 2), b'\xff' * 4096 + rnd(sum(cfm) * 4 - 4096, 2)
    f = put('x.pof', pof(U, C, bytes(icb)))
    with Board((device, None, 0)) as b:
        out = b.load('-f', '--verify', f, timeout=1500); s = b.status()
        check(f'{device}: internal flash write (pof) and verify', b.code == 0 and 'FAIL' not in out.upper().replace('FAIL_PIN', '') and 'Error@' not in out and 'KO' not in out, out)
        check(f'{device}: starts from the internal flash', 'True' in s and b.configuration() == C, s)
        cells = b.cells(); check(f'{device}: the cells are what the file has', cells[dsm * 4:] == U + C and cells[:8] == bytes(icb[:8]), cells[:64].hex())
        d = f'{OUT}/d.bin'; os.path.exists(d) and os.remove(d); out = b.load('--dump-flash', d, timeout=1500)
        check(f'{device}: internal flash read back', os.path.exists(d) and open(d, 'rb').read() == U + C, out)
        u = rnd(8000, 5); out = b.load('-f', '--verify', '--flash-sector', 'UFM1', put('u.bin', u)); cells = b.cells(); s = b.status()
        want = b''.join(u.translate(REV)[i:i + 4][::-1] for i in range(0, len(u), 4))
        check(f'{device}: one user flash sector written, the design stays', cells[dsm * 4:dsm * 4 + 8000] == want and cells[(dsm + ufm) * 4:] == (U + C)[ufm * 4:] and 'True' in s and 'Error@' not in out, out + s)
        b.load('-f', '--flash-sector', 'CFM2', put('u.bin', u)); cells = b.cells(); check(f'{device}: the sector CFM2', cells[(dsm + 2 * ufm) * 4:][:8000] == want, b.out)
def t_max10(): max10('10M08SAE144C8G', 512, 4096, (20992, 14848, 35840))
def t_max10_16(): max10('10M16SAU169', 1024, 4096, (38912, 28672, 67584))
def t_max10_25(): max10('10M25SAE144', 1024, 4096, (53248, 40960, 94208))


def svf(b, label, lines):
    out = b.load(put('x.svf', ('\n'.join(lines) + '\n').encode())); return out
def t_max2():
    """MAX II: an SVF in the order Quartus writes them, with made-up words."""
    words = [int.from_bytes(rnd(64)[i:i + 2], 'little') for i in range(0, 64, 2)]
    rev13 = lambda a: int(f'{a:013b}'[::-1], 2)
    lines = ['TRST ABSENT;', 'ENDDR IDLE;', 'ENDIR IRPAUSE;', 'STATE IDLE;', 'SIR 10 TDI (2CC);', 'RUNTEST IDLE 100 TCK ENDSTATE IDLE;']
    for a in (0x1100, 0x1000, 0): lines += ['SIR 10 TDI (203);', f'SDR 13 TDI ({rev13(a):04X});', 'SIR 10 TDI (2F2);', 'RUNTEST 100 TCK;']
    for base in (0, 0x1000):
        lines += ['SIR 10 TDI (203);', f'SDR 13 TDI ({rev13(base):04X});', 'SIR 10 TDI (2F4);']
        for w in words: lines += [f'SDR 16 TDI ({w:04X});', 'RUNTEST 20 TCK;']
        lines += ['SIR 10 TDI (203);', f'SDR 13 TDI ({rev13(base):04X});', 'SIR 10 TDI (205);']
        for w in words: lines += [f'SDR 16 TDI (FFFF) TDO ({w:04X}) MASK (FFFF);']
    with Board(('EPM240T100C5N', None, 0)) as b:
        svf(b, 'EPM240', lines + ['SIR 10 TDI (201);', 'RUNTEST 100 TCK;', 'SIR 10 TDI (3FF);', 'RUNTEST 100 TCK;']); s = b.status(); c = b.cells()
        want = b''.join(w.to_bytes(2, 'little') for w in words)
        check('EPM240: erase, program, verify by SVF, then starts', b.code == 0 and 'True' in s and c[:64] == want and c[0x2000:0x2040] == want, b.out + s)


def hexfile(name, data): return put(name, '\n'.join(f'{x:02X}' for x in data).encode() + b'\n')
def efinix(part, device, flash, name, other):
    f = bridge(f'spiOverJtag_efinix_{name}.bit'); data = bytes(int(x, 16) for x in open(f).read().split())
    with Board((device, flash, 0)) as b:
        b.load(f); s = b.status(); check(f'{device}: SRAM load', b.code == 0 and 'True' in s and 'spiOverJtag' in s and b.configuration() == data, s)
        b.load(bridge(f'spiOverJtag_efinix_{other}.bit')); s = b.status(); check(f'{device}: a file for another part is refused', 'False' in s and 'another part' in s, s)
        active = data[:256].replace(b'Mode: passive\n', b'Mode: active\n')
        active = active + b'\n' * (256 - len(active)) + data[256:]
        b.load('--fpga-part', part, '-f', '--verify', hexfile('x.hex', active)); check(f'{device}: external flash write and verify', b.code == 0 and 'FAIL' not in b.out.upper(), b.out)
        d = f'{OUT}/d.bin'; os.path.exists(d) and os.remove(d); b.load('--fpga-part', part, '--dump-flash', '--file-size', len(active), d)
        check(f'{device}: external flash read back', os.path.exists(d) and open(d, 'rb').read() == active, b.out)
        b.ask('jtag.d0 Reset'); s = b.status(); check(f'{device}: configures itself from the flash', 'True' in s and b.configuration() == active.rstrip(b'\xff'), s)
        out = b.load('--fpga-part', 'other', '-f', hexfile('x.hex', active)); check(f'{device}: the loader refuses a file for another part', b.code != 0 and 'mismatch' in out, out)
def t_trion(): efinix('t8f81', 'T8F81', 'W25Q80BV', 't8f81', 't13f256')
def t_trion13(): efinix('t13f256', 'T13F256', 'W25Q128', 't13f256', 't120f324')
def t_trion120(): efinix('t120f324', 'T120F324', 'W25Q128', 't120f324', 't8f81')
def t_titanium(): efinix('ti60f225', 'Ti60F225', 'W25Q64', 'ti60f225', 'ti180j484')
def t_titanium180(): efinix('ti180j484', 'Ti180J484', 'MT25QU256', 'ti180j484', 'ti375n484')


def anlogic_bit(idcode, blocks):
    """The frame anlogicBitParser.cpp reads: '#' lines, an empty line, blocks with a length in bits. The contents are made up."""
    sync = b'\0' * 8; head = b'\xff' * 16 + b'\xcc\x55\xaa\x33' + b'\xf0\x00\x00\x06' + idcode.to_bytes(4, 'big') + b'\0\0'
    out = b'# Bitstream of embeddyn test\n# Part: x\n\n'
    for x in (sync, head, *blocks): out += (len(x) * 8).to_bytes(2, 'big') + x
    return out, sync + head + b''.join(blocks)
def t_anlogic():
    for device, idcode, flash in (('EG4S20BG256', 0x0A014C35, 'W25Q32'), ('EG4D20EG176', 0x04014C35, 'W25Q32'), ('EF2M45', 0x00004C37, 'W25Q32')):
        f, data = anlogic_bit(idcode, [rnd(700, i) for i in range(60)]); wrong, _ = anlogic_bit(0x00004C37 if idcode != 0x4C37 else 0x0A014C35, [rnd(700)])
        with Board((device, flash, 0)) as b:
            b.load(put('a.bit', f)); s = b.status(); check(f'{device}: SRAM load', b.code == 0 and 'True' in s and b.configuration() == data, s)
            b.load(put('w.bit', wrong)); s = b.status(); check(f'{device}: a file for another part is refused', 'False' in s and 'another part' in s, s)
            out = b.load('-f', '--verify', put('a.bit', f)); check(f'{device}: external flash write and verify', b.code == 0 and 'rror' not in out and 'FAIL' not in out, out)
            d = f'{OUT}/d.bin'; os.path.exists(d) and os.remove(d); out = b.load('--dump-flash', '--file-size', len(data), d)
            check(f'{device}: external flash read back', os.path.exists(d) and open(d, 'rb').read() == data, out)
            b.load('--reset'); s = b.status(); check(f'{device}: configures itself from the flash', 'True' in s and b.configuration() == data.rstrip(b'\xff'), s)


def t_gatemate():
    data = open(HERE + '/gatemate_counter.bit', 'rb').read()
    with Board(('GM1Ax', 'MX25R6435F', 0)) as b:
        b.load(HERE + '/gatemate_counter.bit'); s = b.status(); check('GM1A1: SRAM load', b.code == 0 and 'True' in s and b.configuration() == data, s)
        cfg = put('b.cfg', '\n'.join(f'{x:02x} // {i}' for i, x in enumerate(data)).encode() + b'\n')
        b.load(cfg); s = b.status(); check('GM1A1: SRAM load of a .cfg', b.code == 0 and 'True' in s and b.configuration() == data, s)
        bad = bytearray(data); bad[1000] ^= 1; b.load(put('bad.bit', bytes(bad))); s = b.status(); check('GM1A1: a wrong checksum is refused', 'False' in s and 'checksum' in s, s)
        external(b, 'GM1A1', ())
        b.load('-f', '--verify', HERE + '/gatemate_counter.bit'); b.ask('jtag.d0 Reset'); s = b.status(); check('GM1A1: configures itself from the flash', 'True' in s and b.configuration() == data, s)
        b.load('--bulk-erase'); check('GM1A1: bulk erase', re.search(r'0x0*FF\b', b.ask('jtag.d0.f0 ReadByteAt 0')), b.ask('jtag.d0.f0 ReadByteAt 0'))


def jed(rows, width, header):
    """A .jed with one L field of `width` groups of 8 fuses per row, as ISE writes them for the XC9500XL."""
    groups = [[f'{x:08b}'[::-1] for x in r] for r in rows]; n = sum(len(g) * 8 for g in groups)
    out, at = f'{header}\n\x02*\nQF{n}*\nF0*\nG0*\n', 0
    for g in groups: out += f'L{at:07d} ' + ' '.join(g) + '*\n'; at += 8 * len(g)
    total = sum(int(x[::-1], 2) for g in groups for x in g) & 0xFFFF
    return (out + f'C{total:04X}*\n\x030000\n').encode()
def t_xc95():
    for device, width in (('XC9536XL', 2), ('XC9572XL-VQ64', 4), ('XC95144XL', 8), ('XC95288XL', 16)):
        data = rnd(1620 * width); rows = [data[i:i + width] for i in range(0, len(data), width)]
        f = put('x.jed', jed(rows, width, 'made up'))
        with Board((device, None, 0)) as b:
            out = b.load('-f', '--verify', f, timeout=1800); s = b.status()
            check(f'{device}: erase, program and verify', b.code == 0 and 'FAIL' not in out.upper() and 'RROR' not in out.upper() and b.cells() == data, out)
            check(f'{device}: runs afterwards', 'True' in s and b.configuration() == data, s)
            d = f'{OUT}/d.bin'; os.path.exists(d) and os.remove(d); b.load('--dump-flash', '--dump-format', 'bin', d); check(f'{device}: read back', os.path.exists(d) and open(d, 'rb').read() == data, b.out)
            other = put('y.jed', jed([bytes(width)] * 1619 + [b'\xa5' * width], width, 'made up')); b.load('-f', '--verify', other, timeout=1800)
            check(f'{device}: erased before the next program', b.cells() == bytes(width) * 1619 + b'\xa5' * width, b.out)


def xc2c_read(port, columns, rows):
    s = socket.create_connection(('127.0.0.1', port)); size = {50: 6, 162: 8}.get(rows, 7)
    def scan(tms, tdi):
        n = (len(tms) + 7) // 8; s.sendall(b'shift:' + struct.pack('<I', len(tms)) + b''.join(sum(x << i for i, x in enumerate(v)).to_bytes(n, 'little') for v in (tms, tdi)))
        r = b''
        while len(r) < n: r += s.recv(1 << 16)
        return [int.from_bytes(r, 'little') >> i & 1 for i in range(len(tms))]
    def ir(x): scan([1, 1, 0, 0] + [0] * 7 + [1, 1, 0], [0] * 4 + [x >> i & 1 for i in range(8)] + [0, 0])
    def dr(bits): return scan([1, 0, 0] + [0] * (len(bits) - 1) + [1, 1, 0], [0] * 3 + bits + [0, 0])[3:3 + len(bits)]
    def address(r): return [(r ^ r >> 1) >> i & 1 for i in range(size - 1, -1, -1)]
    scan([1] * 5 + [0], [0] * 6); ir(0xE4); ir(0xEE); dr(address(0)); got = []
    for r in range(rows): got += dr([0] * columns + address((r + 1) % (1 << size)))[:columns]
    ir(0xC0); s.close(); return got


def t_xc2c():
    """The loader needs ISE's map of the fuses (xbr/data/xc2c64.map): a made-up one, fuse n at bit n. Needs a loader built with
    -DISE_PATH=<folder>, and that folder, which is filled here, in XC2C_ISE_PATH."""
    ise = os.environ.get('XC2C_ISE_PATH')
    if not ise: raise Skip('needs a loader built with ISE_PATH, and XC2C_ISE_PATH')
    for device, idcode, name, columns, rows in (('XC2C64A', 0x06E5E093, 'xc2c64', 274, 98), ('XC2C32A', 0x06E1C093, 'xc2c32', 260, 50)):
        os.makedirs(ise + '/ISE_DS/ISE/xbr/data', exist_ok=True)
        with open(f'{ise}/ISE_DS/ISE/xbr/data/{name}.map', 'w') as m:
            for c in range(columns): m.write('\t'.join(str(r * columns + c) for r in range(rows)) + '\n')
        n = columns * rows; bits = ''.join(random.Random(3).choice('01') for _ in range(n)); total = sum(int(bits[i:i + 8].ljust(8, '0')[::-1], 2) for i in range(0, n, 8)) & 0xFFFF
        rest = ''.join(f'L{i:06d} {bits[i:i + columns]}*\n' for i in range(0, n, columns))
        # the loader takes fuses of one L field in groups of eight characters; a field's length is a row
        f = put('x.jed', f'made up\n\x02*\nQF{n}*\nF0*\n{rest}C{total:04X}*\n\x030000\n'.encode())
        with Board((device, None, idcode)) as b:
            out = b.load('-f', f, timeout=900); s = b.status(); c = b.cells(); w = (columns + 7) // 8
            got = ''.join(''.join(f'{x:08b}'[::-1] for x in c[r * w:r * w + w])[:columns][::-1] for r in range(rows))
            check(f'{device}: erase and program, runs afterwards', b.code == 0 and got == bits and 'True' in s, out + s)
            # The loader's --verify cannot work for these parts (shiftIR(DISABLE, TEST_LOGIC_RESET) passes the state as the length 0 and
            # the tool loses the state of the port; the comparison lacks '& 1'; the blank check wants FF in a last byte that is not
            # full), so the rows are read here in the order of its xc2c_flow_read.
            read = xc2c_read(b.port, columns, rows); check(f'{device}: read back (own client)', read == [x >> i & 1 for r in range(rows) for x, i in ((c[r * w + i // 8], i % 8) for i in range(columns))])


def t_xcf():
    for device, size in (('XCF01S', 1 << 17), ('XCF02S', 1 << 18), ('XCF04S', 1 << 19)):
        data = rnd(size // 3 + 77); f = put('x.bin', data)
        with Board((device, None, 0)) as b:
            out = b.load('-f', '--verify', f, timeout=1800); s = b.status()
            check(f'{device}: erase, program and verify', b.code == 0 and 'FAIL' not in out.upper() and 'RROR' not in out.upper() and b.cells() == data.ljust(size, b'\xff'), out)
            check(f'{device}: sends the data afterwards', 'True' in s and b.configuration() == data.rstrip(b'\xff'), s)
            d = f'{OUT}/d.bin'; os.path.exists(d) and os.remove(d); b.load('--dump-flash', '--dump-format', 'bin', d, timeout=1800)
            check(f'{device}: read back', os.path.exists(d) and open(d, 'rb').read().translate(REV) == data.ljust(size, b'\xff'), b.out)
def t_xcfp():
    for device, size, length in (('XCF08P', 1 << 20, 200000), ('XCF16P', 2 << 20, (1 << 20) + 5000), ('XCF32P', 4 << 20, 100000)):
        data = rnd(length); f = put('x.bin', data)
        with Board((device, None, 0)) as b:
            out = b.load('-f', '--verify', f, timeout=1800); s = b.status()
            check(f'{device}: erase, program and verify', b.code == 0 and 'FAIL' not in out.upper() and 'RROR' not in out.upper() and b.cells() == data.ljust(size, b'\xff'), out)
            check(f'{device}: sends the data afterwards', 'True' in s and b.configuration() == data.rstrip(b'\xff'), s)
            if device == 'XCF08P':
                d = f'{OUT}/d.bin'; os.path.exists(d) and os.remove(d); b.load('--dump-flash', '--dump-format', 'bin', d, timeout=1800)
                check(f'{device}: read back', os.path.exists(d) and open(d, 'rb').read().translate(REV) == data.ljust(size, b'\xff'), b.out)


def t_bpi():
    part = ('-b', 'ypcb003381p1')
    with Board(('xc7k480tffg1156', None, 0), extra='\nbpi: Parts.Jtag.BpiFlash @ sysbus 0x10000000\n    fpga: d0\n') as b:
        data = rnd(600001); f = put('r.bin', data); out = b.load(*part, '-f', f, timeout=1800); check('xc7k480t: parallel flash detected and written', b.code == 0 and '88b0' in out.lower() and 'Verification passed' in out and 'rror' not in out, out)
        d = f'{OUT}/d.bin'; os.path.exists(d) and os.remove(d); out = b.load(*part, '--dump-flash', '--file-size', 60000, d, timeout=1800); check('xc7k480t: parallel flash read back', os.path.exists(d) and open(d, 'rb').read() == data[:60000], out)
        b.ask('jtag.d0 Reset'); s = b.status(); check('xc7k480t: stays empty with other data in the flash', 'False' in s, s)
        raw = open(bridge('bpiOverJtag_xc7k480tffg1156.bit'), 'rb').read(); raw = raw[raw.index(b'\xff' * 32):]
        b.load(*part, '-f', put('r.bin', raw), timeout=1800); b.ask('jtag.d0 Reset'); s = b.status(); check('xc7k480t: configures itself from the parallel flash', 'True' in s and b.configuration()[:100000] in raw, s + b.out)


def t_chain():
    """Two chips in one chain: either one can be loaded past the other."""
    a, c = bridge('spiOverJtag_ep4ce2217.rbf'), bridge('spiOverJtag_5ce223.rbf')
    with Board(('EP4CE22', None, 0), ('5CEBA2F23', None, 0)) as b:
        for i, f in enumerate((a, c)):
            b.load('--index-chain', i, f); s = b.status(i); check(f'chain of two: load of device {i}', b.code == 0 and 'True' in s and b.configuration(i) == open(f, 'rb').read(), s)
    gm = HERE + '/gatemate_counter.bit'
    with Board(('GM1Ax', None, 0), ('EP4CE22', None, 0), ('GM1Ax', None, 0)) as b:
        for i in (0, 2): b.load('--index-chain', i, gm); s = b.status(i); check(f'chain of three: load of the GateMate at {i}', b.code == 0 and 'True' in s, s)


TESTS = dict(detect=t_detect, cyclone4=t_cyclone4, cyclone10=t_cyclone10, cyclone5=t_cyclone5, cyclone5_a5=t_cyclone5_a5,
             stratix5=t_stratix5, altera_plain=t_altera_plain, agilex=t_agilex, max10=t_max10, max10_16=t_max10_16,
             max10_25=t_max10_25, max2=t_max2, trion=t_trion, trion13=t_trion13, trion120=t_trion120,
             titanium=t_titanium, titanium180=t_titanium180, anlogic=t_anlogic, gatemate=t_gatemate, xc95=t_xc95,
             xc2c=t_xc2c, xcf=t_xcf, xcfp=t_xcfp, bpi=t_bpi, chain=t_chain)

if __name__ == '__main__':
    skipped = ''
    for name in sys.argv[2:] or TESTS:
        print('==', name, flush=True)
        try: TESTS[name]()
        except Skip as why: skipped = str(why); print('SKIPPED', name, why)
        except Exception: check(name, False, traceback.format_exc())
    bad = [n for n, g in RESULTS if not g]
    print(f'{len(RESULTS) - len(bad)} of {len(RESULTS)} passed'); [print('FAILED', n) for n in bad]; sys.exit(1 if bad else 77 if skipped else 0)
