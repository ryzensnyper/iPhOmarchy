#!/usr/bin/env python3
# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
"""Score a G10P length model against a corpus, without forced starts.

retile.py frames with "forced starts": every 0xc000/0xc020/0xc010 word is
taken as a branch and the unit before it is cut short.  That is circular:
a device-proven load's third halfword is 0xc000 whenever its high fields are
zero (bits 46/47 set, byte 5 = 0xc0), and a store's is 0xd000.  So this
scorer walks the way disasm.py does (one length per unit, no truncation) and
counts only evidence the walk did not assume:

  stops      0x0108 words that the walk lands on, out of all 0x0108 words
             at the end of a function (followed by 0x0008 filler or EOF)
  ends       objects whose walk ends exactly at the last byte
  branches   for branch words the walk lands on with a non-zero offset,
             how many targets are also instruction starts

Usage: score.py [--model NAME] CORPUS_DIR...     (python3 -I)
"""
import collections
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lengths  # noqa: E402
import retile   # noqa: E402  (corpus loader only)


def walk(words, length_of):
    starts = []
    p = 0
    n = len(words)
    while p < n:
        starts.append(p)
        ln = length_of(words, p)
        p += max(1, ln // 2)
    return starts, p == n


def score(objs, length_of):
    tot = collections.Counter()
    for name, blob in objs:
        words = list(struct.unpack('<%dH' % (len(blob) // 2), blob))
        starts, exact = walk(words, length_of)
        s = set(starts)
        tot['objects'] += 1
        tot['ends'] += exact
        for i, w in enumerate(words):
            if w == 0x0108 and (i + 1 == len(words) or words[i + 1] == 0x0008):
                tot['stops'] += 1
                tot['stops_hit'] += i in s
        for p in starts:
            w = words[p]
            if w in lengths.BRANCH and p + 1 < len(words):
                off = words[p + 1]
                if off & 0x8000:
                    off -= 0x10000
                if off == 0:
                    continue
                tot['branches'] += 1
                if off % 2 == 0 and (p + off // 2) in s:
                    tot['branch_hits'] += 1
    return tot


def fmt(t):
    def pct(a, b):
        return f'{t[a]}/{t[b]} ({100.0 * t[a] / max(1, t[b]):.1f} %)'
    return (f'ends {pct("ends", "objects")}  stops {pct("stops_hit", "stops")}  '
            f'branches {pct("branch_hits", "branches")}')


# --- candidate models ------------------------------------------------------
def base(words, p):
    return lengths.length_of(words, p)


def stvar(words, p):
    """Varying output family: low 6 bits 0x01 (bit 6 no_var, bit 7 final),
    4 bytes, like G13's st_var/no_var (opcode 0x11/0x51, size 4)."""
    if (words[p] & 0x3f) == 0x01:
        return 4
    return lengths.length_of(words, p)


MODELS = {'base': base, 'stvar': stvar}


def main():
    args = sys.argv[1:]
    names = list(MODELS)
    if args and args[0] == '--model':
        names = args[1].split(',')
        args = args[2:]
    objs = []
    for d in args:
        objs += retile.load_corpus(d)
    print(f'{len(objs)} objects')
    for n in names:
        print(f'{n:8s} {fmt(score(objs, MODELS[n]))}')


if __name__ == '__main__':
    main()
