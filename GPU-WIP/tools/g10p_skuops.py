#!/usr/bin/env python3
# Offline RE helper (no Apple data inside): list the SKU (microsequence) ops a
# kext disassembly emits: usage g10p_skuops.py <kext text disassembly>
import re, sys, collections
lines = open(sys.argv[1]).read().split('\n')
rx = re.compile(r'^\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+(\S+)\s*(.*)$')
ins = []
for l in lines:
    m = rx.match(l)
    if m:
        ins.append((int(m.group(1), 16), m.group(2), m.group(3).split('//')[0].strip()))
found = []
for i, (a, op, args) in enumerate(ins):
    # ldr xN, [xB, #0x68]
    m = re.match(r'(x\d+), \[(x\d+), #0x68\]$', args)
    if op != 'ldr' or not m:
        continue
    cur = m.group(1)
    size = None; opc = None; movk = 0
    regs = {}
    for j in range(i + 1, min(i + 14, len(ins))):
        a2, op2, args2 = ins[j]
        mm = re.match(r'x\d+, %s, #(0x[0-9a-f]+|\d+)$' % cur, args2)
        if op2 == 'add' and mm and size is None:
            size = int(mm.group(1), 0)
        mm = re.match(r'(w\d+), #(0x[0-9a-f]+|\d+)$', args2)
        if op2 == 'mov' and mm:
            regs[mm.group(1)] = int(mm.group(2), 0)
        mm = re.match(r'(w\d+), #(0x[0-9a-f]+), lsl #16$', args2)
        if op2 == 'movk' and mm and mm.group(1) in regs:
            regs[mm.group(1)] |= int(mm.group(2), 16) << 16
        mm = re.match(r'(w\d+), \[%s\]$' % cur, args2)
        if op2 == 'str' and mm and mm.group(1) in regs:
            opc = regs[mm.group(1)]; break
        mm = re.match(r'(w\d+), (w\d+|wzr), \[%s\]$' % cur, args2)
        if op2 == 'stp' and mm and mm.group(1) in regs:
            opc = regs[mm.group(1)]; break
    if opc is not None:
        found.append((a, opc, size))
by = collections.defaultdict(list)
for a, opc, size in found:
    by[(opc & 0x3f, opc, size)].append(a)
for (low, opc, size), addrs in sorted(by.items()):
    print('op %#04x word %#010x size %s  at %s' % (low, opc, hex(size) if size else '?', ' '.join('%x' % x for x in addrs[:8])))
