#!/usr/bin/env python3
"""Clean UAPI render test for Apple A11 (T8015, G10P) on Orchard Linux powervr.

Submits a full geometry + fragment RGB smooth-shaded triangle render through
the standard drm/imagination ioctls only (no debugfs, no pre/post compute):

  CREATE_VM_CONTEXT -> CREATE_BO / VM_MAP -> CREATE_FREE_LIST ->
  CREATE_HWRT_DATASET -> CREATE_CONTEXT (RENDER) ->
  SUBMIT_JOBS ([GEOMETRY, FRAGMENT]) -> SYNCOBJ_WAIT -> direct pixel readback

Usage:
  g10p-render.py [--size W,H] [--count N] [--out RAW_PATH]
"""
import argparse
import ctypes
import mmap
import os
import struct
import sys
import time
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import g10p_asm as A
import importlib.util

_uapi_spec = importlib.util.spec_from_file_location('uapi', os.path.join(HERE, 'g10p-uapi.py'))
U = importlib.util.module_from_spec(_uapi_spec)
_uapi_spec.loader.exec_module(U)

CREATE_FREE_LIST = (U.IOWR, U.PVR + 0x09, 32)
CREATE_HWRT_DATASET = (U.IOWR, U.PVR + 0x0b, 136)

BO_PM_FW_PROTECT = 1 << 1
CTX_TYPE_RENDER = 0
JOB_TYPE_GEOMETRY = 0
JOB_TYPE_FRAGMENT = 1
GEOM_FLAG_FIRST_LAST = 0x3

# Stream extension headers (pvr_rogue_fwif_stream.h)
EXTHDR_GEOM_G10P = (3 << 29) | 1
EXTHDR_FRAG_G10P = (3 << 29) | 1

# Work BO layout (1 MiB at general + 0x100000)
BO_OFF = 0x100000
BO_SIZE = 0x100000
STREAM = 0x00000
MLIST = 0x10000
MTILE = 0x20000
VHEAP = 0x30000
UNITS = 0x40000
RGN = 0x70000
TAIL = 0x78000
FL38 = 0x84000
FL58 = 0x88000
CSTACK = 0x8c000
SCISSOR = 0xc0000
DBIAS = 0xc4000
PBE_OFF = 0xe4000
VS_POS = 0xe0000
VS_COL = 0xe5000
UNIT_STRIDE = 0x8000
UNIT_SIZE = 1
TERMINATE = 6 << 29


def _f32_div(a, b):
    fa = struct.unpack('<f', struct.pack('<I', a))[0]
    fb = struct.unpack('<f', struct.pack('<I', b))[0]
    q = Fraction(fa) / Fraction(fb)
    near = struct.unpack('<I', struct.pack('<f', float(q)))[0]
    best = None
    for c in (near - 1, near, near + 1):
        fv = struct.unpack('<f', struct.pack('<I', c))[0]
        d = abs(Fraction(fv) - q)
        if best is None or d < best[0] or (d == best[0] and (c & 1) == 0):
            best = (d, c)
    return best[1]


class _CatMap:
    def __init__(self, parts):
        self.parts = parts

    def __len__(self):
        return sum(len(p.map) for p in self.parts)

    def __getitem__(self, sl):
        start, stop, _ = sl.indices(len(self))
        out, off = [], 0
        for p in self.parts:
            n = len(p.map)
            lo, hi = max(start - off, 0), min(stop - off, n)
            if lo < hi:
                out.append(p.map[lo:hi])
            off += n
        return b''.join(out)

    def __setitem__(self, sl, data):
        assert sl == slice(None) and len(data) == len(self)
        off = 0
        for p in self.parts:
            n = len(p.map)
            p.map[:] = data[off:off + n]
            off += n


class SplitBO:
    def __init__(self, dev, vm, addr, size, chunk=0x100000):
        assert addr % chunk == 0
        self.parts = [U.BO(dev, vm, addr + o, min(chunk, size - o)) for o in range(0, size, chunk)]
        self.addr, self.size = addr, size
        self.map = _CatMap(self.parts)


def create_pm_bo(dev, vm, addr, size):
    """Create and map a PM-protected BO (no CPU mapping, required by CREATE_FREE_LIST)."""
    r = dev.ioctl(U.CREATE_BO, struct.pack('<QIIQ', size, 0, 0, BO_PM_FW_PROTECT))
    handle = struct.unpack_from('<I', r, 8)[0]
    dev.ioctl(U.VM_MAP, struct.pack('<IIQIIQQ', vm, 0, addr, handle, 0, 0, size))
    return handle


def pack_geom_stream(vdm_base, ppp_ctrl, te_psg, wclamp, tile_mode, sample_pos,
                     ctx_state, call_stack, units, fl_buf, r64_0, r64_8, r_10130):
    # Main stream: header (8) + 2*u64 (16) + 4*u32 (16) = 40 bytes
    main = struct.pack('<IIQQIIII', 40, 0, vdm_base, 0, ppp_ctrl, te_psg, 0, 0)
    assert len(main) == 40
    # Extension stream: ext_hdr (4) + pad (4) + 13*u64 (104) + u32 (4) = 116 bytes (+4 pad -> 160)
    ext = struct.pack('<IIQQQ2QQ3Q2QQQI',
                      EXTHDR_GEOM_G10P, 0,
                      wclamp, tile_mode, sample_pos,
                      ctx_state[0], ctx_state[1],
                      call_stack,
                      units[0], units[1], units[2],
                      fl_buf[0], fl_buf[1],
                      r64_0, r64_8, r_10130)
    return main + ext


def pack_frag_stream(scissor_base, dbias_base, isp_bgobjvals, tile_mode, bg, sample_pos,
                     isp_rgn, eot, line, tib=0, r_15358=0x1f):
    # Main stream:
    # +0x00: len(376), pad(0)
    # +0x08: 6*u64 (scissor, dbias, oclqry, zlsctl, zls_base, sls_base)
    # +0x38: pbe_word[8][3] (192 B), tpu_border (8 B), pds_bgnd[3] (24 B), pds_pr_bgnd[3] (24 B)
    # +0x130: usc_clear_register[8] (32 B), 10*u32 (40 B: pixel_out_ctrl, bgdepth, bgvals, ...)
    main = bytearray(376)
    struct.pack_into('<IIQQ', main, 0, 376, 0, scissor_base, dbias_base)
    struct.pack_into('<I', main, 0x158, isp_bgobjvals)
    # Extension stream:
    # +0x00: ext_hdr (4) + pad (4)
    # +0x08: tile_mode (Q), bg[2] (2Q), sample_pos (Q), r_15048 (Q), r_15328[4] (4Q),
    #        isp_rgn (Q), r_10038 (Q), units[3] (3Q), eot[2] (2I), line[6] (6I), tib (I), r_15358 (I)
    ext = struct.pack('<IIQ2QQQ4QQQ3Q2I6III',
                      EXTHDR_FRAG_G10P, 0,
                      tile_mode, bg[0], bg[1], sample_pos, 0,
                      0, 0, 0, 0,
                      isp_rgn, 0,
                      0, 0, 0,
                      eot[0], eot[1],
                      *line,
                      tib, r_15358)
    return bytes(main) + ext


def build_scene(buf, code, usc, img_va, W, H, colors):
    base = buf.addr
    tx, ty = (W + 31) // 32, (H + 31) // 32
    mx, my = ((tx + 3) // 4 + 3) & ~3, ((ty + 3) // 4 + 3) & ~3
    term0 = ((tx - 1) << 18) | (ty - 1)

    # Full-target scissor entry 0: {max_x, min_x, max_y, min_y}
    struct.pack_into('<4H', buf.map, SCISSOR, 0x7fff, 0, 0x7fff, 0)

    # Stop-only ESL for background & EOT at code + 0x2000
    bg_eot_esl = 0x2000
    code.map[bg_eot_esl:bg_eot_esl + 2] = struct.pack('<H', 0x0108)
    bg_eot_prog = (2, ((usc + bg_eot_esl) & 0xffffffff) | 4)

    # Vertex shader at code + 0x1000, launched via ESL at code + 0x800
    verts = [(-0.8, -0.8), (0.8, -0.8), (0.0, 0.8)]
    buf.map[VS_POS:VS_POS + 0x3000] = bytes(0x3000)
    buf.map[VS_COL:VS_COL + 0x3000] = bytes(0x3000)
    for i, ((vx, vy), (cr, cg, cb)) in enumerate(zip(verts, colors)):
        struct.pack_into('<f', buf.map, VS_POS + 4 * i, vx)
        struct.pack_into('<f', buf.map, VS_POS + 0x1000 + 4 * i, vy)
        struct.pack_into('<f', buf.map, VS_POS + 0x2000 + 4 * i, 0.5)
        struct.pack_into('<f', buf.map, VS_COL + 4 * i, cr)
        struct.pack_into('<f', buf.map, VS_COL + 0x1000 + 4 * i, cg)
        struct.pack_into('<f', buf.map, VS_COL + 0x2000 + 4 * i, cb)

    vk = A.iadd_imm(6, 5, 0) + A.wait(4)
    vk += A.addr(8, base + VS_POS) + A.wait(2) + A.load32(2, 8, 6) + A.wait(8)
    vk += A.addr(8, base + VS_POS + 0x1000) + A.wait(2) + A.load32(1, 8, 6) + A.wait(8)
    vk += A.addr(8, base + VS_POS + 0x2000) + A.wait(2) + A.load32(0, 8, 6) + A.wait(8)
    vk += A.mov(3, 0x3f800000) + A.wait(4)
    vk += struct.pack('<8H', 0x1901, 0x8043, 0x1101, 0x8040, 0x0901, 0x8041, 0x0101, 0x8042)
    vk += A.addr(8, base + VS_COL) + A.wait(2) + A.load32(2, 8, 6) + A.wait(8)
    vk += A.addr(8, base + VS_COL + 0x1000) + A.wait(2) + A.load32(1, 8, 6) + A.wait(8)
    vk += A.addr(8, base + VS_COL + 0x2000) + A.wait(2) + A.load32(0, 8, 6) + A.wait(8)
    vk += A.mov(3, 0x3f800000) + A.wait(4)
    vk += struct.pack('<9H', 0x1101, 0x8044, 0x0901, 0x8045, 0x0101, 0x8046, 0x1981, 0x8047, 0x0108)
    code.map[0x1000:0x1000 + len(vk)] = vk
    vls = (0x1001f | (((usc + 0x1000) & 0xffffffff) >> 6) << 38)
    vls = (vls & ~0xf0) | (2 << 4)
    code.map[0x800:0x80a] = struct.pack('<QH', vls, 0x0108)
    code.map[0:2] = struct.pack('<H', 0x0108)

    # PBE descriptor at buf + PBE_OFF (RGBA8 UNORM linear)
    assert (W * 4) % 16 == 0, 'PBE linear stride must be a multiple of 16 bytes'
    pbe_w0 = (2 | (0x28 << 5) | (0 << 15) | (1 << 17) | (2 << 19) | (3 << 21)
              | ((W - 1) << 23) | ((H - 1) << 37))
    pbe_w1 = ((img_va >> 4) & ((1 << 36) - 1)) | ((W * 4 - 16) << 40)
    struct.pack_into('<3Q', buf.map, PBE_OFF, pbe_w0, pbe_w1, 0)

    # Linear 4-channel CF bindings at code + 0x2f00
    struct.pack_into('<2I', code.map, 0x2f00, 0x00000405, 0x0000010f)

    # Fragment shader at code + 0x2840, launched via USC Texture 0x17 + LoadShader at code + 0x2800
    fe = 0x2800
    iter_op = struct.pack('<Q', 0x0000000080002211)  # iter 4ch r4..r7, cf0 (ch&3=0 -> 4ch)
    img_wr = struct.pack('<Q', 0x31 | (1 << 8) | (8 << 10) | (0x09 << 24) | (0xf << 44) | (2 << 48))
    fk = A.get_sr(0, 80) + A.get_sr(1, 81) + A.wait(4) + iter_op + A.wait(8) + img_wr + A.wait(4) + A.end()
    code.map[fe + 0x40:fe + 0x40 + len(fk)] = fk
    fls = (0x1001f | (((usc + fe + 0x40) & 0xffffffff) >> 6) << 38)
    fls = (fls & ~0xf0) | (2 << 4)
    usc_tex = 0x17 | (0 << 8) | (1 << 20) | (((base + PBE_OFF) >> 2) << 26)
    code.map[fe:fe + 18] = struct.pack('<QQH', usc_tex, fls, 0x0108)

    # PPP blocks + VDM stream at buf + STREAM
    fv = struct.unpack('<6I', struct.pack('<6f', W / 2.0, W / 2.0, H / 2.0, -H / 2.0, 0.0, 1.0))
    fe_va = usc + fe
    blks = [
        [0xc0, 0x12, (fe_va & 0xffffffc0) | 8, (usc + 0x2f00) & 0xffffffff, 1],
        [0x20000, 0x10000],
        [0x1f, 0x40000, 0x002e0f00, 0x0e000000, 0x002e0f00, 0x0e000000],
        [0xc00, tx - 1, ty - 1, *fv],
        [0x210000, 0x1e3ce508, 0x4a0],
        [0x20, 0],
        [0xc0000, 0x40000, 0],
        [0x02000000, term0, 0],
    ]
    pre, off = [], 0x100
    for b in blks:
        struct.pack_into('<%dI' % len(b), buf.map, STREAM + off, *b)
        ba = base + STREAM + off
        pre.append([len(b) << 8 | (ba >> 32), ba & 0xffffffff])
        off += (len(b) * 4 + 0x3f) & ~0x3f

    vs_tok = [0x48004000, 2, (usc + 0x800) & 0xffffffc0, 8]
    sw = sum(pre[:-1], []) + vs_tok + [0x6e440000 | (6 << 8), 3, 0, 0, 0xaa] + pre[-1] + [TERMINATE]
    assert len(sw) * 4 <= 0x100
    struct.pack_into('<%dI' % len(sw), buf.map, STREAM, *sw)

    w32 = struct.unpack('<I', struct.pack('<f', float(W)))[0]
    h32 = struct.unpack('<I', struct.pack('<f', float(H)))[0]
    line = [
        _f32_div(0x3e89309c, w32), _f32_div(0x3e89309c, h32),
        _f32_div(0x3fddb3d9, w32), _f32_div(0x3fddb3d9, h32),
        struct.unpack('<I', struct.pack('<f', float(W) * 16.0))[0],
        struct.unpack('<I', struct.pack('<f', float(H) * 16.0))[0],
    ]
    units = [(base + UNITS + i * UNIT_STRIDE) | (UNIT_SIZE << 1) | 1 for i in range(3)]
    isp_rgn = (5 * mx * my) >> 2

    geom_cmd = pack_geom_stream(
        vdm_base=base + STREAM,
        ppp_ctrl=2,
        te_psg=0x20000,
        wclamp=0x1e3ce5081e3ce508,
        tile_mode=0xa000,
        sample_pos=0x88,
        ctx_state=(0, 0),
        call_stack=base + CSTACK,
        units=units,
        fl_buf=(base + FL38, base + FL58),
        r64_0=0,
        r64_8=1,
        r_10130=0x88,
    )
    frag_cmd = pack_frag_stream(
        scissor_base=0,
        dbias_base=0,
        isp_bgobjvals=0x300,
        tile_mode=0xa000,
        bg=bg_eot_prog,
        sample_pos=0x88,
        isp_rgn=isp_rgn,
        eot=bg_eot_prog,
        line=line,
    )
    return geom_cmd, frag_cmd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--size', default='256,256', help='W,H (default 256,256; W*4 must be a multiple of 16)')
    ap.add_argument('--count', type=int, default=1, help='number of back-to-back frames to render')
    ap.add_argument('--quiet', action='store_true', help='print only boundary frames and summary')
    ap.add_argument('--out', default='', help='save last frame raw RGBA8 bytes to this path')
    a = ap.parse_args()
    W, H = (int(x, 0) for x in a.size.split(','))
    assert W > 0 and H > 0 and (W * 4) % 16 == 0

    dev = U.Dev(U.render_node())
    H_info = U.heaps(dev)
    usc, gen = H_info[U.HEAP_USC_CODE][0], H_info[U.HEAP_GENERAL][0]
    vm = struct.unpack_from('<I', dev.ioctl(U.CREATE_VM_CONTEXT, bytes(8)))[0]

    code = U.BO(dev, vm, usc, U.PAGE)
    buf = U.BO(dev, vm, gen + BO_OFF, BO_SIZE)
    isz = (W * H * 4 + 0x3fff) & ~0x3fff
    img_va = gen + 0x400000
    img = SplitBO(dev, vm, img_va, isz) if isz > 0x100000 else U.BO(dev, vm, img_va, isz)

    # Free list & MList: both must live in PM-protected (non-CPU-mappable) BOs
    fl_pages = 256
    fl_va = gen + 0x300000
    mlist_va = gen + 0x310000
    create_pm_bo(dev, vm, fl_va, U.PAGE)
    create_pm_bo(dev, vm, mlist_va, 0x10000)
    r = dev.ioctl(CREATE_FREE_LIST, struct.pack('<QIIIIII', fl_va, fl_pages, fl_pages, 0, 0, vm, 0))
    fl_handle = struct.unpack_from('<I', r, 28)[0]

    # HWRT dataset
    base = buf.addr
    hwrt_args = struct.pack('<QIIQQ' + 'QQQ' * 2 + 'II' + '12I',
                            base + TAIL, 0x8000, 1, base + VHEAP, 0,
                            mlist_va, base + MTILE, base + RGN,
                            mlist_va, base + MTILE, base + RGN,
                            fl_handle, fl_handle,
                            W, H, 1, 1,
                            0, 0, 0, 0, 0, 0,
                            0, 0)
    r = dev.ioctl(CREATE_HWRT_DATASET, hwrt_args)
    hwrt_handle = struct.unpack_from('<I', r, 132)[0]

    # Render context
    r = dev.ioctl(U.CREATE_CONTEXT, struct.pack('<IIiIQIIQ', CTX_TYPE_RENDER, 0, 0, 0, 0, 0, vm, base + CSTACK))
    rctx = struct.unpack_from('<I', r, 12)[0]

    palettes = [
        [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)],
        [(0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)],
        [(0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)],
    ]

    for frame in range(a.count):
        colors = palettes[frame % len(palettes)]
        img.map[:] = b'\xef\xbe\xad\xde' * (isz // 4)
        geom_cmd, frag_cmd = build_scene(buf, code, usc, img_va, W, H, colors)
        gbuf = ctypes.create_string_buffer(geom_cmd, len(geom_cmd))
        fbuf = ctypes.create_string_buffer(frag_cmd, len(frag_cmd))

        so_geom = struct.unpack_from('<I', dev.ioctl(U.SYNCOBJ_CREATE, bytes(8)))[0]
        so_frag = struct.unpack_from('<I', dev.ioctl(U.SYNCOBJ_CREATE, bytes(8)))[0]
        gsync = ctypes.create_string_buffer(struct.pack('<IIQ', so_geom, U.SYNC_SIGNAL, 0), 16)
        fsync = ctypes.create_string_buffer(struct.pack('<IIQIIQ',
                                                        so_geom, 0, 0,
                                                        so_frag, U.SYNC_SIGNAL, 0), 32)
        jobs = ctypes.create_string_buffer(
            struct.pack('<IIIIQIIQII', JOB_TYPE_GEOMETRY, rctx, GEOM_FLAG_FIRST_LAST,
                        len(geom_cmd), ctypes.addressof(gbuf), 16, 1, ctypes.addressof(gsync),
                        hwrt_handle, 0) +
            struct.pack('<IIIIQIIQII', JOB_TYPE_FRAGMENT, rctx, 0,
                        len(frag_cmd), ctypes.addressof(fbuf), 16, 2, ctypes.addressof(fsync),
                        hwrt_handle, 0),
            96)

        t0 = time.monotonic()
        dev.ioctl(U.SUBMIT_JOBS, struct.pack('<IIQ', 48, 2, ctypes.addressof(jobs)))
        hs = ctypes.c_uint32(so_frag)
        deadline = time.clock_gettime_ns(time.CLOCK_MONOTONIC) + 5_000_000_000
        dev.ioctl(U.SYNCOBJ_WAIT, struct.pack('<QqIIIIQ', ctypes.addressof(hs), deadline, 1, 0, 0, 0, 0))
        ms = (time.monotonic() - t0) * 1e3

        raw = img.map[:W * H * 4]
        px = struct.unpack_from('<%dI' % (W * H), raw, 0)
        hit = [j for j, v in enumerate(px) if v != 0xdeadbeef]
        bad_a = sum(1 for j in hit if (px[j] >> 24) != 0xff)
        # Sample centroid and near-corners
        def rgba(x, y):
            v = px[y * W + x]
            return (v & 0xff, (v >> 8) & 0xff, (v >> 16) & 0xff, (v >> 24) & 0xff)

        cx, cy = W // 2, int(H * 0.633)
        bl = rgba(int(W * 0.11), int(H * 0.89))
        br = rgba(int(W * 0.89), int(H * 0.89))
        top = rgba(W // 2, int(H * 0.11))
        ctr = rgba(cx, cy)
        if not a.quiet or frame < 3 or frame >= a.count - 2 or 126 <= frame <= 130 or 254 <= frame <= 258:
            print('frame %d/%d (%dx%d): %.1f ms, %d px, bad_a=%d, BL=%s BR=%s TOP=%s CTR=%s'
                  % (frame + 1, a.count, W, H, ms, len(hit), bad_a, bl, br, top, ctr), flush=True)
        if not hit or bad_a:
            rgn_nz = sum(1 for v in struct.unpack_from('<2048I', buf.map, RGN) if v)
            mt_nz = sum(1 for v in struct.unpack_from('<2048I', buf.map, MTILE) if v)
            print('  diag: rgn_nz=%d mtile_nz=%d' % (rgn_nz, mt_nz), flush=True)
            return 1
        if frame == a.count - 1 and a.out:
            open(a.out, 'wb').write(raw)
            print('saved %s (%d bytes)' % (a.out, len(raw)), flush=True)

    if a.quiet:
        print('PASS: %d/%d frames (%dx%d) rendered cleanly' % (a.count, a.count, W, H), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
