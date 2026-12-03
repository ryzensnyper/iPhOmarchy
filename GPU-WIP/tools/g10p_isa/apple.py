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


_MODS = ((10, '.m3'), (15, '.m6'), (16, '.m7'), (17, '.m8'))   # modifier-operand bits


def fmt_operand(meta, v):
    """Text for one slot value, or None (the caller prints hex)."""
    enc, rc = meta.get('enc'), meta.get('rclass')
    if enc in ('value', 'regenc') and rc in ('GPR32', 'GPR16') and v < 256:
        return _reg(v, rc == 'GPR32')
    if enc == 'value' and rc == 'SIR32' and v in _SREG:
        return _SREG[v]
    if enc in ('src', 'custom'):
        # Register sources: type 1 plain, 2 cache ($), 3 discard (^). Only
        # the 'src' encoder (0x1bcbb5578) is known to mean an immediate by
        # type 0; the others also encode a second operand kind there.
        if v & ~(0xFF | 1 << 10 | 3 << 11 | 7 << 15):
            return None
        typ, reg = v >> 11 & 3, v & 0xFF
        mods = ''.join(n for b, n in _MODS if v >> b & 1)
        if typ == 0:
            return f'{reg}' + mods if enc == 'src' else None
        r = _reg(reg, rc == 'GPR32')
        return None if r is None else ('', '', '$', '^')[typ] + r + mods
    return None


def parse_operand(meta, t):
    t = t.strip()
    if t.startswith(('0x', '-')) or t.isdigit():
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
    if enc in ('src', 'custom'):
        v = 0
        for b, n in reversed(_MODS):           # printed in order m6, m7, m8
            if t.endswith(n):
                t, v = t[:-len(n)], v | 1 << b
        if t.isdigit() and enc == 'src':          # immediate, type 0
            return v | int(t)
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
    return f'{e.id} {args}'.strip()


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
