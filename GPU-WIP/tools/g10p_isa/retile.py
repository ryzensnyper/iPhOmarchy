#!/usr/bin/env python3
# Copyright 2026 the iPhOmarchy GPU tooling authors
# SPDX-License-Identifier: MIT
#
# Re-tile a G10P corpus with the device-proven lengths fixed.
#
# The older project model ("every instruction is 6 bytes") is wrong for the
# forms the device proved: get_sr is 4, load/store are 8 (or 6), wait is 2 and
# the terminators are 2.  This tool walks a corpus with lengths.length_of(),
# which encodes those forms, and reports what actually happens:
#
#   * how many objects tile exactly from word 0 to the end;
#   * the length distribution;
#   * how many words the XML can decode, and how many fall back to .hword;
#   * whether branch words start an instruction and whether their targets
#     land on one.
#
# A corpus object is either a raw code blob (*.bin) or an iOS Mach-O GPU
# object (*.g10p-o, taking __TEXT,__text).  Extracted Apple code is local
# scratch only; this tool never writes it anywhere.
#
# Usage: retile.py CORPUS_DIR [--json OUT] [--verbose]

import collections
import glob
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import disasm
import lengths


MACHO_MAGIC = b'\xcf\xfa\xed\xfe'


def macho_text(path):
    with open(path, 'rb') as f:
        d = f.read()
    if d[:4] != MACHO_MAGIC:
        return None
    ncmds = struct.unpack_from('<I', d, 16)[0]
    p = 32
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<II', d, p)
        if cmd == 0x19:                      # LC_SEGMENT_64
            nsects = struct.unpack_from('<I', d, p + 64)[0]
            so = p + 72
            for _ in range(nsects):
                sect = d[so:so + 16].rstrip(b'\0')
                seg = d[so + 16:so + 32].rstrip(b'\0')
                ssize = struct.unpack_from('<Q', d, so + 40)[0]
                foff = struct.unpack_from('<I', d, so + 48)[0]
                if seg == b'__TEXT' and sect == b'__text' and ssize:
                    return d[foff:foff + ssize]
                so += 80
        p += size
    return None


def load_corpus(path):
    """Return [(name, bytes)] for every object in a directory."""
    objs = []
    for fn in sorted(glob.glob(os.path.join(path, '*.bin'))):
        with open(fn, 'rb') as f:
            objs.append((os.path.basename(fn), f.read()))
    for fn in sorted(glob.glob(os.path.join(path, '*.g10p-o'))):
        blob = macho_text(fn)
        if blob:
            objs.append((os.path.basename(fn), blob))
    return objs


def frame(words):
    """Frame `words` with the length model.  Returns [(start, length)]."""
    n = len(words)
    seq = []
    p = 0
    while p < n:
        w = words[p]
        if lengths.is_forced_start(w):
            ln = lengths.length_of(words, p)
            ln = max(2, min(ln, 2 * (n - p)))
            seq.append((p, ln))
            p += ln // 2
            continue

        # Do not let an unknown form swallow the next forced start.
        nb = n
        for q in range(p + 1, n):
            if lengths.is_forced_start(words[q]):
                nb = q
                break
        ln = lengths.length_of(words, p)
        if p + ln // 2 > nb:
            ln = 2 * (nb - p)
        if ln <= 0:
            ln = 2
        seq.append((p, ln))
        p += ln // 2
    return seq


def target_of(words, p, op):
    """Branch target word index (or None) for a branch at word p."""
    field = lengths.BRANCH_OFFSET_WORD.get(op)
    if field is None or p + field >= len(words):
        return None
    off = words[p + field]
    if off & 0x8000:
        off -= 0x10000
    if off == 0:
        return p
    return p + off // 2


def analyse(name, blob):
    words = list(struct.unpack('<%dH' % (len(blob) // 2), blob))
    seq = frame(words)
    starts = {p for p, _ in seq}
    covered = sum(ln for _, ln in seq)

    # XML coverage: walk the same bytes with the data-driven decoder.
    lines, errors = disasm.disassemble(blob)
    opaque = sum(1 for _, _, text in lines if text.startswith('.hword'))
    known_bytes = len(blob) - 2 * sum(
        text.count('0x') for _, _, text in lines if text.startswith('.hword'))

    branches = 0
    branch_starts = 0
    hits = 0
    for p, _ in seq:
        op = words[p]
        if op not in lengths.BRANCH:
            continue
        branches += 1
        branch_starts += 1
        t = target_of(words, p, op)
        if t is not None and 0 <= t < len(words) and t in starts:
            hits += 1

    return {
        'name': name,
        'bytes': len(blob),
        'words': len(words),
        'units': len(seq),
        'tiled': covered == len(blob),
        'tiled_bytes': covered,
        'xml_known_bytes': known_bytes,
        'opaque_units': opaque,
        'errors': len(errors),
        'branches': branches,
        'branch_targets': hits,
        'lengths': dict(collections.Counter(ln for _, ln in seq)),
    }


def main():
    path = None
    out_json = None
    verbose = False
    argv = sys.argv[1:]
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--json':
            out_json = argv[i + 1]
            i += 2
        elif a in ('--verbose', '-v'):
            verbose = True
            i += 1
        elif a.startswith('-'):
            print(f'unknown option {a}', file=sys.stderr)
            sys.exit(2)
        else:
            path = a
            i += 1
    if path is None:
        print('usage: retile.py CORPUS_DIR [--json OUT] [--verbose]',
              file=sys.stderr)
        sys.exit(2)

    objs = load_corpus(path)
    if not objs:
        print(f'{path}: no *.bin or *.g10p-o objects', file=sys.stderr)
        sys.exit(2)

    results = [analyse(name, blob) for name, blob in objs]

    total_bytes = sum(r['bytes'] for r in results)
    total_words = sum(r['words'] for r in results)
    tiled = sum(1 for r in results if r['tiled'])
    known = sum(r['xml_known_bytes'] for r in results)
    branches = sum(r['branches'] for r in results)
    hits = sum(r['branch_targets'] for r in results)
    lens = collections.Counter()
    for r in results:
        lens.update(r['lengths'])

    print(f'objects: {len(results)}  ({tiled} tile exactly)')
    print(f'bytes:   {total_bytes}  words: {total_words}')
    print(f'XML:     {known}/{total_bytes} bytes decoded '
          f'({100.0 * known / total_bytes:.1f}%)')
    print(f'branches: {branches} at an instruction start; '
          f'{hits}/{branches} targets on one')
    print('lengths:', ', '.join(f'{ln}B x{c}' for ln, c in
                                sorted(lens.items())))
    for r in results:
        mark = 'ok ' if r['tiled'] else 'BAD'
        print(f'  {mark} {r["name"][:56]:<56} {r["bytes"]:6d} B  '
              f'{r["units"]:5d} units  {r["opaque_units"]:5d} opaque')

    if out_json:
        with open(out_json, 'w') as f:
            json.dump({
                'model': 'device-proven lengths fixed; '
                         'unknown opcodes 6 bytes',
                'objects': len(results),
                'objects_tiled': tiled,
                'bytes': total_bytes,
                'words': total_words,
                'xml_known_bytes': known,
                'lengths': {f'{k}B': v for k, v in sorted(lens.items())},
                'branches': branches,
                'branch_targets_on_start': hits,
                'files': results,
            }, f, indent=1, sort_keys=True)
        print(f'wrote {out_json}')


if __name__ == '__main__':
    main()
