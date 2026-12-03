# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
#
# Instruction lengths for G10P (Apple A11), from Apple's own compiler tables.
#
# Source (KB Addendum 10): the AGX2 backend in iOS 16's libLLVM.dylib, which
# encodes G10 to G14. Its MCInstrDesc table gives each opcode a byte size and
# TSFlags; TSFlags bit 29 marks an opcode valid on G10, and bits 18..21 select
# how the encoder shortens it: after encoding at full size it drops trailing
# all-zero bytes and clears a "length bit" (bit 7 of a byte near the new end)
# for each chunk it drops. Decoding reverses that: read the length bit.
#
# The table below is a summary of those facts (group -> base size, kind), not
# a copy of Apple's tables. Checked against: both device-proven kernels
# (boundary for boundary), and the whole corpus (ds.g10p plus every iOS 16
# pipeline object, 1 293 objects): every object ends exactly, all 2 171
# function-ending stops land on starts, 99.6 % of non-zero branch targets
# land on starts, and no unit is unmatched.

# --- the opcode group of a first halfword ----------------------------------
# Usually its low seven bits. A few groups split on one more bit:
#   0x10..0x70 (low nibble 0): bit 15 set = 6 bytes, clear = 4 (branches:
#       0xc000 / 0xc010 / 0xc020 are 6)
#   0x00: as above, and the all-zero word is 2-byte padding
#   0x0a, 0x46, 0x4a: bit 7;  0x1e: bit 8
# Bits 5..6 are operand bits in some families: a group with no G10 opcode
# (0x36/0x56/0x76, 0x3a/0x5a/0x7a, ...) is looked up with them cleared.


def _key(w0):
    g = w0 & 0x7F
    if g == 0x00:
        return (g, w0 >> 15 & 1, w0 == 0)
    if g & 0x0F == 0:
        return (g, w0 >> 15 & 1)
    if g in (0x0A, 0x46, 0x4A):
        return (g, w0 >> 7 & 1)
    if g == 0x1E:
        return (g, w0 >> 8 & 1)
    return (g,)


# key -> (base size in bytes, shortening kind). Kinds:
#   0  fixed
#   1  may drop 2 bytes; length bit = bit 7 of byte size-3 (bit 47 of 8 B)
#   2  may drop 2 bytes twice; length bits in bytes 7 then 5 (10 -> 8 -> 6)
#   4  may drop 4 bytes; length bit = bit 7 of byte 3
G10 = {
    (0x00, 0, True): (2, 0), (0x00, 0, False): (4, 0), (0x00, 1, False): (6, 0),
    (0x01,): (4, 0), (0x02,): (4, 0), (0x03,): (8, 0), (0x04,): (2, 0),
    (0x05,): (8, 1), (0x06,): (6, 0), (0x07,): (8, 0), (0x08,): (2, 0),
    (0x09,): (8, 0), (0x0A, 0): (6, 1), (0x0A, 1): (6, 0), (0x0B,): (8, 0),
    (0x0D,): (2, 0), (0x0E,): (8, 1), (0x0F,): (8, 0),
    (0x10, 0): (4, 0), (0x10, 1): (6, 0), (0x11,): (8, 4), (0x12,): (4, 0),
    (0x13,): (8, 0), (0x14,): (2, 0), (0x15,): (8, 4), (0x16,): (8, 0),
    (0x17,): (8, 0), (0x18,): (2, 0), (0x1A,): (8, 0), (0x1B,): (8, 0),
    (0x1D,): (2, 0), (0x1E, 0): (6, 0), (0x1E, 1): (8, 0),
    (0x20, 0): (4, 0), (0x20, 1): (6, 0), (0x21,): (10, 2), (0x22,): (4, 0),
    (0x23,): (8, 0), (0x24,): (2, 0), (0x26,): (6, 0), (0x27,): (8, 0),
    (0x28,): (2, 0), (0x2A,): (6, 0), (0x2E,): (8, 1),
    (0x30, 0): (4, 0), (0x30, 1): (6, 0), (0x31,): (8, 1), (0x33,): (8, 0),
    (0x34,): (2, 0), (0x35,): (2, 0), (0x38,): (2, 0), (0x39,): (8, 0),
    (0x3B,): (8, 0), (0x3E,): (6, 0),
    (0x40, 0): (4, 0), (0x40, 1): (6, 0), (0x41,): (4, 0), (0x42,): (4, 0),
    (0x45,): (8, 1), (0x46, 0): (6, 0), (0x46, 1): (8, 0), (0x48,): (4, 0),
    (0x4A, 0): (6, 0), (0x4A, 1): (8, 0), (0x4E,): (8, 1),
    (0x50, 0): (4, 0), (0x50, 1): (6, 0), (0x51,): (8, 4), (0x52,): (6, 0),
    (0x55,): (8, 4), (0x58,): (4, 0), (0x59,): (8, 0), (0x5E,): (6, 0),
    (0x60, 0): (4, 0), (0x60, 1): (6, 0), (0x61,): (10, 2), (0x62,): (4, 0),
    (0x68,): (2, 0), (0x6E,): (8, 1),
    (0x70, 0): (4, 0), (0x70, 1): (6, 0), (0x71,): (8, 1), (0x75,): (2, 0),
    (0x78,): (2, 0), (0x7E,): (6, 0),
}

# Branches (jmp_exec_any / jmp_exec_none / call): 6 bytes; the offset is a
# 16-bit signed byte offset in the second halfword (KB Addendum 8).
BRANCH = {0xC000: "jmp_exec_any", 0xC020: "jmp_exec_none", 0xC010: "call"}
BRANCH_OFFSET_WORD = {0xC000: 1, 0xC020: 1, 0xC010: 1}


def lookup(w0):
    """(base size, kind) for a first halfword, or None."""
    k = _key(w0)
    if k in G10:
        return G10[k]
    for m in (0x20, 0x40, 0x60):
        k2 = _key(w0 & ~m)
        if k2 in G10:
            return G10[k2]
    return None


def length_of_bytes(b):
    """Length in bytes of the instruction starting at b[0] (b may be short;
    missing bytes read as zero)."""
    w0 = (b[0] if len(b) > 0 else 0) | ((b[1] if len(b) > 1 else 0) << 8)
    r = lookup(w0)
    if r is None:
        return 2
    size, kind = r

    def lbit(i):
        return (b[i] >> 7) & 1 if i < len(b) else 0

    if kind == 1:
        return size if lbit(size - 3) else size - 2
    if kind == 2:
        if not lbit(5):
            return 6
        return 10 if lbit(7) else 8
    if kind == 4:
        return size if lbit(3) else size - 4
    return size


def length_of_raw(raw):
    """Length for a little-endian integer holding at least 12 bytes."""
    return length_of_bytes((raw & ((1 << 128) - 1)).to_bytes(16, 'little'))


def length_of(words, p):
    """Length in bytes of the instruction at word index `p` of `words`."""
    chunk = words[p:p + 6]
    return length_of_bytes(b''.join(w.to_bytes(2, 'little') for w in chunk))


def words_of(raw, length):
    return [(raw >> (16 * i)) & 0xFFFF for i in range(length // 2)]


if __name__ == '__main__':
    import sys
    for arg in sys.argv[1:]:
        print(f'{arg}: {length_of_bytes(bytes.fromhex(arg))} bytes')
