#!/usr/bin/env python3
"""Minimal G10P (A11) USC assembler: only the instruction forms proven on the
device (12-03, tests 14Lu..14Lz). Register numbers are 32-bit registers
r0..r31 (Mesa numbering).

    mov(r, imm32)        d2 move, 6 bytes
    get_sr(r, sr)        special register read (80 = thread_position_in_grid.x,
                         0 = threadgroup_position_in_grid.x, 48 =
                         thread_position_in_threadgroup.x, ...), 4 bytes
    load32(d, base, off) d = [base:base+1 + off * 4] (register offset), 8 bytes
    store32(s, base, off) [base:base+1 + off * 4] = s, 8 bytes
    iadd_imm(d, s, imm)  d = s + imm (imm 0..63), 6 bytes
    iadd(d, s1, s2)      d = s1 + s2, 6 bytes
    add_shl1(d, s)       d = s + (s << 1), Apple's shift-add, 6 bytes
    wait(n=1)            n x 0x0038
    end()                8 waits + Apple's ending + stop

A program is a list of these byte strings; b''.join() it.
"""


def _h(*words):
    return b''.join(w.to_bytes(2, 'little') for w in words)


def _reg(r):
    if not 0 <= r < 32:
        raise ValueError('register r%d out of range (r0..r31)' % r)
    return r


def mov(r, imm):
    return _h(0x01d2 | _reg(r) << 9) + (imm & 0xffffffff).to_bytes(4, 'little')


def get_sr(r, sr):
    if not 0 <= sr < 256:
        raise ValueError('sr%d' % sr)
    return _h(0x0062 | _reg(r) << 9, (sr & 0x3f) | (sr >> 6) << 10)


def _mem(store, data, base, off):
    rd, A, O = 2 * _reg(data), 2 * _reg(base), 2 * _reg(off)
    if base == 31:
        raise ValueError('base needs base and base + 1')
    v = (0x45 if store else 0x05) | 1 << 8          # opcode, i32 format
    v |= (rd & 0x3f) << 10 | ((rd >> 6) & 3) << 40
    v |= (A & 0xf) << 16 | (A >> 4) << 36
    v |= (O & 0xf) << 20 | ((O >> 4) & 0xf) << 32 | (O >> 8) << 56
    v |= (0 if store else 1) << 26                  # loads: bit 26 (Ot = 0: register offset)
    v |= (0xd0 if store else 0xc0) << 40            # as Apple's / ours
    v |= 0x12 << 48                                 # 32-bit registers, mask 1
    return v.to_bytes(8, 'little')


def load32(d, base, off):
    return _mem(False, d, base, off)


def store32(s, base, off):
    return _mem(True, s, base, off)


def store32_imm(s, base_lo, off, shift=0):
    """[dr<base_lo> + off * 4] = s, off a 32-bit sign-extended immediate
    (G10P.xml memindex case 1: bit 16 = 1, bit 17 = 0). The immediate offsets
    can be added (two 32-bit words either side of 2**31 need no carry
    resolution), so this is the building block of a 32-bit pixel index: two
    stores, low 16 bits then the high 15 bits."""
    rd, A = 2 * _reg(s), 2 * _reg(base_lo)
    if base_lo == 31:
        raise ValueError('base needs base and base + 1')
    if not -0x80000000 <= off < 0x80000000:
        raise ValueError('index %d out of the sign-extended range' % off)
    o = off & 0xffffffff
    v = 0x45 | 1 << 8
    v |= (rd & 0x3f) << 10 | ((rd >> 6) & 3) << 40
    v |= (A & 0xf) << 16 | (A >> 4) << 36
    v |= (o & 0xffff) << 20 | ((o >> 15) & 1) << 35
    v |= (o >> 31) << 56                            # o8: m (the top bit)
    v |= 1 << 26                                    # Ot = 1: immediate offset
    v |= 0 << 24                                    # sign-extended
    v |= (shift & 3) << 42                          # shift: address unit 2**shift (i32)
    v |= 0xd0 << 40 | 0x12 << 48
    return v.to_bytes(8, 'little')


def iadd_imm(d, s, imm):
    if not 0 <= imm < 64:
        raise ValueError('immediate %d (0..63 only)' % imm)
    return _h(0x000e | (2 * _reg(d)) << 10, imm | (0x40 | 2 * _reg(s)) << 8, 0x0011)


def iadd(d, s1, s2):
    """d = s1 + s2 (registers; G10P.xml iadd, encoding as tools/g10p_isa/asm.py)."""
    return _h(0x000e | (2 * _reg(d)) << 10, (0x40 | 2 * _reg(s1)) | (0x40 | 2 * _reg(s2)) << 8, 0x0011)


def add32(d, s1, s2):
    """d = s1 + s2 with the 32-bit operands of B1 (bytes 6-7 = a6b6, Bs = 0;
    follow with a wait). Never proven, so only NEXT-TESTS uses it."""
    return _h(0x010e | (2 * _reg(d)) << 10, (0x40 | 2 * _reg(s1)) | (0x40 | 2 * _reg(s2)) << 8, 0xa6b6)


def xor_load(l, r_):
    """DA.E = DA.L ^ [DA.L] (DA.L += 4): the B1 description's addressing add."""
    return _h(0x004f | (14 << 2), 0, 0x0018)


def add_shl1(d, s):
    x = 0xc0 | 2 * _reg(s)
    return _h(0x020e | (2 * _reg(d)) << 10, x | x << 8, 0x0115)


def image_store(reg, mask=15, wide=1):
    """Apple's a6223 image store, 10 bytes (ds-g10p corpus 65__agc.background,
    the per-render-target store; kb A11-GPU-G10P-RENDER.md "tilebuffer output"
    §3). reg = data register (r7..r15 in the corpus), mask = channel mask
    1/3/7/15 = R/RG/RGB/RGBA (bits 12..15 of operand 1), wide = the 32-bit
    data form (narrow forms carry a different byte 3 and are not emitted).

    Cross-checked with tools/g10p_isa/disasm.py: the bytes decode as
    `a6223 o0=r<reg>, o1=0x8000000000000000|mask<<12|(4 if wide else 0),
    o2=0x4, o3=r10l, o4=0, o5=0xe, o7=0` and reassemble byte-exact.
    Where the image descriptor/index comes from is unproven (o5 = 0xe in
    every corpus instance); the device probe decides.
    """
    if mask not in (1, 3, 7, 15):
        raise ValueError('mask %d (1/3/7/15 only)' % mask)
    if not 0 <= reg < 32:
        raise ValueError('register r%d out of range (r0..r31)' % reg)
    return bytes([0x21, _reg(reg) << 3 | (2 if wide else 0), 0x04, 0x0f,
                  0x80 | mask, 0xc0, 0x00, 0x81, 0x00, 0x20])


def wait(n=1):
    return _h(*([0x0038] * n))


def end():
    return wait(8) + _h(0x00de, 0x0000, 0x0080, 0x0141, 0x8000, 0x0108)


def addr(r_lo, va):
    """r_lo:r_lo+1 = va (two moves, high word first as the driver does)."""
    return mov(r_lo + 1, va >> 32) + mov(r_lo, va & 0xffffffff)


def add_kernel(in_va, out_va, copy_va, op=0):
    """The 14Lx/14Lz kernel: copy[tid] = in[tid]; out[tid] = in[tid] + 1
    (op 0) or 3 * in[tid] + 5 (op 1)."""
    k = addr(2, in_va) + addr(4, out_va) + addr(6, copy_va)
    k += get_sr(0, 80) + wait(4)
    k += load32(1, 2, 0) + wait(8)
    k += store32(1, 6, 0)
    if op == 1:
        k += add_shl1(1, 1) + wait(2)
    k += iadd_imm(1, 1, 5 if op == 1 else 1) + wait(4)
    k += store32(1, 4, 0)
    return k + end()


if __name__ == '__main__':
    import sys
    k = add_kernel(0x1120000000, 0x1120004000, 0x1120008000, int(sys.argv[1]) if len(sys.argv) > 1 else 0)
    print(k.hex(' '))
