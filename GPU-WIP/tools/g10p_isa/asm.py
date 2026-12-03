# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
#
# G10P assembler driven by G10P.xml. The instruction set, field positions,
# lengths and enums all come from the XML; this file only knows how to turn
# the *textual operand kinds* used by the XML into field values and back.
#
# The inverse of the decoder's map_op()+operand(): an operand's Bits ranges
# name instruction bits, and the encoding's bits name positions inside the
# packed operand value v. depositing v through the operand's ranges puts the
# fields back where they belong.

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from isa import isa
import apple


class AsmError(Exception):
    pass


def _deposit_bits(acc, ranges, value):
    """OR `value` into the instruction word through a list of BitRanges."""
    n = 0
    for r in ranges:
        for j in range(r.size):
            if (value >> n) & 1:
                acc |= 1 << (r.start + j)
            n += 1
    return acc


def _deposit_operand(acc, op, v):
    return _deposit_bits(acc, op.bits.ranges, v)


def _case_mod(case, name):
    for m in case.modifiers:
        if m.name == name:
            return m
    return None


def _reg_numbers(token, allow_d=False):
    """Parse rN / rN_rM / drN, with optional $/^ hint and .sx/.abs/.neg."""
    m = re.fullmatch(
        r'([\$\^]?)(d?)'
        r'(r\d+[lh]?(?:_r\d+[lh]?)*)'
        r'((?:\.(?:sx|abs|neg))*)', token)
    if not m:
        raise AsmError(f'bad register operand {token!r}')
    hint, is64, body, rest = m.groups()
    if is64 and not allow_d:
        raise AsmError(f'64-bit pair not allowed here: {token!r}')
    suffixes = [x for x in rest.split('.') if x]
    nums = []
    for part in body.split('_'):
        pm = re.fullmatch(r'r(\d+)([lh]?)', part)
        if not pm:
            raise AsmError(f'bad register operand {token!r}')
        nums.append(int(pm.group(1)))
    return hint, nums, suffixes


def _one_reg(token, allow_d=False):
    hint, nums, suffixes = _reg_numbers(token, allow_d=allow_d)
    if len(nums) != 1:
        raise AsmError(f'expected one register, got {token!r}')
    return hint, nums[0], suffixes


def _mem_regs(token):
    """Parse a memory register list, keeping the 16-bit half suffixes.

    The decoder prints 32-bit vector registers as rN_rM and 16-bit halves as
    rNl_rNh_...; the encoding's size32 bit and the register count both follow
    from that spelling, so they cannot be recovered by _reg_numbers().
    Returns (hint, raw_half_indices, is16, suffixes).
    """
    m = re.fullmatch(
        r'([\$\^]?)(d?)'
        r'(r\d+[lh]?(?:_r\d+[lh]?)*)'
        r'((?:\.(?:sx|abs|neg))*)', token)
    if not m:
        raise AsmError(f'bad memory register operand {token!r}')
    hint, is64, body, rest = m.groups()
    if is64:
        raise AsmError(f'64-bit memory register list not supported: {token!r}')
    suffixes = [x for x in rest.split('.') if x]
    raws = []
    is16 = None
    for part in body.split('_'):
        pm = re.fullmatch(r'r(\d+)([lh]?)', part)
        if not pm:
            raise AsmError(f'bad memory register operand {token!r}')
        num, half = int(pm.group(1)), pm.group(2)
        this16 = half != ''
        if is16 is None:
            is16 = this16
        elif is16 != this16:
            raise AsmError(f'mixed 16/32-bit memory registers {token!r}')
        raws.append(2 * num + (1 if half == 'h' else 0))
    if is16 is None:
        is16 = False
    return hint, raws, is16, suffixes


def _imm_value(token):
    t = token.strip()
    neg = False
    if t.startswith('-'):
        neg = True
        t = t[1:]
    try:
        v = int(t, 0) if t.lower().startswith('0x') else int(t, 10)
    except ValueError:
        raise AsmError(f'bad immediate {token!r}')
    return -v if neg else v


def enum_value(kind, token):
    """Resolve an enum display (or its XML name) to its numeric value."""
    enum = isa.enums[kind]
    for v, val in enum.values.items():
        if val.display == token or val.name == token:
            return v
    # Numeric escape hatch, e.g. "sr80" or "80", and the decoder's "unkN"
    # spelling for an enum value the XML does not name.
    t = token[2:] if token.startswith('sr') else token
    if t.startswith('unk'):
        t = t[3:]
    try:
        return int(t, 0)
    except ValueError:
        raise AsmError(f'unknown {kind} value {token!r}')


def _pack_operand_value(kind, token, ctx):
    """Return (case, v) where v is the packed operand value."""
    enc = isa.encodings[kind]

    if kind in ('dreg', 'dreg16', 'memory', 'membase', 'memindex'):
        if kind == 'memindex':
            # Immediate offset if the operand is not a register.
            try:
                hint, num, suffixes = _one_reg(token)
            except AsmError:
                imm = _imm_value(token)
                for case in enc.cases:
                    if case.kind is not None and case.kind.name in ('imm', 'signed'):
                        v = case.exact.value
                        v = _deposit_bits(v, case.kind.bits.ranges, imm & 0xffff)
                        return case, v
                raise AsmError('no immediate memindex case')
        elif kind == 'membase' and re.fullmatch(r'd?u\d+', token):
            # A uniform base (membase bit 8 = 1, instruction bit 27), printed
            # by the decoder as duN: a 64-bit uniform pair.
            un = int(token.lstrip('du'))
            case = next(c for c in enc.cases
                        if c.kind is not None and c.kind.name == 'uniform')
            v = _deposit_bits(case.exact.value, case.kind.bits.ranges,
                              (2 * un) >> case.kind.shift)
            return case, v
        else:
            hint, nums, suffixes = _reg_numbers(token, allow_d=True)
            if kind == 'memory':
                hint, raws, is16, suffixes = _mem_regs(token)
                stride = 1 if is16 else 2
                want = list(range(raws[0], raws[0] + len(raws) * stride,
                                  stride))
                if raws != want:
                    raise AsmError(f'non-contiguous register list {token!r}')
                num = raws[0]
            else:
                if len(nums) != 1:
                    raise AsmError(f'expected one register, got {token!r}')
                num = nums[0]

        case = enc.cases[0]
        v = case.exact.value

        if kind == 'dreg':
            im = case.kind
            v = _deposit_bits(v, im.bits.ranges, (2 * num) >> im.shift)
        elif kind == 'dreg16':
            im = case.kind
            v = _deposit_bits(v, im.bits.ranges, (2 * num) >> im.shift)
        elif kind == 'memory':
            im = case.kind
            # raws are already 16-bit half indices: r3 -> 6, r3h -> 7.
            v = _deposit_bits(v, im.bits.ranges, num >> im.shift)
            m = _case_mod(case, 'size32')
            if m is None:
                raise AsmError('memory encoding lost its size32 bit')
            v = _deposit_bits(v, m.bits.ranges, 0 if is16 else 1)
            m = _case_mod(case, 'mask')
            if m is not None:
                v = _deposit_bits(v, m.bits.ranges,
                                  (1 << len(raws)) - 1)
        elif kind == 'membase':
            if hint:
                raise AsmError('hints on a base register?')
            im = case.kind
            v = _deposit_bits(v, im.bits.ranges, (2 * num) >> im.shift)
        elif kind == 'memindex':
            im = case.kind
            v = _deposit_bits(v, im.bits.ranges, (2 * num) >> im.shift)
            zx = _case_mod(case, 'zx')
            if zx is not None:
                # .sx means sign-extend (zx = 0); no suffix means zx = 1.
                v = _deposit_bits(v, zx.bits.ranges, 0 if 'sx' in suffixes else 1)
        return case, v

    if kind == 'iaddsrc':
        try:
            hint, num, suffixes = _one_reg(token)
        except AsmError:
            imm = _imm_value(token)
            case = enc.cases[0]
            v = case.exact.value
            v = _deposit_bits(v, case.kind.bits.ranges, imm & 0x3f)
            return case, v

        case = next(c for c in enc.cases if c.kind is not None and
                    c.kind.name == 'reg')
        v = case.exact.value
        im = case.kind
        v = _deposit_bits(v, im.bits.ranges, (2 * num) >> im.shift)
        hintmod = _case_mod(case, 'hint')
        if hintmod is not None:
            hv = 1
            if hint == '$':
                hv = 2
            elif hint == '^':
                hv = 3
            v = _deposit_bits(v, hintmod.bits.ranges, hv)
        return case, v

    raise AsmError(f'no assembler for operand kind {kind!r}')


def _split_args(rest):
    rest = rest.strip()
    if not rest:
        return []
    return [x.strip() for x in rest.split(',')]


def _parse_mnemonic(line):
    line = line.split('#', 1)[0].strip()
    if not line:
        return None, []
    parts = line.split(None, 1)
    return parts[0], _split_args(parts[1] if len(parts) > 1 else '')


def _mod_value(mod, token):
    if mod.kind in isa.enums:
        return enum_value(mod.kind, token)
    if token == mod.display:
        return 1
    if token in ('0', '1'):
        return int(token)
    raise AsmError(f'bad value {token!r} for modifier {mod.name}')


def pack_instruction(instr, args):
    slots = list(instr.dests) + list(instr.sources) + list(instr.immediates)
    mods = [m for m in instr.modifiers if m.name != 'length']

    if len(args) < len(slots):
        raise AsmError(
            f'{instr.display}: expected at least {len(slots)} operands, '
            f'got {len(args)}')

    length = instr.length[-1]
    value = instr.exact.value

    for op, token in zip(slots, args):
        if op.__class__.__name__ == 'Immediate':
            imm = _imm_value(token)
            mask = 0
            for r in op.bits.ranges:
                mask |= ((1 << r.size) - 1) << r.start
            value = (value & ~mask) | _deposit_bits(0, op.bits.ranges, imm >> op.shift)
        else:
            _, v = _pack_operand_value(op.kind, token, {})
            value = _deposit_operand(value, op, v)

    # Remaining arguments are instruction-level modifiers, in any order.
    pending = list(args[len(slots):])
    used = set()
    while pending:
        token = pending.pop(0)
        matched = False
        for i, mod in enumerate(mods):
            if i in used:
                continue
            try:
                mv = _mod_value(mod, token)
            except AsmError:
                continue
            value = _deposit_bits(value, mod.bits.ranges, mv)
            used.add(i)
            matched = True
            break
        if not matched:
            raise AsmError(f'{instr.display}: unexpected operand {token!r}')

    # Unmentioned modifiers take their enum default, if they have one. This is
    # how "mov" keeps the device-proven bit 8 set while "mov ..., alt" clears
    # it to the Apple-corpus variant.
    for i, mod in enumerate(mods):
        if i in used or mod.kind not in isa.enums:
            continue
        for v, val in isa.enums[mod.kind].values.items():
            if val.default:
                value = _deposit_bits(value, mod.bits.ranges, v)
                break

    # Length selection for the (future) multi-length forms.
    if instr.length_spec is not None:
        n = instr.length.index(length)
        value = _deposit_bits(value, instr.length_spec.bits.ranges, n)

    # Exact bits must survive packing.
    if (value & instr.exact.mask) != instr.exact.value:
        raise AsmError(f'{instr.display}: internal packing error (exact bits)')

    leftover = value & ~instr.mask()
    if leftover:
        raise AsmError(
            f'{instr.display}: bits {leftover:#x} not described by the XML')

    return length, value


def assemble_line(line):
    mnemonic, args = _parse_mnemonic(line)
    if mnemonic is None:
        return b''

    if mnemonic == '.hword':
        out = bytearray()
        for a in args:
            out += (_imm_value(a) & 0xffff).to_bytes(2, 'little')
        return bytes(out)

    if apple.table() and mnemonic.startswith('a') and mnemonic[1:].isdigit():
        try:
            out = apple.assemble(mnemonic, args)
        except ValueError as e:
            raise AsmError(str(e))
        if out is not None:
            return out

    if mnemonic == '.word':
        out = bytearray()
        for a in args:
            out += (_imm_value(a) & 0xffffffff).to_bytes(4, 'little')
        return bytes(out)

    candidates = [i for i in isa.instrs.values()
                  if i.display == mnemonic or i.name == mnemonic]
    if not candidates:
        raise AsmError(f'unknown instruction {mnemonic!r}')

    errors = []
    for instr in candidates:
        try:
            length, value = pack_instruction(instr, args)
            return value.to_bytes(length, 'little')
        except AsmError as e:
            errors.append(str(e))

    raise AsmError(f'{mnemonic}: ' + '; '.join(errors))


def assemble(text):
    out = bytearray()
    for lineno, line in enumerate(text.splitlines(), 1):
        try:
            out += assemble_line(line)
        except AsmError as e:
            raise AsmError(f'line {lineno}: {e}')
    return bytes(out)


if __name__ == '__main__':
    text = sys.stdin.read() if len(sys.argv) < 2 else open(sys.argv[1]).read()
    sys.stdout.buffer.write(assemble(text))
