#!/usr/bin/env python3
# Offline RE helper (no Apple data inside): usage g10p_regmap.py <fw.dis> <start> <end>
"""Symbolic pass over a Thumb handler: report stores into RGX space.
values: ('c', n) constant; ('rgx', off) RGX base + off; ('ptr', name, off)
pointer into an argument array; ('val', text) a loaded value."""
import re, sys
dis, start, end = sys.argv[1], int(sys.argv[2], 16), int(sys.argv[3], 16)
RGXG = 0x8e128          # firmware global holding the RGX mapping
OPPTR = sys.argv[4] if len(sys.argv) > 4 else 'r4'   # reg = SKU op + 4 at entry
PNAME = sys.argv[5] if len(sys.argv) > 5 else 'op'
import os
READS = os.environ.get('RGXREADS') == '1'   # also report loads from RGX space
rx = re.compile(r'^\s*([0-9a-f]+):\s+(?:[0-9a-f]{4}\s?){1,2}\s+(\S+)\s+(.*?)(?:\s+@.*)?$')
R = {OPPTR: ('ptr', PNAME, 0)}
out = []
def num(s): return int(s.lstrip('#'), 0)
def get(r): return R.get(r)
def addv(v, k):
    if v is None: return None
    if v[0] == 'c': return ('c', (v[1] + k) & 0xffffffff)
    if v[0] == 'rgx': return ('rgx', (v[1] + k) & 0xffffffff)
    if v[0] == 'ptr': return ('ptr', v[1], v[2] + k)
    return None
def mem(base, k):
    if base is None: return None
    return addv(base, k)
def name(v):
    if v is None: return '?'
    if v[0] == 'c': return '%#x' % v[1]
    if v[0] == 'rgx': return 'RGX+%#x' % v[1]
    if v[0] == 'ptr': return v[1] if v[2] == 0 else '%s+%#x' % (v[1], v[2])
    return v[1]
for l in open(dis):
    m = rx.match(l)
    if not m: continue
    a = int(m.group(1), 16)
    if a < start or a >= end: continue
    op, args = m.group(2), m.group(3)
    op = re.sub(r'(eq|ne|hs|lo|hi|ls|ge|lt|gt|le|mi|pl)$', '', op) if op not in ('bne','beq') else op
    op = op.replace('.w', '')
    ops = [x.strip() for x in re.split(r',(?![^\[]*\])', args)]
    try:
        if op in ('movw', 'mov', 'movs') and ops[1].startswith('#'):
            R[ops[0]] = ('c', num(ops[1]) & 0xffffffff)
        elif op in ('mov', 'movs') and re.match(r'r\d+|lr|r1[0-2]', ops[1]):
            R[ops[0]] = get(ops[1])
        elif op == 'movt':
            v = get(ops[0]); n = num(ops[1])
            R[ops[0]] = ('c', ((v[1] if v and v[0]=='c' else 0) & 0xffff) | (n << 16))
            if R[ops[0]][1] == RGXG: R[ops[0]] = ('c', RGXG)
        elif op in ('add', 'adds', 'sub', 'subs') and len(ops) == 3 and ops[2].startswith('#'):
            k = num(ops[2]) * (-1 if op.startswith('sub') else 1)
            R[ops[0]] = addv(get(ops[1]), k)
        elif op in ('add', 'adds') and len(ops) == 2 and ops[1].startswith('#'):
            R[ops[0]] = addv(get(ops[0]), num(ops[1]))
        elif op in ('add', 'adds') and len(ops) >= 2:
            srcs = ops[1:] if len(ops) == 3 else [ops[0], ops[1]]
            x, y = get(srcs[0]), get(srcs[1].split()[0])
            if x and y and x[0] == 'c' and y[0] in ('rgx','ptr'): x, y = y, x
            R[ops[0]] = addv(x, y[1]) if (y and y[0] == 'c' and 'lsl' not in srcs[1]) else None
        elif op.startswith('ldr') and op != 'ldrd':
            mm = re.match(r'\[(\w+)(?:, #(-?0x[0-9a-f]+|-?\d+))?\](!?)', ops[1])
            if mm:
                b = get(mm.group(1)); k = int(mm.group(2), 0) if mm.group(2) else 0
                if READS and b and b[0] == 'rgx':
                    out.append((a, b[1] + k, 'READ'))
                if b and b[0] == 'c' and b[1] + k == RGXG: R[ops[0]] = ('rgx', 0)
                elif b and b[0] == 'ptr': R[ops[0]] = ('ptr', '%s[%#x]' % (b[1], b[2] + k), 0)
                else: R[ops[0]] = None
                if mm.group(3) == '!': R[mm.group(1)] = addv(b, k)
            else:
                R[ops[0]] = None
        elif op.startswith('str') and op != 'strd':
            mm = re.match(r'\[(\w+)(?:, (#-?0x[0-9a-f]+|#-?\d+|\w+))?\]', ops[1])
            if mm:
                b = get(mm.group(1)); idx = mm.group(2)
                if idx and not idx.startswith('#'):
                    o = get(idx); tgt = addv(b, o[1]) if (o and o[0]=='c') else (addv(o, b[1]) if (b and b[0]=='c' and o) else None)
                else:
                    tgt = mem(b, num(idx) if idx else 0)
                if tgt and tgt[0] == 'rgx':
                    out.append((a, tgt[1], name(get(ops[0]))))
        elif op == 'strd':
            mm = re.match(r'\[(\w+)(?:, #(-?0x[0-9a-f]+|-?\d+))?\]', ops[2])
            if mm:
                tgt = mem(get(mm.group(1)), int(mm.group(2), 0) if mm.group(2) else 0)
                if tgt and tgt[0] == 'rgx':
                    out.append((a, tgt[1], name(get(ops[0])))); out.append((a, tgt[1]+4, name(get(ops[1]))))
        elif op.startswith('ldrd'):
            mm = re.match(r'\[(\w+)(?:, #(-?0x[0-9a-f]+|-?\d+))?\]', ops[2])
            b = get(mm.group(1)) if mm else None; k = int(mm.group(2), 0) if mm and mm.group(2) else 0
            for i, r in enumerate(ops[:2]):
                R[r] = ('ptr', '%s[%#x]' % (b[1], b[2] + k + 4*i), 0) if b and b[0]=='ptr' else None
        elif op in ('bl', 'blx'):
            for r in ('r0','r1','r2','r3','r12','lr'): R[r] = None
        elif re.match(r'(and|orr|eor|bic|lsl|lsr|asr|ubfx|uxt|mvn|mul|sub|rsb)', op) and ops:
            R[ops[0]] = None
    except Exception as e:
        pass
for a, off, v in out:
    print('%5x  RGX+%#07x <- %s' % (a, off, v))
