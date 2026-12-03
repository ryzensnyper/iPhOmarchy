#!/usr/bin/env python3
# Copyright 2025 Valve Corporation
# SPDX-License-Identifier: MIT
#
# Mesa-style test runner: each line of the cases file is
#     <hex bytes> <expected text>
# The decoder must produce exactly that text, and a length equal to the byte
# count. With -u the file is rewritten from the current decoder output.

import sys
import os
import textwrap
import binascii

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from disasm import decode_one

if len(sys.argv) < 2:
    print('usage: test-disasm.py CASES [-u]', file=sys.stderr)
    sys.exit(2)

errors = False
new_cases = []

for case in open(sys.argv[1]).read().strip().split('\n'):
    if not case.strip():
        continue
    first = case.split(' ')[0]
    ref = case[len(first):].strip()

    lst = [int(x, 16) for x in textwrap.wrap(first, 2)]

    # Make sure upper bits do not matter.
    padded = lst + [0xCA, 0xFE, 0xBA, 0xBE] * 16
    raw = sum([x << (8 * i) for i, x in enumerate(padded)])

    length, asm, bad = decode_one(raw)

    error = False
    error |= (length != len(lst))
    if bad:
        print(f'{first}: unexpected set bits {bad}')
        error = True

    actual = f'{binascii.hexlify(bytes(lst)).decode():<20} {asm}\n'
    new_cases.append(actual)
    error |= (actual[:-1] != case)

    if error:
        print('expected:', case)
        print('actual:  ', actual[:-1])

    errors |= error

if len(sys.argv) >= 3:
    assert sys.argv[2] in ['-u', '--update']
    open(sys.argv[1], 'w').write(''.join(new_cases))

if errors:
    print('Fail.')
    sys.exit(1)
else:
    print('Pass.')
