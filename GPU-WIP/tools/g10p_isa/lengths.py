# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
#
# Instruction lengths for G10P, for the words the XML does not describe.
#
# G10P is *not* a uniform 6-byte ISA: the device proved get_sr = 4, load and
# store = 8 (or 6 for the short form), wait = 2 and the terminators = 2.  At
# the same time most ALU forms are 6 bytes.  So the walker needs a length for
# every word, not only for the handful of forms in G10P.xml.
#
# This module is the single source of truth for that fallback.  It is used by
# disasm.py when no XML instruction matches, and by retile.py to frame a
# corpus.  Every rule here carries its evidence level:
#
#   device-proven  §3 of HANDOVER.md, ran on the A11
#   corpus         inferred from the iOS 16 compute kernels / ds.g10p
#
# The rules are ordered: the first one that matches wins.

import struct

# --- device-proven lengths -------------------------------------------------
# opcode mask/value (on the first 16-bit word) -> byte length.
#
# get_sr: halfword0 = 0x0062 | D << 9, bit 7 is the $ hint.  Mask off bit 15
# and bits 0..6 to keep the opcode; bit 7 is a modifier.
_GET_SR_MASK = 0x807F
_GET_SR_BITS = 0x0062

# mov ("d2"): halfword0 = 0x01d2 | D << 9.  Apple's compiler clears bit 8,
# so mask it out (see G10P.xml's d2alt enum).
_MOV_MASK = 0x80FF
_MOV_BITS = 0x00D2

# load/store: opcode in the low seven bits, byte 5 bit 7 selects the 8-byte
# long form (this is applegpu's device_load/device_store rule, and the device
# proved the 8-byte form).
_LOAD_MASK = 0x007F
_LOAD_BITS = 0x0005
_STORE_MASK = 0x007F
_STORE_BITS = 0x0045

# iadd: low four bits 0x0e, destination in bits 10..14.
_IADD_MASK = 0x803F
_IADD_BITS = 0x000E

_WAIT_MASK = 0x00FF
_WAIT_BITS = 0x0038

# 2-byte terminators / filler.  0x0108 and 0x0088 are both observed stops;
# 0x0008 is the filler word after a stop (and Mesa's "trap").
_TERMINATORS = {
    0x0108: 2,
    0x0088: 2,
    0x0008: 2,
}

# --- kernel ending (device-proven boundaries) ------------------------------
# The §3 ending is  00de 0000 0080 | 0141 8000 | 0108  = 6 + 4 + 2 bytes.
# The iOS 16 compute corpus has the same 0x00de prefix with 0x0040 instead of
# 0x0080, so the low byte 0xde identifies the form (bits 8..14 vary).
_END_DE_MASK = 0x00FF
_END_DE_BITS = 0x00DE
_END_41 = {0x0141: 4}

# --- control flow ----------------------------------------------------------
# jmp_exec_any / jmp_exec_none / call.  Their offset field is 16-bit; the
# field position differs per opcode (see branches below).  All are 6 bytes.
BRANCH = {0xC000: "jmp_exec_any",
          0xC020: "jmp_exec_none",
          0xC010: "call"}
BRANCH_OFFSET_WORD = {
    # The offset is a 16-bit signed byte offset in the SECOND word (bits
    # 16:31) for all three opcodes.  Both corpora agree: ds-g10p's c020 has
    # w2 = 0 in 21010/21048 cases while w1 varies (0x64, 0x4e, 0x14 ...), and
    # targeting w1 lands 98.3 % of the non-zero offsets on an instruction
    # start; the earlier "c020 uses word 2" reading (Addendum 7) only counted
    # zero-offset self-branches and is vacuous.  G13 puts a 32-bit offset at
    # bits 16:47; A11's is half that, in the first halfword.
    0xC000: 1,
    0xC020: 1,
    0xC010: 1,
}

# Words that must start an instruction when framing: the walker must not let
# a preceding unknown form swallow them.
FORCED_START = set(_TERMINATORS) | set(_END_41) | set(BRANCH)


def _word(raw, index):
    return (raw >> (16 * index)) & 0xFFFF


def length_of_raw(raw):
    """Return the instruction length in bytes for the 64-bit little-endian
    value `raw` (only the low 48 bits are used)."""
    w0 = _word(raw, 0)
    w2 = _word(raw, 2)

    if w0 in _TERMINATORS:
        return _TERMINATORS[w0]
    if (w0 & _END_DE_MASK) == _END_DE_BITS:
        return 6
    if w0 in _END_41:
        return _END_41[w0]
    if w0 in BRANCH:
        return 6
    if (w0 & _GET_SR_MASK) == _GET_SR_BITS:
        return 4
    if (w0 & _MOV_MASK) == _MOV_BITS:
        return 6
    if (w0 & _LOAD_MASK) == _LOAD_BITS:
        return 8 if (w2 >> 15) & 1 else 6
    if (w0 & _STORE_MASK) == _STORE_BITS:
        return 8 if (w2 >> 15) & 1 else 6
    if (w0 & _IADD_MASK) == _IADD_BITS:
        return 6
    if (w0 & _WAIT_MASK) == _WAIT_BITS:
        return 2

    # The corpus is dominated by 6-byte ALU forms; 6 is the measured default
    # for an opcode whose length has not been pinned (see retile.py).
    return 6


def length_of(words, p):
    """Length in bytes of the instruction at word index `p` of `words`."""
    n = len(words)
    w0 = words[p]
    w2 = words[p + 2] if p + 2 < n else 0
    raw = w0 | (w2 << 32)
    return length_of_raw(raw)


def words_of(raw, length):
    return [_word(raw, i) for i in range(length // 2)]


def is_forced_start(word):
    return (word in FORCED_START or
            (word & _END_DE_MASK) == _END_DE_BITS)


if __name__ == '__main__':
    import sys
    for arg in sys.argv[1:]:
        raw = int.from_bytes(open(arg, 'rb').read(8), 'little')
        print(f'{arg}: {length_of_raw(raw)} bytes')
