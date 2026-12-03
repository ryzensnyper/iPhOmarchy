#!/usr/bin/env python3
# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
"""Build single-instruction probe kernels for unnamed G10P ALU families.

Each probe moves known inputs into r4, r5, r6, r9, presets the destination
r7 to a sentinel, runs ONE instruction (an Apple encoding from the local
table, see apple.py) writing r7, and stores r7 to output slot k (base
r2:r3, offset register r8). Only device-proven forms surround it: mov,
store32, wait (tools/g10p_asm.py). The phone runner
(device/g10p-probe.py) adds the address setup and the proven ending.

The manifest is derived from the local Apple table, so it is written to
~/.cache/g10p-isa/ and never committed.

Usage: python3 -I probe_gen.py CANDIDATES.json [--per-kernel N] [--out PATH]
CANDIDATES.json: [[freq, id, group, size, [dest], [srcs], {slot: value}], ...]
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import apple       # noqa: E402
import g10p_asm as A  # noqa: E402

OUT = os.path.expanduser('~/.cache/g10p-isa/probes.json')
SENTINEL = 0xDEADBEEF
SRC_REGS = (4, 5, 6, 9)
DEST, OFF = 7, 8


def f32(x):
    return struct.unpack('<I', struct.pack('<f', x))[0]


# Input sets: floats (distinguish fadd/fmul/fsub/fma/min/max), integers,
# and negative / fractional floats.
SETS = {
    'f': (f32(1.5), f32(2.5), f32(4.0), f32(0.5)),
    'i': (7, 3, 100, 2),
    'n': (f32(-2.0), f32(0.75), f32(-1.0), f32(3.0)),
}


def probe_body(enc_id, dest, srcs, fixed, inputs, slot):
    args = [f'{dest}=r{DEST}']
    args += [f'{s}=r{r}' for s, r in zip(srcs, SRC_REGS)]
    args += [f'{k}={v:#x}' for k, v in fixed.items()]
    op = apple.assemble(enc_id, args)
    body = b''.join(A.mov(r, v) for r, v in zip(SRC_REGS, inputs))
    body += A.mov(DEST, SENTINEL) + A.wait(2)
    body += op + A.wait(8)          # unknown latency: wait generously
    body += A.mov(OFF, slot) + A.store32(DEST, 2, OFF) + A.wait(2)
    return body, op


def main():
    args = sys.argv[1:]
    per, out = 10, OUT
    if '--per-kernel' in args:
        i = args.index('--per-kernel'); per = int(args[i + 1]); del args[i:i + 2]
    if '--out' in args:
        i = args.index('--out'); out = args[i + 1]; del args[i:i + 2]
    cands = json.load(open(args[0]))
    # Probes with an unknown ('ounk') slot go last: the likeliest to misbehave.
    cands.sort(key=lambda c: any(k.startswith('ounk') for k in c[6]))
    kernels, cur, slot = [], None, 0
    for n, c in enumerate(cands):
        _, eid, group, size, dests, srcs, fixed = c
        if cur is None or len(cur['probes']) == per:
            cur = dict(body='', probes=[]); kernels.append(cur); slot = 0
        for name, inputs in SETS.items():
            body, op = probe_body(eid, dests[0], srcs, fixed, inputs[:len(srcs)], slot)
            cur['body'] += body.hex()
            cur['probes'].append(dict(id=eid, group=group, set=name, slot=slot,
                                      inputs=['%#x' % v for v in inputs[:len(srcs)]],
                                      op=op.hex(), text=apple.text(op)))
            slot += 1
    os.makedirs(os.path.dirname(out), exist_ok=True)
    json.dump(dict(sentinel=SENTINEL, kernels=kernels), open(out, 'w'), indent=1)
    print(f'{len(cands)} encodings, {sum(len(k["probes"]) for k in kernels)} probes, '
          f'{len(kernels)} kernels (max {max(len(bytes.fromhex(k["body"])) for k in kernels)} B) -> {out}')


if __name__ == '__main__':
    main()
