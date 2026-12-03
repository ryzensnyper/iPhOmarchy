# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
"""Optional G10P encodings from a local table built by apple_tables.py.

When the table is present, a unit the XML does not describe is printed as
its Apple encoding and operand values, e.g.

    a2145 o0=0x802, o1=0x0, o2=0x1

and asm.py turns that back into the same bytes. Names (a<opcode>) are the
AGX2 opcode numbers of that libLLVM build; operand slots (o<index>) are its
MCInst operand indices. Without the table everything falls back to .hword.

The table path is $G10P_APPLE_TABLES, else ~/.cache/g10p-isa/agx2-g10.json.
"""
import collections
import json
import os

PATH = os.environ.get('G10P_APPLE_TABLES',
                      os.path.expanduser('~/.cache/g10p-isa/agx2-g10.json'))

# Shortening per kind (KB Addendum 10): (bytes dropped, byte holding the
# length bit, counted from the start), applied in order while the dropped
# bytes are zero.
_PLAN = {1: lambda s: [(2, s - 3)], 2: lambda s: [(2, 7), (2, 5)],
         4: lambda s: [(4, 3)]}


_SREG = {}       # hardware number -> name, from the table


def _reg(v, size32):
    """Half-register index -> rN (32-bit, even) or rNl / rNh (16-bit)."""
    if size32:
        return f'r{v >> 1}' if v % 2 == 0 else None
    return f'r{v >> 1}{"lh"[v & 1]}'


def _parse_reg(t):
    import re
    m = re.fullmatch(r'r(\d+)([lh]?)', t)
    if not m or int(m.group(1)) > 127:
        return None
    n = int(m.group(1)) * 2 + (m.group(2) == 'h')
    return n, m.group(2) == ''


# Modifier-operand bits; bit 10 = sign-extend a 16-bit source (round 5).
_MODS = ((10, '.sx'), (15, '.m6'), (16, '.m7'), (17, '.m8'))

# Custom source encoders (KB Addendum 13): value bit -> modifier-operand bit.
# 0x1bcbb4e00 (16-bit) / 4f04 (32-bit) / 5218: bit 8 = m2, bit 9 = m1.
# 0x1bcbb4ff0: bits 8-10 = m29-m31.
# Device-proven (round 7): modifier bit 1 = neg, bit 2 = abs.
_CMODS = {
    '0x1bcbb4e00': ((8, '.abs'), (9, '.neg')),
    '0x1bcbb4f04': ((8, '.abs'), (9, '.neg')),
    '0x1bcbb5218': ((8, '.abs'), (9, '.neg')),
    '0x1bcbb4ff0': ((8, '.m29'), (9, '.m30'), (10, '.m31')),
}
# 0x1bcbb4ff0 slots: type 0 = 8-bit float immediate (round 7, G13 format).
_FIMM = {'0x1bcbb4ff0'}


def _fimm(n):
    sign = -1.0 if n & 0x80 else 1.0
    e, m = (n >> 4) & 7, n & 0xF
    return sign * (m / 64.0 if e == 0 else (0x10 | m) * 2.0 ** (e - 7))


_FIMM_TEXT = {n: repr(_fimm(n)) + 'f' for n in range(256)}
_FIMM_VAL = {t: n for n, t in _FIMM_TEXT.items()}

# Uniform-only encoders: a 9-bit uniform index (G13 type 01xx), nothing else.
_UNIFORM = {'0x1bcbb4bbc', '0x1bcbb4d4c'}


def _mods(meta):
    return _MODS if meta.get('enc') == 'src' else _CMODS.get(meta.get('fn'), ())


# Device-proven meanings (probe rounds 1-9, 2026-12-04, KB Addenda 14-20).
# Printed as a trailing comment only; the a<N> text stays the source of truth.
PROVEN = {
    'a934': 'fadd.sat a, b', 'a1135': 'ffma.sat a, b, c',
    'a264': 'bitop b & ~a', 'a267': 'bitop b & ~imm',
    'a2084': 'iadd a, b', 'a2080': 'iadd imm, a', 'a2083': 'iadd a, 0',
    'a2345': 'imul a, b', 'a2346': 'imad a, b, c', 'a2342': 'imad a, imm, b',
    'a579': 'popcount',
    'a714': 'extr (b:a) >> imm', 'a706': 'extr (a:0) >> b', 'a7662': 'extr (a:0) >> imm',
    'a705': 'extr (a:0) >> imm', 'a703': 'extr (imm:0) >> a',
    'a1789': 'fcmpsel.{c} a, b ? c : d', 'a3408': 'icmpsel.{c} a, b ? c : d',
    'a1788': 'fcmpsel.{c}?', 'a1790': 'fcmpsel.{c}?',
    'a814': 'fadd16', 'a906': 'fmul16', 'a846': 'ffma16',
    'a2311': 'if_icmp.{c:o2} a, b (r0 = exec counter)',
    'a2274': 'else_icmp.{c:o2} a, imm', 'a628': 'pop_exec',
    'a573': 'jmp_exec_none (offset from this instruction)',
    'a2094': 'iadd a16, b16', 'a2086': 'iadd a, b16', 'a2092': 'iadd a16, b',
    'a1645': 'fmul', 'a1627': 'fmul.sat', 'a1189': 'ffma',
    'a1745': 'rcp', 'a1746': 'rcp (f16 source)', 'a1769': 'rsqrt',
    'a1501': 'log2', 'a1087': 'exp2', 'a962': 'f32 -> f16 (fadd -0.0?)',
    'a921': 'fcmpsel16.{c} a, b ? c : d', 'a2174': 'iadd16', 'a313': 'and16 a, imm',
    'a953': 'fadd (a, b16)', 'a1657': 'fmul (a16, b) -> 16', 'a1226': 'ffma (a16, b, c16) -> 16',
    'a1806': 'fcmpsel.{c} (16-bit compare) a, b ? c : d', 'a3965': 'mov16 imm',
    'a7992': 'shr16 / extr16 (0:a) >> imm', 'a826': 'else_fcmp.{c:o2} a, b',
    'a3401': 'icmpsel (cond?)', 'a3402': 'icmpsel (cond?)', 'a3403': 'icmpsel (cond?)',
    'a3404': 'icmpsel (cond?)', 'a3405': 'icmpsel (cond?)', 'a3406': 'icmpsel (cond?)',
    'a3407': 'icmpsel (cond?)',
}


def fmt_operand(meta, v):
    """Text for one slot value, or None (the caller prints hex)."""
    enc, rc = meta.get('enc'), meta.get('rclass')
    if enc in ('value', 'regenc') and rc in ('GPR32', 'GPR16') and v < 256:
        return _reg(v, rc == 'GPR32')
    if enc == 'value' and rc == 'SIR32' and v in _SREG:
        return _SREG[v]
    if enc == 'custom' and meta.get('fn') in _UNIFORM:
        return f'u{v}' if v < 512 else None
    if enc in ('src', 'custom'):
        # Register sources: type 1 plain, 2 cache ($), 3 discard (^). Only
        # the 'src' encoder (0x1bcbb5578) is known to mean an immediate by
        # type 0; in the custom ones G10 drops type bit 13, so a uniform
        # (types 4-7) is not told apart from 0-3 by the value alone.
        mods = _mods(meta)
        mb = 0
        for b, _ in mods:
            mb |= 1 << b
        if enc == 'custom' and meta.get('fn') not in _CMODS:
            mb = 0
        if v & ~(0xFF | mb | 3 << 11):
            return None
        typ, reg = v >> 11 & 3, v & 0xFF
        mods = ''.join(n for b, n in mods if v >> b & 1)
        if typ == 0 and meta.get('fn') in _FIMM:
            return _FIMM_TEXT[reg] + mods
        if typ == 0:
            return f'{reg}' + mods if enc == 'src' else None
        r = _reg(reg, rc == 'GPR32')
        return None if r is None else ('', '', '$', '^')[typ] + r + mods
    return None


def parse_operand(meta, t):
    t = t.strip()
    base = t
    for _, n in reversed(_mods(meta)):
        if base.endswith(n):
            base = base[:-len(n)]
    fimm = meta.get('fn') in _FIMM and base in _FIMM_VAL     # float immediate, below
    if not fimm and (t.startswith(('0x', '-')) or t.isdigit()):
        return int(t, 0)
    enc, rc = meta.get('enc'), meta.get('rclass')
    if enc in ('value', 'regenc') and rc in ('GPR32', 'GPR16'):
        r = _parse_reg(t)
        if r and r[1] == (rc == 'GPR32'):
            return r[0]
    if enc == 'value' and rc == 'SIR32':
        for k, n in _SREG.items():
            if n == t:
                return k
    if enc == 'custom' and meta.get('fn') in _UNIFORM and t[:1] == 'u' and t[1:].isdigit():
        return int(t[1:])
    if enc in ('src', 'custom'):
        v = 0
        for b, n in reversed(_mods(meta)):     # printed in bit order
            if t.endswith(n):
                t, v = t[:-len(n)], v | 1 << b
        if t.isdigit() and enc == 'src':          # immediate, type 0
            return v | int(t)
        if t in _FIMM_VAL and meta.get('fn') in _FIMM:
            return v | _FIMM_VAL[t]
        typ = {'$': 2, '^': 3}.get(t[:1], 1)
        r = _parse_reg(t[1:] if typ > 1 else t)
        if r and r[1] == (rc == 'GPR32'):
            return v | typ << 11 | r[0]
    raise ValueError(f'cannot parse operand {t!r}')


class Encoding:
    def __init__(self, d):
        self.id = d['id']
        self.meta = d.get('slots', {})
        # A reg-or-immediate source has no register class: give it the
        # instruction's width (its destination's class, else a source's).
        cl = [m.get('rclass') for m in sorted(self.meta.values(), key=lambda m: not m.get('def_'))
              if m.get('rclass') in ('GPR16', 'GPR32')]
        if cl:
            for m in self.meta.values():
                if m.get('enc') == 'src' and not m.get('rclass'):
                    m['rclass'] = cl[0]
        self.size = d['size']
        self.kind = d['kind']
        self.fields = [tuple(f) for f in d['fields']]
        self.slots = list(dict.fromkeys(f[0] for f in self.fields))
        self.plan = _PLAN.get(self.kind, lambda s: [])(self.size)
        lb = 0
        for _, byte in self.plan:
            lb |= 0x80 << (8 * byte)
        self.lenbits = lb
        self.base = int(d['base'], 16) & ~lb
        fm = 0
        for _, lo, w, dst in self.fields:
            fm |= ((1 << w) - 1) << dst
        self.known = self.base | fm | lb
        lens, s = [self.size], self.size
        for drop, _ in self.plan:
            s -= drop
            lens.append(s)
        self.lengths = set(lens)
        self.pop = bin(self.base).count('1')

    def decode(self, word):
        vals = collections.OrderedDict((s, 0) for s in self.slots)
        for s, lo, w, dst in self.fields:
            vals[s] |= ((word >> dst) & ((1 << w) - 1)) << lo
        return vals

    def encode(self, vals):
        w = self.base | self.lenbits
        for s, lo, wd, dst in self.fields:
            w |= ((vals.get(s, 0) >> lo) & ((1 << wd) - 1)) << dst
        b = bytearray(w.to_bytes(16, 'little')[:self.size])
        for drop, byte in self.plan:
            if any(b[len(b) - drop:]):
                break
            b = b[:len(b) - drop]
            b[byte] &= 0x7F
        return bytes(b)


_table = None


def table():
    """{low 5 bits: [Encoding, ...]} and {id: Encoding}, or None."""
    global _table
    if _table is None:
        try:
            with open(PATH) as f:
                d = json.load(f)
        except (OSError, ValueError):
            _table = False
            return None
        _SREG.update({int(k): v for k, v in d.get('sregs', {}).items()})
        encs = [Encoding(e) for e in d['encodings']]
        by = collections.defaultdict(list)
        for e in encs:
            by[e.base & 0x1F].append(e)
        for v in by.values():
            v.sort(key=lambda e: -e.pop)
        _table = (by, {e.id: e for e in encs})
    return _table or None


def match(b):
    """The most specific encoding that explains every set bit of `b` (one
    whole instruction), or None."""
    t = table()
    if not t:
        return None
    ln = len(b)
    word = int.from_bytes(b, 'little')
    for e in t[0].get(word & 0x1F, ()):
        if ln not in e.lengths or e.base >> (8 * ln) or e.base & ~word:
            continue
        if word & ~e.known:
            continue
        return e
    return None


def text(b):
    e = match(b)
    if e is None:
        return None
    word = int.from_bytes(b, 'little')
    vals = e.decode(word)
    if e.encode(vals) != bytes(b):
        return None
    parts = []
    for k, v in vals.items():
        m = e.meta.get(k, {}) if isinstance(e.meta.get(k), dict) else {}
        t = fmt_operand(m, v)
        try:
            ok = t is not None and parse_operand(m, t) == v
        except ValueError:
            ok = False
        parts.append(f'{k}={t if ok else hex(v)}')
    args = ', '.join(parts)
    t = f'{e.id} {args}'.strip()
    if e.id not in PROVEN:
        return t
    name = PROVEN[e.id]
    for tag, slot in (('{c}', 'ounk'), ('{c:o2}', 'o2')):   # condition (rounds 3-4, G13 codes)
        if tag in name:
            conds = _FCOND if 'fcmp' in name else _ICOND
            name = name.replace(tag, conds.get(vals.get(slot, 0), 'c%d' % vals.get(slot, 0)))
    return t + f'    # {name}'


_ICOND = {0: 'eq', 1: 'ult', 2: 'ugt', 4: 'seq', 5: 'slt', 6: 'sgt'}
_FCOND = {0: 'eq', 1: 'lt', 2: 'gt', 3: 'ltn', 4: 'ne', 5: 'ge', 6: 'le', 7: 'gtn'}


def assemble(mnemonic, args):
    """Bytes for `a<N> oK=V, ...`, or None if `mnemonic` is not one of ours."""
    t = table()
    if not t or mnemonic not in t[1]:
        return None
    e = t[1][mnemonic]
    vals = {}
    for a in args:
        if not a.strip():
            continue
        k, _, v = a.partition('=')
        if k.strip() not in e.slots:
            raise ValueError(f'{mnemonic}: no operand slot {k.strip()!r}')
        m = e.meta.get(k.strip(), {})
        vals[k.strip()] = parse_operand(m if isinstance(m, dict) else {}, v)
    return e.encode(vals)
