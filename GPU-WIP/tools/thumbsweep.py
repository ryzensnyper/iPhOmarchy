#!/usr/bin/env python3
"""Recursive-descent Thumb-2 sweep of a raw firmware image.

usage: thumbsweep.py <bin> <start> <end-limit> [--calls] [--no-addr-fix]

Disassembles from <start>, follows conditional and unconditional branches and
cbz/cbnz (bl targets too with --calls), stops past <end-limit>. Instruction
widths come from the architecture rule (bits [15:13] all set and [12:11] not
both clear = 32-bit), not from llvm's mnemonic, so literal pools inside a
block desync nothing (they only produce `???` lines). Branch targets reached
within the limit are swept as their own blocks; `-->` marks a target,
`--> ... out of range` a jump past the limit.
"""
import subprocess, sys

path = sys.argv[1]
start = int(sys.argv[2], 0)
limit = int(sys.argv[3], 0)
follow_calls = '--calls' in sys.argv[4:]

d = open(path, 'rb').read()
queue = [start]
out_lines = []
visited = set()
_mc = 0


def mc(addr, nbytes):
    """Disassemble exactly nbytes of one instruction at addr."""
    global _mc
    _mc += 1
    blob = d[addr:addr + nbytes]
    hexs = ' '.join('0x%02x' % b for b in blob)
    out = subprocess.run(['llvm-mc', '--disassemble', '--triple=thumbv8a', '-'],
                         input=hexs, capture_output=True, text=True)
    line = out.stdout.strip().splitlines()
    if out.returncode != 0 or not line or 'invalid' in out.stdout + out.stderr:
        return None
    return line[0].strip()


def width_at(addr):
    if addr + 1 >= len(d):
        return 2
    hw = d[addr] | (d[addr + 1] << 8)
    if (hw & 0xE000) == 0xE000 and (hw & 0x1800) != 0:
        return 4
    return 2


CONDS = {'eq', 'ne', 'cs', 'hs', 'cc', 'lo', 'mi', 'pl', 'vs', 'vc',
         'hi', 'ls', 'ge', 'lt', 'gt', 'le', 'al'}


def target_of(addr, text, nbytes):
    parts = text.split()
    if not parts:
        return None
    op0 = parts[0]
    base = op0.split('.')[0]
    pc = addr + 4          # Thumb PC reads as instruction address + 4
    if base in ('bx', 'tbb', 'tbh', 'bic', 'bfi', 'bfc'):
        return None
    if base in ('cbz', 'cbnz'):
        try:
            return pc + int(parts[-1].lstrip('#'), 0)
        except ValueError:
            return None
    is_branch = base == 'b' or (base.startswith('b') and base[1:] in CONDS)
    if is_branch or base in ('bl', 'blx'):
        if base in ('bl', 'blx') and not follow_calls:
            return None
        try:
            t = int(parts[-1].lstrip('#'), 0)
        except ValueError:
            return None
        return pc + t
    return None


while queue:
    addr = queue.pop()
    if addr in visited or addr >= limit:
        continue
    visited.add(addr)
    out_lines.append('\n=== block %#x ===' % addr)
    fallthrough = None
    a = addr
    while a < limit:
        n = width_at(a)
        text = mc(a, n)
        if text is None:
            out_lines.append('%#08x: ??? (%s)' % (a, d[a:a + 4].hex()))
            fallthrough = a + n
            a += n
            continue
        out_lines.append('%#08x: %s' % (a, text))
        t = target_of(a, text, n)
        if t is not None:
            out_lines.append('          --> %#x%s' %
                             (t, '' if t < limit else '   out of range'))
            if t < limit:
                queue.append(t)
        base = text.split()[0].split('.')[0]
        if base in ('bx',) or text.split()[0] in ('b', 'b.w', 'b.n'):
            fallthrough = None
            break
        fallthrough = a + n
        a += n
    if fallthrough is not None and fallthrough < limit:
        queue.append(fallthrough)

sys.stderr.write('llvm-mc calls: %d, blocks: %d\n' % (_mc, len(visited)))
print('\n'.join(out_lines))
