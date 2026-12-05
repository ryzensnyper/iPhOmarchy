#!/usr/bin/env python3
"""Turn a g10p-ta.py --img-out image (W x W 32-bit words) into a PNG.

    g10p_img2png.py IMG.bin W OUT.png [SCALE]

0xdeadbeef = untouched (dark grey). Other words are 0xff000000 | y << 8 | x
as the --frag-prog 4 shader writes them, shown with x -> red and y -> green
brightened to 0..255 and blue 0xc0. No dependencies (zlib + struct).
"""
import struct, sys, zlib

src, W, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
S = int(sys.argv[4]) if len(sys.argv) > 4 else 1
w = struct.unpack('<%dI' % (W * W), open(src, 'rb').read(W * W * 4))
rows = bytearray()
for y in range(W):
    r = bytearray()
    for x in range(W):
        v = w[y * W + x]
        px = (32, 32, 32) if v == 0xdeadbeef else ((v & 0xff) * 255 // (W - 1), ((v >> 8) & 0xff) * 255 // (W - 1), 0xc0)
        r += bytes(px) * S
    rows += (b'\0' + bytes(r)) * S


def chunk(t, d):
    return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))


open(out, 'wb').write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', W * S, W * S, 8, 2, 0, 0, 0))
                      + chunk(b'IDAT', zlib.compress(bytes(rows))) + chunk(b'IEND', b''))
print('%s: %dx%d' % (out, W * S, W * S))
