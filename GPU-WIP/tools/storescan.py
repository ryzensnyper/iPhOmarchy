import struct, sys, glob, os, collections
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
cnt = collections.Counter(); ex = {}
for fn in sorted(glob.glob(os.path.join(D, '*.g10p-o'))):
    t = text(fn)
    if not t: continue
    for i in range(0, len(t) - 7, 2):
        b = t[i:i+8]
        if b[0] & 0x7f != 0x45 or not (b[5] & 0x80): continue
        v = int.from_bytes(b, 'little')
        if (v >> 28) & 3 or (v >> 50) & 3: continue          # G13 constants u3, u5
        if ((v >> 45) & 3) != 2: continue                     # store's u4
        key = ('b26=%d' % ((v >> 26) & 1), 'At=%d' % ((v >> 27) & 1), 'Ot=%d' % ((v >> 24) & 1))
        cnt[key] += 1; ex.setdefault(key, (os.path.basename(fn), b.hex(' ')))
for k, n in cnt.most_common():
    print(n, k, ex[k])
