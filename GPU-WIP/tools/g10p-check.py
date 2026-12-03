#!/usr/bin/env python3
"""Offline check of the G10P test kernels the DEBUG driver builds.

Compiles the driver's own kernel builders (pvr_apple.c: g10p_mov_d2,
g10p_wide, g10p_chain2, g10p_chain4, g10p_code_window) into a host harness,
builds each test kernel, decodes it with the fields we trust and flags:
  - instructions we can't decode;
  - registers read before anything wrote them (load/store bases and data);
  - registers beyond the temp-register allocation (16 halves per chunk);
  - load/store fields that differ from the proven forms.

Usage: g10p-check.py PATH/TO/pvr_apple.c [test ...]   (default: all)
Decoding follows G13's layout (applegpu, read only) where the A11 has
proven it: loads (14L6), d2 moves (14B, 14L6), wait, Apple's if, jmp, stop.
"""
import os, re, subprocess, sys, tempfile

SRC = sys.argv[1]
WANT = sys.argv[2:]
FUNCS = ['g10p_add_expect', 'g10p_mov_d2', 'g10p_wide', 'g10p_chain', 'g10p_chain2', 'g10p_chain4',
         'g10p_code_window', 'g10p_store_tag', 'g10p_reg_dump', 'g10p_sr_list', 'g10p_sr_dump', 'g10p_tid_store', 'g10p_tg_store', 'g10p_add_kernel']

# The tests: name -> (C call, temp-register chunks, note)
TESTS = {
    'W2':  ('g10p_wide(k, PVR_APPLE_GPU_DATA + G10P_UBUF, false, true, G10P_WIDE_LOAD, 0)', 1, ''),
    'L':   ('g10p_chain(k, PVR_APPLE_GPU_DATA + G10P_UBUF, false)', 1, ''),
    'L1':  ('g10p_chain2(k, PVR_APPLE_GPU_DATA + G10P_UBUF, false, 12)', 2, ''),
    'L3':  ('g10p_chain2(k, PVR_APPLE_GPU_DATA + G10P_UBUF, false, 6)', 1, ''),
    'L4':  ('g10p_chain4(k, PVR_APPLE_GPU_DATA + G10P_UBUF)', 1, ''),
    'L5':  ('g10p_code_window(k, G10P_CW_STORE, G10P_CODE_BASE + G10P_TARGET)', 1, ''),
    'L6':  ('g10p_code_window(k, G10P_CW_CHAIN, G10P_CODE_BASE + G10P_TARGET)', 1, 'known good'),
    'L7':  ('g10p_code_window(k, G10P_CW_CHAIN, G10P_CODE_BASE + 0x4000)', 1, ''),
    'L8':  ('g10p_code_window(k, G10P_CW_STORE_LOAD, G10P_CODE_BASE + G10P_TARGET)', 1, ''),
    'L9':  ('g10p_code_window(k, G10P_CW_CHAIN, 0x1200000000ull)', 1, ''),
    'Lb':  ('g10p_code_window(k, G10P_CW_STORE, G10P_CODE_BASE + 0x4000)', 1, ''),
    'Lc':  ('g10p_code_window(k, G10P_CW_STORE_LOAD, G10P_CODE_BASE + 0x4000)', 1, ''),
    'B':   ('({ u8 *q = g10p_mov_d2(k, 0, 1); wr16(q, 0, 0x0052); wr32(q, 2, 0); wr16(q, 6, 0xc000); wr32(q, 8, 0); wr16(q, 12, G10P_USC_STOP); })', 1, '16-bit move'),
    'B2':  ('({ u8 *q = g10p_mov_d2(k, 0, 1); wr16(k, 0, 0x01d2); wr16(q, 0, 0x0052); wr32(q, 2, 0); wr16(q, 6, 0xc000); wr32(q, 8, 0); wr16(q, 12, G10P_USC_STOP); })', 1, '32-bit move'),
    'B3':  ('({ u8 *q = g10p_mov_d2(k, 0, 1); int j; wr16(k, 0, 0x01d2); for (j = 0; j < 8; j++, q += 2) wr16(q, 0, 0x0038); wr16(q, 0, 0x0052); wr32(q, 2, 0); wr16(q, 6, 0xc000); wr32(q, 8, 0); wr16(q, 12, G10P_USC_STOP); })', 1, '32-bit move, 8 waits'),
    'B4':  ('({ u8 *q = g10p_mov_d2(k, 0, 1); int j; wr16(k, 0, 0x01d2); for (j = 0; j < 8; j++) { q = g10p_mov_d2(q, 0, 0); wr16(q - 6, 0, 0x01d2 | 14 << 9); } wr16(q, 0, 0x0052); wr32(q, 2, 0); wr16(q, 6, 0xc000); wr32(q, 8, 0); wr16(q, 12, G10P_USC_STOP); })', 1, '32-bit move, 8 filler moves'),
    'Ld':  ('g10p_code_window(k, G10P_CW_STORE_WAIT, G10P_CODE_BASE + G10P_TARGET)', 1, 'store, 8 waits after moves'),
    'Le':  ('g10p_code_window(k, G10P_CW_STORE_END, G10P_CODE_BASE + G10P_TARGET)', 1, 'gap + Apple ending'),
    'Lf':  ('g10p_code_window(k, G10P_CW_STORE_END, PVR_APPLE_GPU_DATA + G10P_DATA_TARGET)', 1, 'gap + Apple ending, data page'),
    'Lg':  ('g10p_code_window(k, G10P_CW_LOAD_CHECK, G10P_CODE_BASE + G10P_UNMAPPED + G10P_TARGET)', 1, 'unmapped load check (-n control)'),
    'Lh':  ('g10p_code_window(k, G10P_CW_STORE_END, G10P_CODE_BASE + G10P_UNMAPPED + G10P_TARGET)', 1, 'unmapped store (-n: dummy +0x800)'),
    'Li':  ('g10p_code_window(k, G10P_CW_STORE_SEE, G10P_CODE_BASE + G10P_TARGET)', 1, 'GPU sees own store? (code page)'),
    'Lj':  ('g10p_code_window(k, G10P_CW_STORE_SEE, PVR_APPLE_GPU_DATA + G10P_DATA_TARGET)', 1, 'GPU sees own store? (data page)'),
    'Lk':  ('g10p_code_window(k, G10P_CW_LOAD_CHECK, G10P_CODE_BASE + G10P_TARGET)', 1, 'load check after Le'),
    # 12-03 model (device-proven): d2's D is a 32-bit register (D = 2 -> r2,
    # D = 3 -> r3); load/store A and data fields count 16-bit halves (A = 4 ->
    # r2:r3). Lr is known good (marker at data +0x3000, 16:3x).
    'Lr':  ('g10p_store_tag(k, PVR_APPLE_GPU_DATA + G10P_DATA_TARGET, 3)', 2, 'known good (16:3x)'),
    'Ls':  ('g10p_store_tag(k, PVR_APPLE_GPU_DATA + G10P_DATA_TARGET + 0x124, 3)', 2, 'known good (16:3x)'),
    'Lu':  ('g10p_sr_dump(k)', 2, 'get_sr dump'),
    'Lv':  ('g10p_tid_store(k)', 2, 'per-thread store, register offset'),
    'Lw':  ('g10p_tg_store(k)', 2, 'threadgroup ids, two register-offset stores'),
    'Lx':  ('g10p_add_kernel(k, G10P_CODE_BASE + G10P_TARGET, PVR_APPLE_GPU_DATA + G10P_DUMP + 0x80, PVR_APPLE_GPU_DATA + G10P_DUMP + 0x100)', 2, 'load + iadd + store (known good 17:32)'),
    'Ly':  ('g10p_add_kernel(k, PVR_APPLE_GPU_DATA + G10P_DUMP + 0x200, PVR_APPLE_GPU_DATA + G10P_DUMP + 0x80, PVR_APPLE_GPU_DATA + G10P_DUMP + 0x100)', 2, 'as Lx, in[] in the data page (known good 17:30)'),
    'Lz':  ('g10p_add_op = 0, g10p_add_kernel(k, 0x1120000000ull, 0x1120004000ull, 0x1120008000ull)', 2, 'as Lx over the 64 KiB buffer'),
    'Lz3': ('g10p_add_op = 1, g10p_add_kernel(k, 0x1120000000ull, 0x1120004000ull, 0x1120008000ull)', 2, 'out = 3 * in + 5 (Apple shift-add)'),
    'La':  ('g10p_code_window(k, G10P_CW_STORE26_LOAD, G10P_CODE_BASE + G10P_TARGET)', 1, ''),
}

def extract(src):
    defs = [l for l in src.splitlines() if re.match(r'#define (G10P_|PVR_APPLE_GPU_DATA\b)', l)
            and '(' not in l.split()[1]]
    enums = re.findall(r'^enum \{[^}]*G10P_[^}]*\};', src, re.M)
    out = []
    for f in FUNCS:
        m = re.search(r'^static [^\n(]*\b%s(\(|\[\] =)' % f, src, re.M)
        if not m:
            continue
        i = src.index('{', m.end()); depth = 0
        for j in range(i, len(src)):
            depth += {'{': 1, '}': -1}.get(src[j], 0)
            if depth == 0:
                break
        out.append(src[m.start():j + 1] + (';' if m.group(1) != '(' else ''))
    return defs, enums, out

def harness():
    src = open(SRC).read()
    lay = open(os.path.join(os.path.dirname(SRC), 'pvr_apple_layout.h')).read()
    defs, enums, funcs = extract(src)
    defs += [l for l in lay.splitlines() if l.startswith('#define PVR_APPLE_GPU_DATA')]
    c = r'''
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdbool.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define lower_32_bits(x) ((u32)(x))
#define upper_32_bits(x) ((u32)((u64)(x) >> 32))
#define BIT(n) (1u << (n))
#define READ_ONCE(x) (x)
static unsigned int g10p_add_op;
static void wr16(u8 *b, u32 o, u16 v) { b[o] = v; b[o + 1] = v >> 8; }
static void wr32(u8 *b, u32 o, u32 v) { wr16(b, o, v); wr16(b, o + 2, v >> 16); }
'''
    c += '\n'.join(d for d in defs if 'PVR_APPLE_GPU_DATA_SIZE' not in d) + '\n'
    c += '\n'.join(enums) + '\n' + '\n\n'.join(funcs) + '\n'
    c += 'int main(void)\n{\n\tstatic u8 k[0x800];\n'
    for name, (call, _, _) in TESTS.items():
        if WANT and name not in WANT:
            continue
        c += '\tmemset(k, 0, sizeof(k)); %s;\n' % call
        c += '\tprintf("%s");\n\tfor (int i = 0; i < 0x400; i++) printf(" %%02x", k[i]);\n\tprintf("\\n");\n' % name
    c += '\treturn 0;\n}\n'
    d = tempfile.mkdtemp()
    open(os.path.join(d, 'h.c'), 'w').write(c)
    r = subprocess.run(['cc', '-w', '-o', os.path.join(d, 'h'), os.path.join(d, 'h.c')],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit('harness build failed:\n' + r.stderr + '\n' + c)
    return subprocess.run([os.path.join(d, 'h')], capture_output=True, text=True, check=True).stdout

def reg32(h):            # 16-bit half index -> 32-bit register name
    return 'r%d' % (h // 2) + ('' if h % 2 == 0 else '(odd half!)')

def decode(b, chunks):
    alloc = 8 * chunks   # 32-bit registers r0..r(alloc-1)
    written, issues, lines, i = set(), [], [], 0
    val = {}             # register -> value a move put there (loads make it unknown)
    def use(r, what):
        if r >= alloc:
            issues.append('%s r%d is outside the allocation r0..r%d' % (what, r, alloc - 1))
        if r not in written:
            issues.append('%s reads r%d before anything wrote it' % (what, r))
    while i < len(b):
        w = b[i] | b[i + 1] << 8
        if w == 0x0108:
            lines.append('%04x  08 01                    stop' % i); i += 2; break
        if b[i] == 0x38:
            lines.append('%04x  38 %02x                    wait %d' % (i, b[i + 1], b[i + 1])); i += 2; continue
        if b[i] == 0xde:   # Apple's post-store word (corpus: de 00/02 00 00 40/80 00), meaning unknown
            lines.append('%04x  %s  Apple end (de)' % (i, b[i:i + 6].hex(' '))); i += 6; continue
        if b[i] == 0x41:   # Apple's 41 01 00 80 before stop, meaning unknown
            lines.append('%04x  %s        Apple end (41)' % (i, b[i:i + 4].hex(' '))); i += 4; continue
        if b[i] == 0xd2:
            imm = int.from_bytes(b[i + 2:i + 6], 'little')
            D = (w >> 9) & 0x3f
            if not (w & 0x100):
                issues.append('%04x: 16-bit move (bit 8 clear)' % i)
            r = D            # 32-bit register number (d2 07 = r3, 12-03)
            if r >= alloc:
                issues.append('%04x: move writes r%d outside the allocation' % (i, r))
            written.add(r)
            val[r] = imm
            lines.append('%04x  %s  mov r%d = %#x' % (i, b[i:i + 6].hex(' '), r, imm)); i += 6; continue
        if b[i] == 0x52 and b[i + 1] == 0:
            lines.append('%04x  %s  if (Apple\'s: lanes stay while r0l == 0)' % (i, b[i:i + 6].hex(' ')))
            use(0, '%04x: if' % i); i += 6; continue
        if b[i] & 0x7f == 0x62 and not (w & 0x100):
            # get_sr (12-03, all 14 of Apple's iOS 16 compute kernels): 4 bytes
            D = (w >> 9) & 0x3f
            w1 = b[i + 2] | b[i + 3] << 8
            sr = (w1 & 0x3f) | ((w1 >> 10) & 3) << 6
            if w1 & ~0x0c3f & 0xffff:
                issues.append('%04x: get_sr with unknown bits %#x' % (i, w1 & ~0x0c3f & 0xffff))
            written.add(D); val.pop(D, None)
            lines.append('%04x  %s           get_sr r%d = sr%d' % (i, b[i:i + 4].hex(' '), D, sr)); i += 4; continue
        if b[i] & 0x7f == 0x0e and not (w & 0x100):
            D = (w >> 10) & 0x3f
            def src(x):
                return ('imm %d' % (x & 0x3f)) if not (x & 0xc0) else 'r%d%s' % ((x & 0x3f) // 2, '' if x % 2 == 0 else '(odd half!)')
            sa, sb = b[i + 2], b[i + 3]
            w2 = b[i + 4] | b[i + 5] << 8
            for x in (sa, sb):
                if x & 0xc0:
                    use((x & 0x3f) // 2, '%04x: iadd source' % i)
            if w2 != 0x0011:
                issues.append('%04x: iadd modifier word %#06x (only 0x0011 = plain add is understood)' % (i, w2))
            written.add(D // 2); val.pop(D // 2, None)
            lines.append('%04x  %s  iadd r%d = %s + %s' % (i, b[i:i + 6].hex(' '), D // 2, src(sa), src(sb))); i += 6; continue
        if w == 0xc000:
            off = int.from_bytes(b[i + 2:i + 6], 'little', signed=True)
            lines.append('%04x  %s  jmp_exec_any %+d' % (i, b[i:i + 6].hex(' '), off)); i += 6; continue
        if b[i] & 0x3f == 0x05 and i + 8 <= len(b):
            v = int.from_bytes(b[i:i + 8], 'little')
            store = bool(b[i] & 0x40)
            F = (v >> 7) & 7
            R = ((v >> 10) & 0x3f) | ((v >> 40) & 3) << 6
            Rt = (v >> 49) & 1
            A = ((v >> 16) & 0xf) | ((v >> 36) & 0xf) << 4
            At = (v >> 27) & 1
            Ot = (v >> 24) & 1
            O = ((v >> 20) & 0xf) | ((v >> 32) & 0xf) << 4 | ((v >> 56) & 0xff) << 8
            mask = (v >> 52) & 0xf
            b26 = (v >> 26) & 1
            n = bin(mask).count('1')
            regs = [R // 2 + k for k in range(n)] if Rt else None
            A2 = A // 2      # base register pair r(A/2):r(A/2+1)
            name = 'store' if store else 'load'
            desc = '%s i%s mask %s, %s %s [%s%s + %s]' % (
                name, {2: '32'}.get(F, '?F%d' % F), bin(mask)[2:],
                ('r%d..r%d' % (regs[0], regs[-1]) if Rt else 'halves %d' % R),
                '->' if store else '<-', 'u' if At else 'r', '%d:r%d' % (A2, A2 + 1) if not At else A,
                ('imm %d' % O) if Ot else 'r%d' % (O // 2))
            lines.append('%04x  %s  %s' % (i, b[i:i + 8].hex(' '), desc))
            if not Rt:
                issues.append('%04x: 16-bit register data (bit 49 clear)' % i)
            if R % 2:
                issues.append('%04x: R = %d is an odd half' % (i, R))
            if At:
                issues.append('%04x: uniform base (bit 27): our registers are not read' % i)
            else:
                use(A2, '%04x: %s base' % (i, name)); use(A2 + 1, '%04x: %s base high' % (i, name))
                if A % 2:
                    issues.append('%04x: base A = %d is an odd half' % (i, A))
                if A2 in val and A2 + 1 in val:
                    va = val[A2] | val[A2 + 1] << 32
                    lines[-1] += '   (VA %#x)' % va
                    if not (0x1100000000 <= va < 0x1200000000 or 0x200000 <= va < 0x210000):  # code window (incl. 0x1120000000 big buffer) or data page
                        issues.append('%04x: %s at VA %#x, outside the code window (USC data-page loads read junk: 14L4/14L6)' % (i, name, va))
                else:
                    lines[-1] += '   (VA from a load)'
            if Ot and O:
                issues.append('%04x: immediate offset %d' % (i, O))
            if not Ot:
                if O % 2:
                    issues.append('%04x: offset register O = %d is an odd half' % (i, O))
                use(O // 2, '%04x: offset register' % i)
                issues.append('%04x: INFO register offset r%d (scaled by the element size; proven 14Lv 12-03)' % (i, O // 2))
            if store:
                for r in regs or []:
                    use(r, '%04x: store data' % i)
                if b26:
                    issues.append('%04x: store with bit 26 SET: none of Apple\'s 589 G10P stores has it' % i)
            else:
                if not b26:
                    issues.append('%04x: load with bit 26 clear' % i)
                for r in regs or []:
                    if r >= alloc:
                        issues.append('%04x: load writes r%d outside the allocation' % (i, r))
                    written.add(r)
                    val.pop(r, None)
            i += 8; continue
        lines.append('%04x  %s  ??' % (i, b[i:i + 2].hex(' ')))
        issues.append('%04x: undecoded %s' % (i, b[i:i + 2].hex(' ')))
        break
    return lines, issues

for line in harness().splitlines():
    name, *hx = line.split()
    b = bytes(int(x, 16) for x in hx)
    call, chunks, note = TESTS[name]
    lines, issues = decode(b, chunks)
    print('== %s (%d chunk%s)%s' % (name, chunks, 's' if chunks > 1 else '', ' ' + note if note else ''))
    for l in lines:
        print('   ' + l)
    outside = [s for s in issues if 'move writes r' in s and 'outside' in s]
    for s in dict.fromkeys(x for x in issues if x not in outside):
        print('   !! ' + s)
    if outside:
        rs = [int(re.search(r'writes r(\d+)', s).group(1)) for s in outside]
        print('   !! %d moves write outside the allocation (r%d..r%d)' % (len(rs), min(rs), max(rs)))
    if not issues:
        print('   ok')
