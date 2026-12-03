#!/usr/bin/env python3
# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
"""Learn G10P instruction lengths per opcode class from a corpus.

No forced starts and no applegpu: the walk is disasm.py's (one length per
unit), and the objective counts evidence the walk does not assume (see
score.py):

  + W_STOP  for every function-ending 0x0108 the walk lands on
  + W_END   for every object whose walk ends exactly at its last byte
  + 1       for every non-zero branch whose target is a start
  - 1       for every non-zero branch whose target is not
  - W_UNIT  for every unit (against over-splitting)

A class is the first halfword's low seven bits plus bit 15 (the AGX "long"
bit position): 256 classes.  Device-proven forms are fixed (FIXED below);
every other class gets a length from LENGTHS by coordinate ascent, starting
from lengths.py's model.

Usage: solve.py [--split] [--passes N] [--out FILE.json] [--emit lengths_table.py]
                [--init FILE.json] CORPUS_DIR...

--split trains on every other object and reports the rest as held out.   (python3 -I)
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lengths  # noqa: E402
import retile   # noqa: E402

W_STOP, W_END = 4, 4
# Cost per unit.  Without it the objective rewards over-splitting: cutting a
# 6-byte form into three 2-byte units keeps every later boundary, so all-2 is
# a perfect score.  The cost picks the longest length that keeps alignment.
W_UNIT = 0.002
LENGTHS = (2, 4, 6, 8, 10, 12)
BRANCHES = set(lengths.BRANCH)


def cls(w):
    return (w & 0x7f) | ((w >> 8) & 0x80)


def special(words, p):
    """Device-proven lengths that do not follow the class.  None = use the
    class table."""
    w = words[p]
    if w in (0x0108, 0x0088, 0x0008):
        return 2                                   # stops, filler
    if (w & 0x807f) == 0x0062:
        return 4                                   # get_sr
    if (w & 0x00ff) == 0x0038:
        return 2                                   # wait
    if (w & 0x80ff) == 0x00d2:
        return 6                                   # mov imm32
    if (w & 0x007f) in (0x05, 0x45):               # load / store
        w2 = words[p + 2] if p + 2 < len(words) else 0
        return 8 if w2 & 0x8000 else None          # short form: learn it
    return None


class Corpus:
    def __init__(self, objs):
        self.objs = []
        for name, blob in objs:
            words = list(struct.unpack('<%dH' % (len(blob) // 2), blob))
            stops = [i for i, w in enumerate(words)
                     if w == 0x0108 and (i + 1 == len(words) or words[i + 1] == 0x0008)]
            spec = [special(words, p) for p in range(len(words))]
            clsv = [cls(w) for w in words]
            self.objs.append((name, words, stops, spec, clsv))

    def walk(self, table, o):
        name, words, stops, spec, clsv = o
        n = len(words)
        starts = bytearray(n + 1)
        p = 0
        units = 0
        while p < n:
            starts[p] = 1
            units += 1
            ln = spec[p]
            if ln is None:
                ln = table[clsv[p]]
            p += ln >> 1
        return starts, p == n, units

    def score(self, table, detail=False):
        tot = {'stops': 0, 'stops_hit': 0, 'ends': 0, 'objects': 0,
               'bh': 0, 'bm': 0, 'units': 0}
        for o in self.objs:
            name, words, stops, spec, clsv = o
            starts, exact, units = self.walk(table, o)
            tot['units'] += units
            tot['objects'] += 1
            tot['ends'] += exact
            tot['stops'] += len(stops)
            tot['stops_hit'] += sum(starts[i] for i in stops)
            n = len(words)
            for p in range(n - 1):
                if starts[p] and words[p] in BRANCHES:
                    off = words[p + 1]
                    if off == 0:
                        continue
                    if off & 0x8000:
                        off -= 0x10000
                    t = p + (off >> 1)
                    if off & 1 == 0 and 0 <= t < n and starts[t]:
                        tot['bh'] += 1
                    else:
                        tot['bm'] += 1
        obj = (W_STOP * tot['stops_hit'] + W_END * tot['ends'] + tot['bh'] - tot['bm']
               - W_UNIT * tot['units'])
        return (obj, tot) if detail else obj


def initial_table():
    """lengths.py's hand rules only: never the generated table, which was
    fitted on the whole corpus and would leak into a --split test."""
    saved, lengths.CLASS_LENGTH = lengths.CLASS_LENGTH, {}
    try:
        return _initial_table()
    finally:
        lengths.CLASS_LENGTH = saved


def _initial_table():
    t = []
    for c in range(256):
        w0 = (c & 0x7f) | ((c & 0x80) << 8)
        t.append(lengths.length_of_raw(w0))
    return t


def describe(tot):
    return (f"stops {tot['stops_hit']}/{tot['stops']}  ends {tot['ends']}/{tot['objects']}  "
            f"branches {tot['bh']}/{tot['bh'] + tot['bm']}  units {tot['units']}")


def main():
    args = sys.argv[1:]
    passes, out, split, emit, init = 3, None, False, None, None
    while args and args[0].startswith('--'):
        if args[0] == '--split':
            split = True
            args = args[1:]
            continue
        if args[0] == '--passes':
            passes = int(args[1])
        elif args[0] == '--init':
            init = args[1]
        elif args[0] == '--emit':
            emit = args[1]
        elif args[0] == '--out':
            out = args[1]
        args = args[2:]
    objs = []
    for d in args:
        objs += retile.load_corpus(d)
    T = None
    if split:
        # Hold out every other object: train on the even ones, report the
        # odd ones after every pass.
        T = Corpus(objs[1::2])
        objs = objs[0::2]
    C = Corpus(objs)

    # Classes that ever start a unit under some framing: every class that
    # occurs as a word at all, minus those always handled by special().
    seen = set()
    for _, words, _, spec, clsv in C.objs:
        for p, c in enumerate(clsv):
            if spec[p] is None:
                seen.add(c)
    table = initial_table()
    if init:
        with open(init) as f:
            table = json.load(f)['table']
    best, tot = C.score(table, True)
    print(f'start   {best:9.1f}  {describe(tot)}', flush=True)
    for it in range(passes):
        changed = 0
        for c in sorted(seen):
            cur = table[c]
            for ln in LENGTHS:
                if ln == cur:
                    continue
                table[c] = ln
                s = C.score(table)
                if s > best:
                    best, cur, changed = s, ln, changed + 1
            table[c] = cur
        best, tot = C.score(table, True)
        print(f'pass {it + 1}  {best:9.1f}  {describe(tot)}  ({changed} changes)', flush=True)
        if out:
            with open(out, 'w') as f:
                json.dump({'table': table, 'score': tot, 'pass': it + 1}, f, indent=1)
        if T is not None:
            print(f'   held out:  {describe(T.score(table, True)[1])}', flush=True)
        if not changed:
            break
    init = initial_table()
    diff = {f'0x{(c & 0x7f) | ((c & 0x80) << 8):04x}': table[c]
            for c in sorted(seen) if table[c] != init[c]}
    print('changed classes (low7 | bit15):', diff)
    if out:
        with open(out, 'w') as f:
            json.dump({'table': table, 'changed': diff, 'score': tot}, f, indent=1)
    if emit:
        write_module(emit, table, seen, tot)


def write_module(path, table, seen, tot):
    """Write the learned table as lengths_table.py (plain data, reviewable)."""
    lines = [
        '# Copyright 2026 the iPhOmarchy GPU tooling authors',
        '# SPDX-License-Identifier: MIT',
        '#',
        '# GENERATED by solve.py: instruction length in bytes per opcode class,',
        '# class = (halfword0 & 0x7f) | (halfword0 bit 15) << 7.  Evidence level:',
        '# corpus-solved (no forced starts; objective = function-ending stops,',
        '# exact object ends and non-zero branch targets, see solve.py).',
        f"# Fit: {describe(tot)}.",
        '# Classes absent from the corpus are None.',
        '',
        'CLASS_LENGTH = {',
    ]
    for c in range(256):
        if c in seen:
            w = (c & 0x7f) | ((c & 0x80) << 8)
            lines.append(f'    0x{w:04x}: {table[c]},')
    lines += ['}', '']
    with open(path, 'w') as f:
        f.write('\n'.join(lines))


if __name__ == '__main__':
    main()
