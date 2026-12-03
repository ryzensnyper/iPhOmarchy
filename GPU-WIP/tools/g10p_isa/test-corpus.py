#!/usr/bin/env python3
# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
#
# Corpus regression test.  Given a directory of raw G10P code blobs (*.bin)
# or iOS Mach-O GPU objects (*.g10p-o), check that:
#
#   1. the length model tiles every object from word 0 to the end;
#   2. disassemble -> assemble is byte-exact;
#   3. the walk reports no unexpected set bits.
#
# Apple code is local scratch only: point this at your own directory, nothing
# is written or uploaded.
#
# Usage: test-corpus.py CORPUS_DIR

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import asm
import disasm
import retile


def main():
    if len(sys.argv) != 2:
        print('usage: test-corpus.py CORPUS_DIR', file=sys.stderr)
        sys.exit(2)

    objs = retile.load_corpus(sys.argv[1])
    if not objs:
        print(f'{sys.argv[1]}: no *.bin or *.g10p-o objects', file=sys.stderr)
        sys.exit(2)

    bad_tile = 0
    bad_roundtrip = 0
    bad_bits = 0
    total = known = table = raw = 0

    for name, blob in objs:
        words = list(int.from_bytes(blob[i:i + 2], 'little')
                     for i in range(0, len(blob), 2))
        seq = retile.frame(words)
        if sum(ln for _, ln in seq) != len(blob):
            print(f'{name}: does not tile ({len(blob)} bytes)')
            bad_tile += 1
            continue

        lines, errors = disasm.disassemble(blob)
        rebuilt = asm.assemble('\n'.join(text for _, _, text in lines))
        if rebuilt != blob:
            first = next((i for i, (a, b) in enumerate(zip(blob, rebuilt))
                          if a != b), None)
            print(f'{name}: round-trip differs at byte {first}')
            bad_roundtrip += 1

        if errors:
            print(f'{name}: unexpected set bits at '
                  f'{", ".join(hex(o) for o, _ in errors[:4])}')
            bad_bits += 1

        total += len(blob)
        for _, ln, text in lines:
            if text.startswith('.hword'):
                raw += ln
            elif text.split(' ', 1)[0][1:].isdigit() and text[0] == 'a':
                table += ln
            else:
                known += ln

    print(f'{len(objs)} objects, {total} bytes: '
          f'XML forms {100.0 * known / total:.1f}%, '
          f'Apple table {100.0 * table / total:.1f}%, '
          f'.hword {100.0 * raw / total:.1f}%')

    if bad_tile or bad_roundtrip or bad_bits:
        print(f'Fail: {bad_tile} untiled, {bad_roundtrip} round-trip, '
              f'{bad_bits} unexpected bits')
        sys.exit(1)
    print('Pass.')


if __name__ == '__main__':
    main()
