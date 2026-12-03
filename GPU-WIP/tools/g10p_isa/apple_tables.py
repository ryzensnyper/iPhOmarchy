#!/usr/bin/env python3
# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
"""Build a local G10P encoding table from your own copy of Apple's compiler.

iOS 16's libLLVM.dylib (in the dyld shared cache) carries the AGX2 backend,
which encodes G10 to G14 (KB Addenda 10 and 11). This tool reads it as data
(never loads or runs it) and writes, for every opcode valid on G10:

  * its byte size and shortening kind (from the MCInstrDesc table);
  * its base encoding (the InstBits table);
  * where each operand's bits go, recovered by walking llvm-objdump's
    disassembly of getBinaryCodeForInstr symbolically.

The output holds data derived from Apple's binary, so it stays local: it is
written to ~/.cache/g10p-isa/ by default and must never be committed. The
repository only carries this tool. disasm.py and asm.py use the table when it
is there and fall back to .hword when it is not.

The addresses below fit exactly one build of libLLVM.dylib, checked by hash.

Usage: python3 -I apple_tables.py LIBLLVM_DYLIB [--out PATH]
"""
import collections
import hashlib
import json
import os
import re
import struct
import subprocess
import sys

DEFAULT_OUT = os.path.expanduser('~/.cache/g10p-isa/agx2-g10.json')

# iOS 16.7.x (20H392) arm64 libLLVM.dylib, extracted from the dyld cache.
BUILDS = {
    '4a190bc09e12e0259e5d386d308af4ab177a563483f4e00342263e7fcc4b43ec': dict(
        desc=0x1d93f2088, nops=0x2039, instbits=0x1be1b1498,
        gbc=0x1bcab45dc, gbc_end=0x1bcb78000,
        jt=0x1bcbace2c, jbase=0x1bcab4750, jlo=0x106, jn=0x1f33,
        memset=0x1c2d19044, opvalue=0x1bcbb4af8, srcvalue=0x1bcbb5578,
        # MCRegisterInfo (ctor 0x1bcbb5820): descs, names, encodings, classes
        regdesc=0x1be1db24c, regstr=0x1be1d74d8, regenc=0x1be1f3aac, nregs=2559,
        classes=0x1d93f1aa8, classstr=0x1be1ea714, nclasses=47),
}
G10_BIT = 29   # TSFlags: valid on G10 (30 = G11, 31 = G12, 32 = G13, 33 = G14)


class MachO:
    """Virtual address -> bytes for one arm64 Mach-O, read as data."""

    def __init__(self, data):
        self.d = data
        ncmds = struct.unpack_from('<I', data, 16)[0]
        p = 32
        self.segs = []
        for _ in range(ncmds):
            cmd, sz = struct.unpack_from('<II', data, p)
            if cmd == 0x19:   # LC_SEGMENT_64
                vm, vms, fo, fs = struct.unpack_from('<QQQQ', data, p + 24)
                self.segs.append((vm, fo, fs))
            p += sz

    def read(self, va, n):
        for vm, fo, fs in self.segs:
            if vm <= va < vm + fs:
                o = fo + va - vm
                return self.d[o:o + n]
        raise KeyError(hex(va))


# --- symbolic values ---------------------------------------------------------
# A value is ('val', pieces); a piece (slot, kind, src_lo, width, at) says
# "bits src_lo.. of encoder result `slot` sit at bit `at` of this register".

def _val(*pieces):
    return ('val', tuple(pieces))


def _shift(v, s):
    out = []
    for (k, f, lo, w, at) in v[1]:
        at2 = at + s
        if at2 < 0:
            lo, w, at2 = lo - at2, w + at2, 0
        if at2 + w > 64:
            w = 64 - at2
        if w > 0:
            out.append((k, f, lo, w, at2))
    return ('val', tuple(out))


def _mask(v, msk):
    runs, b = [], 0
    while b < 64:
        if msk >> b & 1:
            e = b
            while e < 64 and msk >> e & 1:
                e += 1
            runs.append((b, e))
            b = e
        else:
            b += 1
    out = []
    for (k, f, lo, w, at) in v[1]:
        for (rb, re_) in runs:
            a0, a1 = max(at, rb), min(at + w, re_)
            if a1 > a0:
                out.append((k, f, lo + a0 - at, a1 - a0, a0))
    return ('val', tuple(out))


def _imm(s):
    return int(s.strip().lstrip('#'), 0)


_MEM = re.compile(r'\[(x\d+)(?:, ?#(0x[0-9a-f]+|\d+))?\]$')
_MEM2 = re.compile(r'\[(x\d+), ?(x\d+)(?:, .*)?\]$')


class Walker:
    def __init__(self, dis, cfg):
        self.dis = dis
        self.order = sorted(dis)
        self.next = {a: b for a, b in zip(self.order, self.order[1:])}
        self.cfg = cfg

    def walk(self, start, maxn=6000):
        """Follow one opcode's case. The 96-bit APInts take their > 64-bit
        paths; the other conditionals fall through (logged in issues)."""
        regs = {'x20': ('opapint',), 'x19': ('instapint',), 'x21': ('mci',)}
        mem = {}
        self.meta = {}
        fields, issues = [], collections.Counter()
        cur = fn = None
        ncall = 0
        a, lastcmp = start, None
        for _ in range(maxn):
            if a not in self.dis:
                issues['off-range'] += 1
                break
            mn, ops = self.dis[a]
            o = [x.strip() for x in re.split(r',(?![^\[]*\])', ops)] if ops else []
            wdst = bool(o) and re.match(r'w\d+$', o[0]) is not None
            o = [('x' + x[1:]) if re.match(r'w\d+$', x) else x for x in o]
            lw = {'ldrb': 8, 'ldrh': 16}.get(mn, 32 if wdst else 64)
            if (mn == 'ldp' and o[:2] == ['x29', 'x30']) or mn == 'ret':
                break
            if mn == 'b':
                a = int(o[0], 16)
                continue
            if mn == 'cmp':
                lastcmp = (o[0], o[1])
            elif mn.startswith('b.'):
                c = lastcmp[1] if lastcmp else None
                if (c, mn) in (('#0x40', 'b.hi'), ('#0x41', 'b.hs')):
                    a = int(o[0], 16)
                    continue
                if (c, mn) not in (('#0x40', 'b.ls'), ('#0x41', 'b.lo')):
                    issues['cond %s %s' % (mn, c)] += 1
            elif mn in ('cbz', 'cbnz', 'tbz', 'tbnz'):
                issues[mn] += 1
            elif mn in ('ldr', 'ldrb', 'ldrh', 'ldrsw'):
                self._load(regs, mem, o, lw, cur, fn)
            elif mn in ('str', 'strb', 'strh') and o[0] != 'xzr' and _MEM.match(o[1]) \
                    and regs.get(_MEM.match(o[1]).group(1), ('',))[0] == 'opptr':
                mm = _MEM.match(o[1])
                v = regs.get(o[0])
                if not v or v[0] != 'val':
                    v = _val(('unk', 'unk', 0, 64, 0))
                    issues['op-unk-store'] += 1
                mem[int(mm.group(2), 0) if mm.group(2) else 0] = v
            elif mn == 'add' and len(o) == 3 and regs.get(o[1], ('',))[0] == 'ops' \
                    and o[2].startswith('#'):
                regs[o[0]] = ('opsat', _imm(o[2]))
            elif mn == 'mov' and len(o) == 2 and o[1] in regs:
                regs[o[0]] = regs[o[1]]
            elif mn == 'mov' and len(o) == 2 and o[1].startswith('#'):
                regs[o[0]] = ('const', _imm(o[1]))
            elif mn == 'bl':
                t = int(o[0], 16)
                if t == self.cfg['memset']:
                    if regs.get('x0', ('',))[0] == 'opptr':
                        mem = {0: _val(), 8: _val()}
                    else:
                        mem.pop(8, None)
                else:
                    x1, x2 = regs.get('x1'), regs.get('x2')
                    extra = tuple(regs[r][1] for r in ('x4', 'x5', 'x6')
                                  if regs.get(r, ('',))[0] == 'const')
                    if x1 and x1[0] == 'ops' and x2 and x2[0] == 'const':
                        idx = x2[1]           # custom encoder(MI, OpIdx, ...)
                    elif x1 and x1[0] == 'opsat':
                        idx, extra = x1[1] // 16, ()
                    elif x1 and x1[0] == 'ops':
                        idx, extra = 0, ()
                    else:
                        idx = None
                        issues['bl-no-operand'] += 1
                    ncall += 1
                    cur = (ncall, idx) + ((extra,) if extra else ())
                    fn, mem = t, {}
                for r in list(regs):
                    if r[1:].isdigit() and int(r[1:]) <= 18:
                        regs.pop(r)
            elif mn in ('ubfx', 'lsr', 'lsl', 'and', 'ubfiz') and o[1] in regs \
                    and regs[o[1]][0] == 'val':
                v = regs[o[1]]
                if mn == 'ubfx':
                    v = _mask(_shift(v, -_imm(o[2])), (1 << _imm(o[3])) - 1)
                elif mn == 'ubfiz':
                    v = _shift(_mask(v, (1 << _imm(o[3])) - 1), _imm(o[2]))
                elif not o[2].startswith('#'):
                    issues[mn + '-reg'] += 1
                    v = None
                elif mn == 'lsr':
                    v = _shift(v, -_imm(o[2]))
                elif mn == 'lsl':
                    v = _shift(v, _imm(o[2]))
                else:
                    v = _mask(v, _imm(o[2]))
                if v is None:
                    regs.pop(o[0], None)
                else:
                    regs[o[0]] = v
            elif mn == 'and' and o[1] in regs and regs[o[1]][0] == 'inst':
                regs[o[0]] = regs[o[1]]
            elif mn == 'orr' and len(o) >= 3 and o[1] in regs and o[2] in regs:
                sh = 0
                if len(o) == 4:
                    mm = re.match(r'lsl #(\w+)', o[3])
                    sh = int(mm.group(1), 0) if mm else None
                A, B = regs[o[1]], regs[o[2]]
                if sh is None:
                    issues['orr-shift'] += 1
                    regs.pop(o[0], None)
                elif A[0] == 'inst' and B[0] == 'val':
                    for (k, f, lo, w, at) in _shift(B, sh)[1]:
                        fields.append((_slot(k, f), lo, w, A[1] + at))
                        self.meta[_slot(k, f)] = (f, k[1] if isinstance(k, tuple) else k)
                    regs[o[0]] = A
                elif A[0] == 'val' and B[0] == 'val':
                    regs[o[0]] = ('val', A[1] + _shift(B, sh)[1])
                else:
                    issues['orr-?'] += 1
                    regs.pop(o[0], None)
            elif mn in ('bfi', 'bfxil', 'extr', 'sbfx', 'orr', 'eor', 'neg', 'sub', 'add') \
                    and len(o) > 1 and any(regs.get(x, ('',))[0] == 'val' for x in o[1:]):
                issues[mn] += 1
                regs.pop(o[0], None)
            elif o and o[0] in regs and mn not in ('str', 'stp', 'strb', 'cmp', 'tst'):
                regs.pop(o[0], None)
            a = self.next[a]
        else:
            issues['maxn'] += 1
        return fields, issues

    @staticmethod
    def _load(regs, mem, o, lw, cur, fn):
        d, src = o[0], ','.join(o[1:])
        mm, m2 = _MEM.match(src), _MEM2.match(src)
        base = regs.get(mm.group(1), ('',))[0] if mm else ''
        off = (int(mm.group(2), 0) if mm.group(2) else 0) if mm else 0
        if base == 'mci' and off == 0x10:
            regs[d] = ('ops',)
        elif base == 'opapint' and off == 0:
            regs[d] = ('opptr',)
        elif base == 'instapint' and off == 0:
            regs[d] = ('instptr',)
        elif base == 'opptr':
            if off in mem:
                regs[d] = _mask(mem[off], (1 << lw) - 1)
            elif off % 8 and (off & ~7) in mem:
                regs[d] = _mask(_shift(mem[off & ~7], -8 * (off % 8)), (1 << lw) - 1)
            else:
                regs[d] = _val((cur, fn, 8 * off, lw, 0))
        elif base == 'instptr':
            regs[d] = ('inst', off * 8)
        elif base == 'ops' and off % 16 == 8:          # inline: MCOperand imm/reg
            regs[d] = _val(((off - 8) // 16, 'raw', 0, lw, 0))
        elif m2 and regs.get(m2.group(2), ('',))[0] == 'val' and regs[m2.group(2)][1]:
            regs[d] = _val((regs[m2.group(2)][1][0][0], 'regenc', 0, 8, 0))
        else:
            regs.pop(d, None)


def _opinfo(m, desc, nops, classes):
    """(register class name or None, operand type) per MCInst operand."""
    p = struct.unpack_from('<Q', desc, 0x28)[0] & 0xFFFFFFFFF   # chained fixup
    out = []
    for i in range(nops):
        rc, _flags, typ, _c = struct.unpack('<hBBI', m.read(p + 8 * i, 8))
        out.append((classes[rc] if 0 <= rc < len(classes) else None, typ))
    return out


def _base_class(names):
    """GPR16, GPR32, SIR32 or None for the classes an operand takes."""
    fams = {('SIR32' if n == 'SIR32' else 'GPR32' if n.startswith('GPR32') else
             'GPR16' if n.startswith('GPR16') else None) for n in names if n}
    return fams.pop() if len(fams) == 1 else None


def _slot(k, f):
    """A stable key for one encoder result: call number and operand index for
    a call, operand index and kind for an inlined encoder."""
    if isinstance(k, tuple):
        return 'c%d:o%s' % (k[0], k[1]) + (':' + ','.join(map(str, k[2])) if len(k) > 2 else '')
    return 'i:o%s:%s' % (k, f)


def _names(fields):
    """Display names (o0, o1, o1b, ...) for an encoding's slots."""
    names, used = {}, set()
    for slot, *_ in fields:
        if slot in names:
            continue
        m = re.match(r'(?:c\d+|i):o(\w+)', slot)
        stem = 'o' + m.group(1) if m and m.group(1) != 'None' else 'x'
        n, i = stem, 1
        while n in used:
            n = stem + 'bcdefghijklmnop'[i - 1]
            i += 1
        used.add(n)
        names[slot] = n
    return names


def extract(path):
    data = open(path, 'rb').read()
    sha = hashlib.sha256(data).hexdigest()
    cfg = BUILDS.get(sha)
    if cfg is None:
        sys.exit(f'{path}: unknown build (sha256 {sha}); addresses would be wrong')
    m = MachO(data)

    dis_txt = subprocess.run(
        ['llvm-objdump', '-d', '--no-show-raw-insn',
         f'--start-address={cfg["gbc"]:#x}', f'--stop-address={cfg["gbc_end"]:#x}', path],
        check=True, capture_output=True, text=True, timeout=600).stdout
    dis = {}
    for line in dis_txt.splitlines():
        mm = re.match(r'\s*([0-9a-f]+):\s+(\S+)\s*(.*?)\s*(;.*)?$', re.sub(r' <[^>]*>', '', line))
        if mm:
            dis[int(mm.group(1), 16)] = (mm.group(2), mm.group(3))
    walker = Walker(dis, cfg)

    groups = collections.OrderedDict()
    issues = collections.Counter()
    meta, opinfo = {}, {}
    rd = lambda va, f: struct.unpack(f, m.read(va, struct.calcsize(f)))[0]
    cstr = lambda va: m.read(va, 256).split(b'\0')[0].decode()
    classes = [cstr(cfg['classstr'] + rd(cfg['classes'] + 32 * i + 16, '<I'))
               for i in range(cfg['nclasses'])]
    sregs = {}
    for r in range(cfg['nregs']):
        name = cstr(cfg['regstr'] + rd(cfg['regdesc'] + 24 * r, '<I'))
        if name.startswith('SR_'):
            sregs[rd(cfg['regenc'] + 2 * r, '<H')] = name[3:].lower()
    for op in range(cfg['nops']):
        e = m.read(cfg['desc'] + 64 * op, 64)
        nops, ndefs, size = struct.unpack_from('<HBB', e, 2)
        ts = struct.unpack_from('<Q', e, 0x10)[0]
        if not size or not ts >> G10_BIT & 1:
            continue
        lo, hi = struct.unpack_from('<QI', m.read(cfg['instbits'] + 16 * op, 12))
        bits = lo | hi << 64
        i = op - cfg['jlo']
        if not 0 <= i < cfg['jn']:
            issues['no case'] += 1
            continue
        case = cfg['jbase'] + struct.unpack('<i', m.read(cfg['jt'] + 4 * i, 4))[0]
        fields, iss = walker.walk(case)
        issues.update(iss)
        kind = ts >> 18 & 15
        key = (size, kind, bits, tuple(fields))
        groups.setdefault(key, []).append((op, nops, ndefs))
        meta.setdefault(key, dict(walker.meta))
        opinfo.setdefault(key, []).append(_opinfo(m, e, nops, classes))

    encodings = []
    for key, ops in groups.items():
        size, kind, bits, fields = key
        names = _names(fields)
        info = opinfo[key]
        slots = {}
        for sl, n in names.items():
            f, idx = meta[key].get(sl, (None, None))
            enc = ('src' if f == cfg['srcvalue'] else 'value' if f == cfg['opvalue']
                   else f if isinstance(f, str) else 'custom')
            rcs = sorted({i[idx][0] for i in info if isinstance(idx, int) and idx < len(i)})
            slots[n] = dict(key=sl, enc=enc, operand=idx,
                            rclass=_base_class(rcs), def_=isinstance(idx, int) and idx < ops[0][2])
            if enc == 'custom':
                slots[n]['fn'] = '%#x' % f        # the encoder, for its modifier bits
        encodings.append(dict(
            id='a%d' % ops[0][0], size=size, kind=kind, base='%x' % bits,
            ops=[o for o, _, _ in ops], nops=ops[0][1], ndefs=ops[0][2],
            fields=[[names[s], lo, w, dst] for s, lo, w, dst in fields],
            slots=slots))
    return dict(source=dict(file=os.path.basename(path), sha256=sha), sregs=sregs,
                note='Derived from Apple binary data: local use only, never commit.',
                issues=dict(issues), encodings=encodings)


def main():
    args = sys.argv[1:]
    out = DEFAULT_OUT
    if '--out' in args:
        i = args.index('--out')
        out = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1:
        sys.exit(__doc__)
    t = extract(args[0])
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'w') as f:
        json.dump(t, f)
    n = sum(len(e['ops']) for e in t['encodings'])
    print(f'{n} G10 opcodes, {len(t["encodings"])} encodings -> {out}')


if __name__ == '__main__':
    main()
