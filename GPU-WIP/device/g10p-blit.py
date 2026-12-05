#!/usr/bin/env python3
"""DEBUG (phone side): show a g10p-ta.py --img-out image on /dev/fb0.

Only visible on the text console: under a Wayland desktop (labwc) the
compositor owns the display; use tools/g10p_img2png.py and open the PNG
in a window instead.

    g10p-blit.py IMG.bin W [SCALE]

The image is W x W 32-bit words. 0xdeadbeef = untouched (drawn dark grey);
anything else is a pixel the fragment shader wrote, 0xff000000 | y << 8 | x.
Each pixel is shown brightened (x, y scaled to 0..255 for red and green, blue
fixed), scaled up SCALE times and centred on the 1080x1920 XRGB8888 screen.
"""
import mmap, os, struct, sys

img, W = sys.argv[1], int(sys.argv[2])
S = int(sys.argv[3]) if len(sys.argv) > 3 else max(1, 1000 // W)
FW, FH, STRIDE = 1080, 1920, 4320
w = struct.unpack('<%dI' % (W * W), open(img, 'rb').read(W * W * 4))
fd = os.open('/dev/fb0', os.O_RDWR)
fb = mmap.mmap(fd, STRIDE * FH)
x0, y0 = (FW - W * S) // 2, (FH - W * S) // 2
for y in range(W):
    row = bytearray()
    for x in range(W):
        v = w[y * W + x]
        if v == 0xdeadbeef:
            px = 0x202020
        else:
            gx, gy = v & 0xff, (v >> 8) & 0xff
            px = (gx * 255 // (W - 1)) << 16 | (gy * 255 // (W - 1)) << 8 | 0xc0
        row += struct.pack('<I', px) * S
    for k in range(S):
        o = (y0 + y * S + k) * STRIDE + x0 * 4
        fb[o:o + len(row)] = row
fb.close()
os.close(fd)
print('shown %dx%d at x%d' % (W, W, S))
