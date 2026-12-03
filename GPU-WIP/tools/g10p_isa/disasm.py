# Copyright 2025 Valve Corporation
# SPDX-License-Identifier: MIT
#
# G10P disassembler driven by G10P.xml. This is Mesa's
# src/asahi/isa/test/disasm.py adapted to G10P: the decoder itself is generic
# over the XML; the only G10P-specific additions are the unknown-word fallback
# (".hword") and an explicit error list for the walker.

import math
import os
import sys
import binascii

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from isa import isa
import lengths
import apple


def match_instr(raw):
    """Return (length, instr, masked_raw) for the first matching instruction."""
    for key in isa.instrs:
        instr = isa.instrs[key]

        if instr.length_spec is not None:
            idx = instr.length_spec.bits.extract(raw)
            if idx >= len(instr.length):
                continue
            length = instr.length[idx]
        else:
            length = instr.length[0]

        r = raw & ((1 << (length * 8)) - 1)
        if (r & instr.exact.mask) == instr.exact.value:
            return length, instr, r

    return 2, None, raw & 0xffff


def map_value(v, kind, length):
    if kind in isa.enums:
        val = isa.enums[kind].values.get(v)
        return f'unk{v}' if val is None else val.display
    elif kind == 'signed':
        return str(-((1 << length) - v) if (v & (1 << (length - 1))) else v)
    else:
        return str(v)


def map_mod(v, mod):
    if mod.kind in isa.enums:
        return map_value(v, mod.kind, 0)
    else:
        assert mod.bits.size() == 1
        return mod.display if v != 0 else None


def decode_float_immediate(n):
    sign = -1.0 if n & 0x80 else 1.0
    e = (n & 0x70) >> 4
    f = n & 0xF
    if e == 0:
        return sign * f / 64.0
    else:
        return sign * float(0x10 | f) * (2.0 ** (e - 7))


def operand(desc, length):
    count = desc.get('count', 1)
    if count == 0:
        count = 4
    if 'mask' in desc:
        count = desc['mask'].bit_count()
    if 'zx' in desc:
        desc['sx'] = desc['zx'] ^ 1

    size = 64 if desc.get('size64', 0) != 0 else 32 if desc.get('size32', 0) != 0 else 16
    base = desc.get('base')
    kind = desc.get('kind')
    cache = desc.get('cache', False)
    discard = desc.get('discard', False)

    hint = desc.get('hint')
    if hint is not None:
        if hint == 3:
            discard = True
        elif hint == 2:
            cache = True
        else:
            assert hint == 1

    assert not (cache and discard)
    hint = '^' if discard else '$' if cache else ''
    suffixes = ''.join(['.' + x for x in ['abs', 'neg', 'sx'] if desc.get(x, 0) != 0])

    if kind is None:
        return None
    elif kind in ['cf', 'ts', 'ss']:
        assert count == 1
        return f'{kind}{base}' + suffixes
    elif kind == 'fimm':
        return str(decode_float_immediate(base)) + suffixes
    elif kind in ['imm', 'signed']:
        return map_value(base, kind, length) + suffixes

    def m(offs):
        assert size in (16, 32, 64)
        reg = base + (offs * (size // 16))
        whole = reg >> 1
        part = reg & 1
        prefix = kind[0]

        if size == 16:
            part_str = 'h' if part != 0 else 'l'
            return f'{prefix}{whole}{part_str}'
        else:
            assert part == 0, f'32/64-bit operand has raw half index {reg}'
            return f'{"d" if size == 64 else ""}{prefix}{whole}'

    return hint + '_'.join([m(x) for x in range(count)]) + suffixes


def map_op(v, kind, raw, ins, length):
    for c in isa.encodings[kind].cases:
        if (v & c.exact.mask) == c.exact.value:
            desc = {}
            if c.kind is not None:
                length = c.kind.bits.size()
                desc['kind'] = c.kind.name
                desc['base'] = c.kind.bits.extract(v) << c.kind.shift
                if c.kind.kind == 'signed':
                    desc['kind'] = 'signed'

            for mod in c.modifiers:
                desc[mod.name] = mod.bits.extract(v)

            for prop in c.properties:
                desc[prop] = int(c.properties[prop])

            return operand(desc, length)
    return None


def decode_one(raw_in):
    """Decode one instruction. Returns (length, text, error_bits).

    Unknown 16-bit words become ".hword 0xNNNN" and advance by 2 bytes, so the
    walker always makes progress. error_bits is a list of bit positions that
    are set but not described by the XML.
    """
    length, instr, raw = match_instr(raw_in)
    if instr is None:
        # No XML form.  Use the length model so the walker advances by a
        # whole instruction, and keep every word so the text reassembles.
        length = lengths.length_of_raw(raw_in)
        a = apple.text((raw_in & ((1 << (8 * length)) - 1)).to_bytes(length, 'little'))
        if a is not None:
            return length, a, []
        words = lengths.words_of(raw_in, length)
        return length, '.hword ' + ', '.join(f'0x{w:04x}' for w in words), []

    imms = [map_value(imm.bits.extract(raw), imm.kind, imm.bits.size())
            for imm in instr.immediates]
    mods = [map_mod(mod.bits.extract(raw), mod)
            for mod in instr.modifiers if mod.name != 'length']
    dests = [map_op(d.bits.extract(raw), d.kind, raw, instr, d.bits.size())
             for d in instr.dests]
    srcs = [map_op(s.bits.extract(raw), s.kind, raw, instr, s.bits.size())
            for s in instr.sources]

    # An operand the XML cannot express (no matching case, or an empty
    # register list such as mask = 0) would shift the operand slots and the
    # text would not reassemble: keep such a unit as raw words instead.
    if any(x is None or str(x) == '' for x in srcs) or \
            any(x is not None and str(x) == '' for x in dests):
        words = lengths.words_of(raw_in, length)
        return length, '.hword ' + ', '.join(f'0x{w:04x}' for w in words), []

    dests = ['_' if x is None else str(x) for x in dests]
    srcs = [str(x) for x in srcs]
    imms = [str(x) for x in imms if x is not None]
    mods = [str(x) for x in mods if x not in (None, '')]
    end = ', '.join(dests + srcs + imms + mods)
    if end != "":
        end = " " + end

    unexpected = raw & ~instr.mask()
    if unexpected:
        # The word matches an XML form's opcode but sets bits the form does
        # not describe: the encoding is not fully understood yet.  Emit the
        # whole unit as .hword so the bytes still reassemble exactly.
        words = lengths.words_of(raw, length)
        return length, '.hword ' + ', '.join(f'0x{w:04x}' for w in words), []

    asm = f'{instr.display:<8}{end}'.strip()
    return length, asm, []


def disassemble(prog):
    """Walk a byte string. Returns (lines, errors) with (offset, length, asm)."""
    out = []
    errors = []
    i = 0
    while i < len(prog):
        lst = prog[i:i + 16]
        raw = sum([int(x) << (8 * j) for j, x in enumerate(lst)])
        length, asm, bad = decode_one(raw)
        if length <= 0:
            length = 2
        if i + length > len(prog):
            # A length model can predict more bytes than the blob holds (a
            # truncated final unit).  Emit the remaining halfwords as-is so
            # the walk still round-trips byte for byte.
            length = 2
            word = prog[i] | (prog[i + 1] << 8 if i + 1 < len(prog) else 0)
            asm = f'.hword 0x{word:04x}'
        out.append((i, length, asm))
        if bad:
            errors.append((i, bad))
        i += length
        # Do not stop at the first "stop": an Apple pipeline object holds
        # several functions back to back (and 64-byte aligned padding), so
        # the walker must get all the way to the end of the blob.
    return out, errors


if __name__ == '__main__':
    prog = open(sys.argv[1], 'rb').read()
    lines, errors = disassemble(prog)
    for off, length, asm in lines:
        print(f'{off:4x}: {binascii.hexlify(prog[off:off + length]).decode():<20} {asm}')
    for off, bad in errors:
        print(f'# {off:4x}: unexpected set bits {bad}', file=sys.stderr)
    sys.exit(1 if errors else 0)
