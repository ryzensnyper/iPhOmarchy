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


class Encoding:
    def __init__(self, d):
        self.id = d['id']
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
    args = ', '.join(f'{k}={v:#x}' for k, v in vals.items())
    return f'{e.id} {args}'.strip()


def assemble(mnemonic, args):
    """Bytes for `a<N> oK=V, ...`, or None if `mnemonic` is not one of ours."""
    t = table()
    if not t or mnemonic not in t[1]:
        return None
    e = t[1][mnemonic]
    vals = {}
    for a in args:
        k, _, v = a.partition('=')
        if k.strip() not in e.slots:
            raise ValueError(f'{mnemonic}: no operand slot {k.strip()!r}')
        vals[k.strip()] = int(v, 0)
    return e.encode(vals)
