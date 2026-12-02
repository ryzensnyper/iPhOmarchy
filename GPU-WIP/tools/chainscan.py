# Find Apple G10P loads whose base pair is a register an earlier load wrote.
import struct, sys, glob, os
sys.path.insert(0, os.path.dirname(__file__))
D = sys.argv[1]
def text(fn):
    d = open(fn, 'rb').read()
    if d[:4] != b'\xcf\xfa\xed\xfe': return None
    n = struct.unpack_from('<I', d, 16)[0]; p = 32
    for _ in range(n):
        c, sz = struct.unpack_from('<II', d, p)
        if c == 0x19:
            so = p + 72
            for _ in range(struct.unpack_from('<I', d, p + 64)[0]):
                if d[so:so+16].rstrip(b'\0') == b'__text':
                    size = struct.unpack_from('<Q', d, so + 40)[0]; fo = struct.unpack_from('<I', d, so + 48)[0]
                    return d[fo:fo+size]
                so += 80
        p += sz
def isload(t, i):
    if i + 8 > len(t): return None
    b = t[i:i+8]
    if b[0] & 0x7f != 0x05 or not (b[5] & 0x80) or not (b[5] & 0x40) or b[3] & 0x30: return None
    v = int.from_bytes(b, 'little')
    if not (v >> 26) & 1: return None
    R = ((v >> 10) & 0x3f) | ((v >> 40) & 3) << 6
    rt = (v >> 49) & 1
    A = ((v >> 16) & 0xf) | ((v >> 36) & 0xf) << 4
    at = (v >> 27) & 1
    mask = (v >> 52) & 0xf
    return dict(R=R >> 1 if rt else R / 2, rt=rt, A=A, at=at, mask=mask, g=(v >> 30) & 1)
for fn in sorted(glob.glob(os.path.join(D, '*.g10p-o'))):
    t = text(fn)
    if not t: continue
    loads = [(i, isload(t, i)) for i in range(0, len(t) - 7, 2)]
    loads = [(i, l) for i, l in loads if l]
    for j, (i, l) in enumerate(loads):
        if l['at']: continue
        for i0, l0 in loads[max(0, j - 6):j]:
            if l0['rt'] and l0['mask'] in (3, 7, 15) and l0['R'] == l['A'] and i - i0 < 64:
                print(os.path.basename(fn), hex(i0), t[i0:i0+8].hex(' '), '->', hex(i), t[i:i+8].hex(' '), '| between:', t[i0+8:i].hex(' '))
