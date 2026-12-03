#!/usr/bin/env python3
# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
#
# Disassemble a raw G10P code blob with G10P.xml, reassemble the text, and
# report whether the bytes are identical. This is the corpus regression test
# once the corpus is available.

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import asm
import disasm


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    show = '--text' in sys.argv or '-t' in sys.argv
    if len(args) != 1:
        print('usage: roundtrip.py FILE [--text]', file=sys.stderr)
        sys.exit(2)

    blob = open(args[0], 'rb').read()
    lines, errors = disasm.disassemble(blob)

    if show:
        for off, length, text in lines:
            print(f'{off:8x}: {blob[off:off + length].hex():<20} {text}')

    text = '\n'.join(line[2] for line in lines)
    rebuilt = asm.assemble(text)

    unknown = sum(1 for _, _, t in lines if t.startswith('.hword'))
    bad = [i for i, (a, b) in enumerate(zip(blob, rebuilt)) if a != b]

    print(f'{args[0]}: {len(blob)} bytes, {len(lines)} units, '
          f'{unknown} unknown halfwords')
    if errors:
        print(f'unexpected set bits at offsets: '
              f'{", ".join(hex(o) for o, _ in errors)}')
    if rebuilt == blob:
        print('round-trip: byte-exact')
        return 0

    print(f'round-trip: MISMATCH at {len(bad)} byte(s), first {bad[:8]}')
    return 1


if __name__ == '__main__':
    sys.exit(main())
