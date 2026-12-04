#!/usr/bin/env python3
# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
#
# Byte-exact tests for the two kernels that ran on the A11:
#
#   k0: copy[tid] = in[tid]; out[tid] = in[tid] + 1       130 bytes
#   k1: copy[tid] = in[tid]; out[tid] = 3 * in[tid] + 5  140 bytes
#
# 1. The optional g10p_asm.py reference builds them; do not require it.
# 2. The XML assembler must build the same bytes from hand-written text.
# 3. Disassemble -> assemble must be byte-exact.
# 4. No unexpected bits.

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import asm
import disasm

IN, OUT, COPY = 0x1120000000, 0x1120004000, 0x1120008000

# Written independently of the decoder: one line per instruction from
# tools/g10p_asm.py's add_kernel().
K0_TEXT = f"""\
mov r3, {IN >> 32}
mov r2, {IN & 0xffffffff}
mov r5, {OUT >> 32}
mov r4, {OUT & 0xffffffff}
mov r7, {COPY >> 32}
mov r6, {COPY & 0xffffffff}
get_sr r0, thread_in_grid_x
wait a
wait a
wait a
wait a
load r1, dr2, r0.sx, i32, x, a
wait a
wait a
wait a
wait a
wait a
wait a
wait a
wait a
store r1, dr6, r0.sx, i32, x, coherent1, a
iadd r1, 1, r1
wait a
wait a
wait a
wait a
store r1, dr4, r0.sx, i32, x, coherent1, a
wait a
wait a
wait a
wait a
wait a
wait a
wait a
wait a
.hword 0x00de
.hword 0x0000
.hword 0x0080
.hword 0x0141
.hword 0x8000
stop
"""

K1_TEXT = K0_TEXT.replace(
    'store r1, dr6, r0.sx, i32, x, coherent1, a\n',
    'store r1, dr6, r0.sx, i32, x, coherent1, a\n'
    'shiftadd r1, ^r1, ^r1, b40\n'
    'wait a\n'
    'wait a\n').replace(
    'iadd r1, 1, r1\n',
    'iadd r1, 5, r1\n')


def reference_kernels():
    """Build the reference kernels with the project's hand-written assembler."""
    path = os.path.join(HERE, '..', 'g10p_asm.py')
    if not os.path.exists(path):
        return None
    import importlib.util
    spec = importlib.util.spec_from_file_location('g10p_asm', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return (mod.add_kernel(IN, OUT, COPY, 0),
            mod.add_kernel(IN, OUT, COPY, 1))


def check(name, blob, text, expect_reference=None):
    ok = True

    built = asm.assemble(text)
    if built != blob:
        print(f'{name}: hand-written text does not assemble to the reference')
        ok = False

    if expect_reference is not None and blob != expect_reference:
        print(f'{name}: reference bytes differ from the independent build')
        ok = False

    lines, errors = disasm.disassemble(blob)
    if errors:
        print(f'{name}: unexpected set bits: {errors}')
        ok = False

    roundtrip = asm.assemble('\n'.join(line[2] for line in lines))
    if roundtrip != blob:
        print(f'{name}: disassemble/reassemble differs at byte '
              f'{[i for i, (a, b) in enumerate(zip(blob, roundtrip)) if a != b][:4]}')
        ok = False

    print(f'{name}: {"ok" if ok else "FAIL"} ({len(blob)} bytes, '
          f'{len(lines)} instructions)')
    return ok


def main():
    ref = reference_kernels()
    k0_ref = ref[0] if ref else None
    k1_ref = ref[1] if ref else None

    ok = True
    ok &= check('k0 (in + 1)', asm.assemble(K0_TEXT), K0_TEXT, k0_ref)
    ok &= check('k1 (3*in + 5)', asm.assemble(K1_TEXT), K1_TEXT, k1_ref)

    if k0_ref is not None:
        print('g10p_asm.py cross-check: ok')
    else:
        print('g10p_asm.py not found; skipped the cross-check')

    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
