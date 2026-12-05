#!/usr/bin/env python3
"""DEBUG (phone side): Phase 2.2 step 2, one real geometry (TA) job.

Holds a GPU VM open, runs one checked compute job in it (so the driver
switches the GPU to this VM), then hands the DEBUG module (debugfs
apple_g10p_render, "TAJ1" record) the register values of a geometry job
whose buffers all live in one mapped 1 MiB buffer object:

    +0x00000  VDM control stream: stream terminate (block type 6 << 29)
    +0x10000  PM macrotile list   (PM slot +0xa0)
    +0x20000  PM macrotile array  (PM slot +0xa8)
    +0x30000  PM VHEAP table      (PM slot +0xb0)
    +0x40000  per-unit buffers, 0x8000 apart (cmd +0x88)
    +0x70000  region headers      (regs64[2])
    +0x78000  tail pointers       (regs64[3])
    +0x80000  free-list stack: PM page numbers (parameter buffer pa >> 12)
    +0x84000  free list +0x38 buffer, +0x88000 free list +0x58 buffer
    +0x8c000  VDM call stack      (regs64[9], A10 0x418)
    +0x90000/+0x98000 regs64[6]/[7] buffers (--ctx-bufs)

The stream is the A10's geometry-only ending: a PPP state block pointing at
{state header, TERMINATE0 = last tile column/row, TERMINATE1}, then VDM
STREAM_TERMINATE; register values are the A10 self-test's 64x64 target
mapped onto the G10P StartTA layout. The free list's pages are the DEBUG
module's 1 MiB parameter buffer (debugfs apple_g10p_pb).

Each buffer has its own offset, so a GPU fault's address names the field.
Reads back the job's result from dmesg (the driver logs it).

    g10p-ta.py [--zero-units] [--no-fl] [--bare-stream] [--ctx-bufs]
               [--frag | --frag-regs] [--dump]

--frag adds a fragment job on the same PM slot and free list, all its
registers 0 (as the step-1 fragment job); --frag-regs gives it 32x32 tiles
(0x10008), the macrotile size (0x15378) and the region headers (0x15310,
kext descriptor +0x438 & ~0xf). --bg-eot (with --frag-regs) also points the
background (r64[12]/[13] = 0x15328/0x15330) and end-of-tile (r64[14]/[15] =
0x15338/0x15340) programs at a stop-only ESL program (0x0108) at code +0x2000:
header 2, data = ESL address | 4 (AGXMetalA11 BackgroundObjectProgramVariant
ctor 0x209e081a8..: the compute formula with 2 for few temps).
"""
import argparse, importlib.util, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location('probe', os.path.join(HERE, 'g10p-probe.py'))
P = importlib.util.module_from_spec(_s); _s.loader.exec_module(P)
U, A = P.U, P.A

BO_OFF = 0x100000          # from the general heap base
BO_SIZE = 0x100000
def _f32_div(a, b):
    """IEEE round-to-nearest-even f32 division of two f32 bit patterns.

    The kext computes the six line-rasterisation constants with
    `fdiv s1, s1, s0` on f32 operands (kext 0x43dc4/0x43dd8/0x43e00/0x43e14),
    so a Python f64 division can differ in the last bits (0x...0a3 vs the
    kext's 0x...09c at W = 64). Verified to reproduce the kext constants.
    """
    from fractions import Fraction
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


STREAM, MLIST, MTILE, VHEAP, UNITS, RGN, TAIL = (0x0, 0x10000, 0x20000, 0x30000,
                                                0x40000, 0x70000, 0x78000)
STACK, FL38, FL58, CSTACK, CTX0, CTX1 = 0x80000, 0x84000, 0x88000, 0x8c000, 0x90000, 0x98000
PB_SIZE, PM_PAGE = 0x100000, 0x1000
UNIT_STRIDE, UNIT_SIZE = 0x8000, 1
TERMINATE = 6 << 29


def debugfs_file():
    root = '/sys/kernel/debug/dri'
    for d in sorted(os.listdir(root)):
        f = os.path.join(root, d, 'apple_g10p_render')
        if os.path.exists(f):
            return f
    raise SystemExit('no apple_g10p_render (DEBUG module not loaded?)')


def parameter_buffer(f):
    return int(open(os.path.join(os.path.dirname(f), 'apple_g10p_pb')).read(), 16)


def pbe_descriptor(width, height, sample_size_b=4, channels=4, fmt4=0,
                   stride_b=None, va=0):
    """AGXMetalA11 PBEStateEncoderGen4<kAGXRevG10>::StateFields (24 bytes).

    Decoded from the ctor at 0x209d45004 (KB D1 ninth session 4.1); the
    field positions match the G11 24-byte PBE struct in Mesa's cmdbuf.xml.
    Returns word0, word1, word2 as three 32-bit parts of a 64-bit little
    endian payload: [w0, w1_lo, w1_hi, w2_lo, w2_hi].  Only the fields this
    tree can justify are set: dimension 2 (2D), channels 4 (RGBA), width-1,
    height-1, the buffer VA >> 4 and the stride/16 - 1.
    """
    assert 1 <= width <= 16384 and 1 <= height <= 16384
    stride_b = stride_b or width * sample_size_b
    assert stride_b % 16 == 0, 'stride must be a multiple of 16 bytes'
    w0 = 2 | (channels & 0x7f) << 5 | (fmt4 & 0x7) << 12
    w0 |= ((width - 1) & 0x3fff) << 23 | ((height - 1) & 0x3fff) << 37
    w1 = ((va >> 4) & 0xffffffffff) << 0 | ((stride_b // 16 - 1) & 0xffff) << 44
    return [w0 & 0xffffffff, w1 & 0xffffffff, (w1 >> 32) & 0xffffffff,
            (va >> 4) & 0xffffffff, ((va >> 4) >> 32) & 0xffffffff]


def make_parser():
    ap = argparse.ArgumentParser()

    ap.add_argument('--zero-units', action='store_true', help='leave the unit entries 0')
    ap.add_argument('--no-fl', action='store_true', help='no free list (as step 2 round 1)')
    ap.add_argument('--bare-stream', action='store_true', help='stream = STREAM_TERMINATE only')
    ap.add_argument('--ctx-bufs', action='store_true', help='regs64[6]/[7] -> zeroed buffers')
    ap.add_argument('--frag', action='store_true', help='then a fragment job, registers 0')
    ap.add_argument('--frag-regs', action='store_true', help='then a fragment job with tile/region regs')
    ap.add_argument('--own-slot', action='store_true', help='fragment job keeps its own PM slot')
    ap.add_argument('--own-fl', action='store_true', help='fragment job keeps its own free list')
    ap.add_argument('--frag-units', action='store_true', help='fragment per-unit buffers at +0xa0000')
    ap.add_argument('--bg-eot', action='store_true', help='with --frag-regs: stop-only bg/EOT programs')
    ap.add_argument('--bg-eot-ls', action='store_true', help='ESL launches a stop shader (LoadShader + stop)')
    ap.add_argument('--frag-tags', action='store_true', help='unknown fragment regs64 = unmapped tags 0x7i000000')
    ap.add_argument('--frag-bufs', default='', help='comma list of regs64 slots given zeroed 16 KiB buffers at +0xc0000')
    ap.add_argument('--tag-rgn', action='store_true', help='with --frag-tags: tag r64[10] too')
    ap.add_argument('--fbuf-pattern', action='store_true', help='fill the first --frag-bufs buffer with u64 tags 0x60000000+offset')
    ap.add_argument('--progs', action='store_true', help='bg program -> r64[1]/[2] (0x15368/70), EOT -> r32[0]/[1] (0x15378/80)')
    ap.add_argument('--prog-tags', action='store_true', help='with --progs: data words -> unmapped 0x70000004 (bg) / 0x71000004 (eot)')
    ap.add_argument('--geom', action='store_true', help='kext geometry (0x43f60/0x43c88): TA r64[4]=0xa000 r64[5]=0x88, 3D r32[2..8], r64[3]=0x88')
    ap.add_argument('--vheap-tags', action='store_true', help='fill the PM VHEAP table and region headers/tails with tags')
    ap.add_argument('--r17', type=lambda x: int(x, 0), help='0x16048 value ("buf" offsets: >=0x1000 means base+off>>2)')
    ap.add_argument('--f32-tags', action='store_true', help='tag zero 32-bit fragment registers 9,10,11,14')
    ap.add_argument('--pm-tags', action='store_true', help='kernel tags zero PM slot state words before the fragment job (flags|8)')
    ap.add_argument('--pm-copy', type=int, default=0, help='1: copy TA PM catalogue set to the zero sets (flags|16), 2: move it (flags|32)')
    ap.add_argument('--pb-tags', action='store_true', help='kernel tags empty parameter-buffer pages before the fragment job (flags|64)')
    ap.add_argument('--pb-tags2', action='store_true', help='second PB tag pattern page<<24|index<<8|0x11 (flags|64|128)')
    ap.add_argument('--pb-fill', type=lambda x: int(x, 0), help='fill empty PB pages with this word (low 16 bits must be 0; flags|64|256)')
    ap.add_argument('--s3d-flags', type=int, default=0, help='bit0: Start3D +0x54 = 1 (flags|512), bit1: +0x50 = 1 (flags|1024)')
    ap.add_argument('--r18', type=lambda x: int(x, 0), help='0x10038 value (kext: 0x100/0x200 | 0x40/0x80 | byte << 16; 0 = both clear)')
    ap.add_argument('--r16-rgn', action='store_true', help='0x16040 = the geometry region headers (base+RGN)')
    ap.add_argument('--eot2', type=int, default=0, help='second EOT pair r64[4]/[5] (0x15108/0x15100, us+0x518/0x520): 1 = prog, 2 = swapped')
    ap.add_argument('--all-prog-tags', action='store_true', help='every program data word (r64 2,4,5,13,15 and r32 1) -> unmapped tag')
    ap.add_argument('--r16-mtile', action='store_true', help='0x16040 = the geometry mtile array (base+MTILE)')
    ap.add_argument('--post-compute', action='store_true', help='a checked compute job in this VM after the render (PM write-back lands)')
    ap.add_argument('--eot-store', nargs='?', const='flag', default=0, help='EOT program launches a store shader: bare flag stores 0x33333333 to out+0x100 (as before); W = store a pixel word per pixel (0xff000000|y<<8|x at index sr81<<sh+sr80) to the 1 MiB image BO at general+0x400000 (W*W*4 <= 1 MiB, checked; W a power of 2), save with --img-out')
    ap.add_argument('--rt-apple', default='', help='W,H: every size-dependent register from the kext formulas (kb "Render targets ... 2026-12-05" §1: PPP_SCREEN, TE_SCREEN, TE_MTILE1/2, stride, f32[8], f64[17], the six line floats with exact f32 division); --r32/--f32/--f64/--set still win; needs --frag-regs for the fragment side')
    ap.add_argument('--rt-apple2', default='', help='W,H: the corrected macrotile values (kext 0x43f60 = upstream pvr_hwrt.c: mtile = round_up(ceil(tiles/4),4); TE_MTILE1/2 = m<<18|2m<<10|3m; f32[8] = m_x<<16|m_y; stride = m_x*m_y; f64[17] = (5*m_x*m_y)>>2) plus the same PPP_SCREEN/TE_SCREEN/floats as --rt-apple; applied after --rt-apple, loses to --r32/--f32/--f64/--set')
    ap.add_argument('--rt-apple3', default='', help='W,H: --rt-apple2 plus a full non-square target: the clip+viewport block uses W,H instead of a.rt, and TERMINATE0 = (ceil(W/32)-1)<<18 | (ceil(H/32)-1) when --term is absent. Additive: --rt-apple2 alone keeps its old clip/viewport and TERMINATE0')
    ap.add_argument('--bg-store', action='store_true', help='background program launches a shader that stores 0x44444444 to buf+0xf0010')
    ap.add_argument('--set', default='', help='register overrides, e.g. f32:9=0x300,f64:7=0x300')
    ap.add_argument('--eot-sr', action='store_true', help='EOT shader: buf[0xe0000 + sr48*4] = sr0, buf[0xe8000 + sr48*4] = sr80')
    ap.add_argument('--bg-sr', action='store_true', help='background shader: C[sr0] = sr1+0x20, D[sr1] = sr0+0x20 at buf+0xe4000/0xec000; enables bg')
    ap.add_argument('--count', action='store_true', help='EOT and bg shaders increment counters at buf+0xf0100 / +0xf0200 (load/add/store); enables bg')
    ap.add_argument('--ls-or', type=lambda x: int(x, 0), default=0, help='OR into probe LoadShader words (fragment transform, e.g. 0x100040100); --ls-or 0x100211e10 = the G11 tilebuffer word for a 32x32 RGBA8 tick: bit 8, tile bytes 0x10<<16, layout 47<<26, 4 B/px at 35:32 (D1 nine)')
    ap.add_argument('--pbe-desc', default='', help='with --frag-prog 4 and --ppp apple: replace fragment block word 1 with the AGXMetalA11 G10 24-byte PBE descriptor (kb D1 nine 4.1): WIDTH,HEIGHT[,CAPTURE] - width-1/height-1 from --img-big or --img, capture = a 24-byte probe buffer on --eot-pbe instead of the image VA>>4')
    ap.add_argument('--pbe-capture', action='store_true', help='with --pbe-desc: put a 24-byte capture buffer (buf+0xe0200) in the descriptor\'s VA field instead of the image, and set --eot-pbe; --img-big gives a read-back image')
    ap.add_argument('--eot-pbe', type=int, nargs='?', const=1, default=None, metavar='SHAPE', help='an EOT probe in the B1 kernel shape: 0 = B1 exactly (no A.end); 1 = + A.end (default); 2 = 1 + round 9 mov-ed index; 3 = the EOT programme in fragment block word 1/2, a colour store to buf+0x300 (use with --frag-prog 4)')
    ap.add_argument('--eot-colour', action='store_true', help='with --bg-eot --progs: every per-tile program (bg, EOT) writes r3 = 0xff000000 | y << 8 | x to a zeroed 0x20000-byte block 0x02000000 (a read keeps a store from being optimised away); then reads block 0x10 back as r4 = (r4 | 0x10000) - (r4 & ~0x10000), marks the image BA for the dry-run simulator and prints how many EOT invocations left it 0x02000000')
    ap.add_argument('--sr-sweep', default='', help='EOT shader: for each sr N, buf[0xc0000 + i*0x1000 + srN*4] = srN (e.g. 48,49,56,57,80,81)')
    ap.add_argument('--sr-fixed', action='store_true', help='with --sr-sweep: store each sr value at index 0 (no indexing)')
    ap.add_argument('--split', default=None, help='TA alone, then set 40-bit region headers (e.g. "0=0xb0,1=0x30" or "" for none), then a fragment-only submit (flags|2048)')
    ap.add_argument('--pairs-sr', default='', help='program pairs (hdr,data f64 idx) given sr-probe shaders, e.g. 4:5,12:13,14:15; area buf+0xd0000+k*0x2000')
    ap.add_argument('--draw', type=int, default=0, help='insert a non-indexed triangle-list draw of N vertices (VDM INDEX_LIST, no vertex state) before the terminate')
    ap.add_argument('--vs0', type=int, default=0, help='ESL at code+0 (after the control job): 1 = stop, 2 = LoadShader of an sr-probe store kernel (buf+0xd8000/0xdc000)')
    ap.add_argument('--vs-pos', default='', help='with --vs0 3: vertex x,y per vertex as floats, e.g. "0,0;60,0;0,60" (z 0, w 1)')
    ap.add_argument('--ppp', default='', help='full Rogue-order PPP block: key=val overrides of ispctl,ispa,ispb,outsel,pppctrl,vp (e.g. ispa=0xee0000)')
    ap.add_argument('--vdm-state', default='', help='VDM_STATE before the draw: hdr,word1,outs (e.g. 0x4800c040,2,4); VS ESL moved to code+0x800, code+0 = stop')
    ap.add_argument('--vs-sr80', action='store_true', help='vertex index from sr80 instead of r5')
    ap.add_argument('--vs-z', type=float, default=0.0, help='vertex z')
    ap.add_argument('--topo', type=lambda x: int(x, 0), default=6, help='draw topology (Rogue PRIMITIVE_TOPOLOGY: 0 point, 1 line, 6 tri)')
    ap.add_argument('--split-cnt', type=lambda x: int(x, 0), default=0xaa, help='draw split count (Apple: point 0x200, line 0x100, tri 0xaa)')
    ap.add_argument('--r32', default='', help='TA regs32 overrides i=v,... (0 TE_PSG, 1 0x10130, 2 PPP_CTRL, 3 PPP_SCREEN, 4 TE_SCREEN, 5/6 TE_MTILE1/2, 7 0x14c80)')
    ap.add_argument('--r64', default='', help='TA regs64 overrides i=v,... (0 0x10140, 1 0x14820, 2 region, 3 tail, 4 0x10148, 5 0x10138, 6/7 0x10110/18, 8 0x14c38, 9 0x14c30, 10 0x14c20)')
    ap.add_argument('--sta', default='',
                    help='StartTA/useq overrides off=v,... (32-bit; useq page 0x000..0xff8: StartTA entry +0x00..+0x5c, wait +0x60, FinalizeTA +0x64); e.g. --sta 0x1c=1,0x24=0x3f')
    ap.add_argument('--cmd', default='',
                    help='TA command overrides off=v,... (32-bit; cmd page 0x000..0xffc: +0x474 block the fw StartTA handler branches on); e.g. --cmd 0x474=1,0x4c0=0x5a5a0000')
    ap.add_argument('--s3d', default='',
                    help='Start3D (fragment) command/useq overrides off=v,... (S3D2 record; same page encoding as --sta/--cmd but applied to the fragment job: useq page 0x000..0xff8 = Start3D +0x00..+0x74, wait, Finalize3D; cmd page = the fragment command page, e.g. the cmd+0x748 context-restore block); not combinable with --sta/--cmd')
    ap.add_argument('--unit-size', type=lambda x: int(x, 0), default=UNIT_SIZE, help='TA per-unit entry size field (<<1) (default %#x)' % UNIT_SIZE)
    ap.add_argument('--unit-stride', type=lambda x: int(x, 0), default=UNIT_STRIDE, help='TA per-unit buffer stride (default %#x)' % UNIT_STRIDE)
    ap.add_argument('--frag-prog', type=int, default=0, help='with --ppp apple: fragment block {0xc0, 2, ESL|4*chunks, ESL hi, 0}; 1 = stop-only ESL (code+0x2800), 2 = ESL launching a store probe (A[sr0]=sr1+0x20 at buf+0xf4000, B[sr1]=sr0+0x20 at +0xf8000, lin_id at +0xfc000)')
    ap.add_argument('--frag-hdr', type=lambda x: int(x, 0), default=2, help='fragment block word 1 (default 2)')
    ap.add_argument('--f64', default='', help='fragment (Start3D) regs64 overrides i=v,... applied last (0 0x10008 .. 17 0x16048, 18 0x10038)')
    ap.add_argument('--f32', default='', help='fragment (Start3D) regs32 overrides i=v,... applied last')
    ap.add_argument('--frag-ls-layout', type=lambda x: int(x, 0), default=None, help='with --frag-prog 2: G11-style fragment shader word: clear bit 8 and bits 16..35, set this tile layout code at bit 26 (G11: 47 = 32x32, 63 = 32x16, 54 = 16x16)')
    ap.add_argument('--fs-sr', default='', help='with --frag-prog 3: the FS stores get_sr(N) for each listed N at [img + i*0x10000 + 4*sr51] (sr51 = pixel index in the tile)')
    ap.add_argument('--img', default='', help='with --frag-prog 4: W,XSR,YSR[,SHIFT] - the FS writes 0xff000000 | y << 8 | x to a linear W-wide 32-bit image at the image BO, index (y << SHIFT) + x (W = 1 << SHIFT)')
    ap.add_argument('--img-ds', type=int, default=1, help='with --img-big --img-imm: DS 2 houses (2x, 2y) in one immediate (row = y << 21, idx = row + x, store shift 3 bytes; W <= 2**19) - a probe')
    ap.add_argument('--img-da', action='store_true', help='with --img-big --frag-prog 4: build (y*W + x)*4 on the DA (description B1: 1-byte movs into DA.L/DA.E, a constant store at buf+0xe0500, xor_load) and read it back: tells whether DA.L reads back and whether xor_load adds (the B1 addressing form)')
    ap.add_argument('--img-imm', action='store_true', help='with --img-big --frag-prog 4: one store whose index is a 32-bit sign-extended immediate (idx = y*W + x) or, with --img-ds 2, the store shift: a hardware probe of the XML memindex immediate form (no device proof yet); without it the proven store32 with the register index is used (W*H <= 65536, 16-bit)')
    ap.add_argument('--img-big', default='', help='with --frag-prog 4: W,H[,XSR,YSR] - a size-checked image BO of round_up(W*H*4,0x1000) at general+0x400000 and a 32-bit index ((y*W + x) * 4 added to the base register low word, so it cannot wrap at 65 536 pixels)')
    ap.add_argument('--term', type=lambda x: int(x, 0), default=None, help='PPP terminate TERMINATE0 word (default 0x00040001 = last tile column 1 << 18 | last row 1, i.e. 64x64); A10 format (tx-1) << 18 | (ty-1)')
    ap.add_argument('--rt', type=int, default=64, help='square render target size W (multiple of 32, default 64): scales PPP_SCREEN, TE_SCREEN, the region clip, the viewport and the line constants; the macrotile grid stays (A10: unchanged up to 512)')
    ap.add_argument('--img-out', default='', help='write the image BO (W x H 32-bit) to this file after the run')
    ap.add_argument('--frag-w3', type=lambda x: int(x, 0), default=None, help='with --frag-prog: fragment block word 3 (default ESL >> 32; G11: varying table USC address); -1 = a zeroed 0x40-byte table at code+0x2f00')
    ap.add_argument('--vcounts', default='', help='with --ppp apple: emit the G11 varying-counts PPP block {0xC0000, counts_32, counts_16} before the VS token (e.g. 0,0)')
    ap.add_argument('--scissor', action='store_true', help='with --frag-bufs 4,5: write a full-target G11-style scissor entry {max_x,min_x,max_y,min_y} u16s at f64[4] (entry 0; 8-byte entries)')
    ap.add_argument('--frag-pres', type=lambda x: int(x, 0), default=0xc0, help='fragment block presence word (default 0xc0)')
    ap.add_argument('--frag-blk', default='', help='with --ppp apple: 5-word fragment program block first: presence,w1,buf_offset(0 = VA 0),w4')
    ap.add_argument('--ppp-bad', action='store_true', help='PPP state address = unmapped (base + 0x7f00000) to see whether it is fetched')
    ap.add_argument('--bg-only', action='store_true', help='with --bg-eot: background program only')
    ap.add_argument('--dump', action='store_true', help='print the buffers\' first words after')
    return ap


def parse_args(argv):
    """argparse for one main() option vector (an argument-parse check)."""
    return make_parser().parse_args(argv)


def main():
    ap = make_parser()
    a = ap.parse_args()
    global TERM0
    TERM0 = 0x00040001 if a.term is None else a.term
    if a.term is not None:
        print('PPP terminate: TERMINATE0 %#x' % TERM0, flush=True)
    # --rt-apple3 W,H: the --rt-apple2 macrotile math plus the W,H clip/viewport
    # and (when --term is absent) TERMINATE0. Additive: --rt-apple2 alone keeps
    # its square a.rt clip/viewport and the old default TERMINATE0.
    RTW, RTH = a.rt, a.rt
    RTX, RTY = RTW // 32, RTH // 32     # tile counts (floor, unchanged default)
    if a.rt_apple3:
        w3, h3 = (int(x, 0) for x in a.rt_apple3.split(','))
        assert 1 <= w3 <= 16384 and 1 <= h3 <= 16384, 'W,H out of range'
        RTW, RTH = w3, h3
        RTX, RTY = -(-w3 // 32), -(-h3 // 32)   # ceil: 1080 -> 34 tiles
        if a.rt_apple2 and a.rt_apple2 != a.rt_apple3:
            print('rt-apple3: --rt-apple2 %s superseded by %s'
                  % (a.rt_apple2, a.rt_apple3), flush=True)
        a.rt_apple2 = a.rt_apple3          # drive the macrotile formulas
        if a.term is None:
            tx3, ty3 = -(-w3 // 32), -(-h3 // 32)
            TERM0 = ((tx3 - 1) << 18) | (ty3 - 1)
            print('rt-apple3 %dx%d: TERMINATE0 %#x (clip_right %d, clip_bottom %d)'
                  % (w3, h3, TERM0, tx3 - 1, ty3 - 1), flush=True)

    dev = U.Dev(U.render_node())
    H = U.heaps(dev)
    usc, gen = H[U.HEAP_USC_CODE][0], H[U.HEAP_GENERAL][0]
    vm = struct.unpack_from('<I', dev.ioctl(U.CREATE_VM_CONTEXT, bytes(8)))[0]
    code = U.BO(dev, vm, usc, U.PAGE)
    stream = U.BO(dev, vm, gen, U.PAGE)
    state = U.BO(dev, vm, gen + 0x4000, U.PAGE)
    out = U.BO(dev, vm, gen + 0x10000, U.PAGE)
    buf = U.BO(dev, vm, gen + BO_OFF, BO_SIZE)
    r = dev.ioctl(U.CREATE_CONTEXT, struct.pack('<IIiIQIIQ', U.CTX_TYPE_COMPUTE, 0, 0, 0, 0, 0, vm, 0))
    ctx = struct.unpack_from('<I', r, 12)[0]
    cctx = ctx

    # control job: the VM works and is now the GPU's current one
    ms, err = P.run_kernel(dev, ctx, usc, code, stream, state, out,
                           (A.mov(4, 0x11111111) + A.mov(8, 0) + A.store32(4, 2, 8) + A.wait(2)).hex(),
                           32, 32)
    v = struct.unpack_from('<I', out.map, 0)[0]
    print('control: %s, word %#x' % ('%.1f ms' % ms if ms is not None else err, v), flush=True)
    if v != 0x11111111:
        return 1

    base = buf.addr
    # --eot-pbe 3: the EOT program's addresses for the fragment block (patched
    # into PPP block 0 word 1/word 2 by the packing loop)
    EOT_PRG = [2, ((usc + 0x2800) & 0xffffffff) | 4]
    EOT_LOAD = [2, 0x2002]
    PBE_WORDS = None
    PBE_SIZE = (0, 0)
    if a.pbe_desc:
        dw, dh = (int(x, 0) for x in a.pbe_desc.split(',')[:2])
        PBE_SIZE = (dw, dh)
        PBE_WORDS = pbe_descriptor(dw, dh, va=base + 0xe0200 if a.pbe_capture else base + 0x400000)
    f = debugfs_file()
    if a.bare_stream:
        struct.pack_into('<I', buf.map, STREAM, TERMINATE)
    else:
        st = base + STREAM + 0x100
        if a.draw and a.ppp:
            # defaults = AGXMetalA11 render-context init (0x209d4ebd0..): ISPCTL bpres, ISPA/B front = back
            o = dict(ispctl=0x40000, ispa=0x002e0f00, ispb=0x0e000000, outsel=0x04000000, pppctrl=0x4a0, vp=1,
                     wclamp=0x1e3ce508, back=1, clip=1, vary=1, dsc=0)
            apple = a.ppp.strip("'\"").split(',')[0] == 'apple'
            for kv in (x for x in a.ppp.strip("'\"").split(',') if '=' in x):
                k_, v_ = kv.split('=')
                o[k_] = int(v_, 0)
            hdr = 1 | 2 | 4 | 1 << 16 | 1 << 17 | (7 << 18 if o['vary'] else 0) | 1 << 21 | 1 << 25
            words = [o['ispctl'], o['ispa'], o['ispb']]
            if o['back']:
                hdr |= 8 | 16 | 32
                words += [o['ispa'], o['ispb'], 0]          # back ISPA/ISPB, DBSC
            if o['clip']:
                hdr |= 1 << 10
                words += [RTX - 1, RTY - 1]    # region clip: right, bottom (tiles - 1)
            if o['vp']:
                hdr |= 1 << 11
                words += list(struct.unpack('<6I', struct.pack('<6f', RTW / 2, RTW / 2, RTH / 2, -RTH / 2, 0.0, 1.0)))  # translate X, scale X, translate Y, scale Y
            words += [o['wclamp'], o['outsel']] + ([0, 0, 0] if o['vary'] else []) + [o['pppctrl'], TERM0, 0]
            blk = [hdr] + words
            if apple:
                # AGXMetalA11 encodeAndEmitRenderState order: [fragment], OUTSEL, ISP, clip+vp,
                # wclamp+ppp_ctrl, DBSC; one PPP_STATE_UPDATE per block; terminate after the draw
                fv = struct.unpack('<6I', struct.pack('<6f', RTW / 2, RTW / 2, RTH / 2, -RTH / 2, 0.0, 1.0))  # translate X, scale X, translate Y, scale Y (Asahi cmdbuf.xml Viewport)
                blks = []
                if a.frag_prog:
                    fe = usc + 0x2800
                    w3 = fe >> 32 if a.frag_w3 is None else \
                        ((usc + 0x2f00) & 0xffffffff if a.frag_w3 == -1 else a.frag_w3)
                    if a.eot_pbe == 3:
                        # probe shape 3: word 1 = the EOT program, word 2 = the
                        # load word (patched in after regs32 exists)
                        blks.append([a.frag_pres, 0, 0, w3, 0])
                    else:
                        blks.append([a.frag_pres, a.frag_hdr, (fe & 0xffffffc0) | 4 * 2, w3, 0])
                elif a.frag_blk:
                    fp, fw1, fo, fw4 = (int(x, 0) for x in a.frag_blk.split(','))
                    fa = base + fo if fo else 0
                    blks.append([fp, fw1, fa & 0xffffffff, fa >> 32, fw4])
                blks += [[0x20000, o['outsel'] if 'outsel' in a.ppp else 0],
                         [0x1f, o['ispctl'], o['ispa'], o['ispb'], o['ispa'], o['ispb']],
                         [0xc00, RTX - 1, RTY - 1] + list(fv),
                         [0x210000, o['wclamp'], o['pppctrl']],
                         [0x20, o['dsc']]]
                if a.vcounts:
                    # G11 emits {presence bits 18|19, counts_32, counts_16} with
                    # every VS state (mesa#44 agx_g11_encode_ppp); ours goes last
                    # before the terminate so the VS token follows it
                    c32, c16 = (int(x, 0) for x in a.vcounts.split(','))
                    assert 0 <= c32 <= 0xffffffff and 0 <= c16 <= 0xffffffff
                    blks.append([0xC0000, c32, c16])
                    print('varying counts: %08x %08x' % (c32, c16), flush=True)
                blks.append([0x02000000, TERM0, 0])
            else:
                struct.pack_into('<%dI' % len(blk), buf.map, STREAM + 0x100, *blk)
            vs = []
            if a.vdm_state:
                h_, w1_, n_ = (int(x, 0) for x in a.vdm_state.split(','))
                vs = [h_, w1_, ((usc + 0x800) & 0xffffffc0), n_]
                print('VDM state: %s' % ' '.join('%08x' % w for w in vs), flush=True)
            pst = base + 0x7f00000 if a.ppp_bad else st
            pre, off = [], 0x100
            for i, b in enumerate(blks):
                struct.pack_into('<%dI' % len(b), buf.map, STREAM + off, *b)
                ba = base + STREAM + off
                if a.ppp_bad and i == 0:
                    ba = base + 0x7f00000
                pre.append([len(b) << 8 | (ba >> 32), ba & 0xffffffff])
                print('PPP block %d @%#x: %s' % (i, ba, ' '.join('%08x' % w for w in b)), flush=True)
                if a.eot_pbe == 3 and i == 0:
                    struct.pack_into('<2I', buf.map, STREAM + off + 4, *EOT_PRG)
                    struct.pack_into('<2I', buf.map, STREAM + off + 12, *EOT_LOAD)
                    print('PPP block 0 words 1-4 -> EOT %#x/%#x, load %#x/%#x'
                          % (EOT_PRG[0], EOT_PRG[1], EOT_LOAD[0], EOT_LOAD[1]), flush=True)
                if apple and a.frag_prog and i == 0 and a.pbe_desc:
                    if a.eot_pbe == 3:
                        # probe shape 3: word 1 = the EOT program, word 2 =
                        # the load word (word 0 quiet so the shader binds
                        # nothing)
                        struct.pack_into('<2I', buf.map, STREAM + off + 4, *EOT_PRG)
                        struct.pack_into('<2I', buf.map, STREAM + off + 12, *EOT_LOAD)
                        print('PPP block 0 words 1-4 -> EOT %#x/%#x, load %#x/%#x'
                              % (EOT_PRG[0], EOT_PRG[1], EOT_LOAD[0], EOT_LOAD[1]),
                              flush=True)
                    else:
                        struct.pack_into('<5I', buf.map, STREAM + off + 16, *PBE_WORDS)
                        print('PBE descriptor %dx%d at PPP block 0 +0x10: %s'
                              % (PBE_SIZE[0], PBE_SIZE[1],
                                 ' '.join('%08x' % w for w in PBE_WORDS)), flush=True)
                off += (len(b) * 4 + 0x3f) & ~0x3f
            if apple:
                sw = sum(pre[:-1], []) + vs + [0x6e440000 | a.topo << 8, a.draw, 0, 0, a.split_cnt] + pre[-1] + [TERMINATE]
                print('VDM stream: %s' % ' '.join('%08x' % w for w in sw), flush=True)
            else:
                sw = [len(blk) << 8 | (pst >> 32), pst & 0xffffffff] + vs + [0x6e440000 | a.topo << 8, a.draw, 0, 0, a.split_cnt, TERMINATE]
                print('PPP block (%d words): %s' % (len(blk), ' '.join('%08x' % w for w in blk)), flush=True)
            assert len(sw) * 4 <= 0x100
            struct.pack_into('<%dI' % len(sw), buf.map, STREAM, *sw)
        elif a.draw:
            struct.pack_into('<8I', buf.map, STREAM, 0x300 | (st >> 32), st & 0xffffffff,
                             0x6e440000 | a.topo << 8, a.draw, 0, 0, a.split_cnt, TERMINATE)
            print('VDM stream: PPP state, draw %d vertices, terminate' % a.draw, flush=True)
        else:
            struct.pack_into('<3I', buf.map, STREAM, 0x300 | (st >> 32), st & 0xffffffff, TERMINATE)
        if not (a.draw and a.ppp):
            struct.pack_into('<3I', buf.map, STREAM + 0x100, 0x02000000, TERM0, 0)
    pages, pb = 0, 0
    if not a.no_fl:
        pb = parameter_buffer(f)
        pages = PB_SIZE // PM_PAGE
        struct.pack_into('<%dI' % pages, buf.map, STACK, *[(pb >> 12) + i for i in range(pages)])
        print('parameter buffer %#x, %d pages' % (pb, pages), flush=True)
    # A10 self-test 64x64 target: TE_PSG, 0xc78, PPP_CTRL, PPP_SCREEN, TE_SCREEN,
    # TE_MTILE1/2, macrotiles
    regs32 = [0x20000, 0x88, 2, 0x003f003f, 0x1001, 0x10100c, 0x10100c, 16]
    if not (a.rt_apple2 or a.rt_apple3):
        # --rt is square-only; the apple options derive everything from W,H
        assert a.rt % 32 == 0 and 32 <= a.rt <= 2048
    if a.rt != 64:
        T_ = a.rt // 32 - 1
        regs32[3], regs32[4] = (a.rt - 1) | (a.rt - 1) << 16, T_ | T_ << 12
        print('render target %dx%d: PPP_SCREEN %#x, TE_SCREEN %#x' % (a.rt, a.rt, regs32[3], regs32[4]), flush=True)
    rtv = None
    if a.rt_apple2:
        # --rt-apple2 r32 side: the macrotile values from the kext 43f60
        # (this round's decode; equals upstream pvr_hwrt.c). mtile =
        # round_up(ceil(tiles/4), 4) per axis. TE_MTILE1/2 = m<<18 | 2m<<9 |
        # 3m (= m<<18 | m<<10 | 3m). Computed here so --r32 still wins.
        Ws, Hs = (int(x, 0) for x in a.rt_apple2.split(','))
        assert 1 <= Ws <= 16384 and 1 <= Hs <= 16384, 'W,H out of range'
        tx, ty = -(-Ws // 32), -(-Hs // 32)
        mx, my = (-(-tx // 4) + 3) & ~3, (-(-ty // 4) + 3) & ~3
        regs32[3] = ((Hs - 1) << 16) | (Ws - 1)             # PPP_SCREEN
        regs32[4] = ((ty - 1) << 12) | (tx - 1)             # TE_SCREEN
        regs32[5] = (mx << 18) | ((2 * mx) << 9) | 3 * mx   # TE_MTILE1 (X)
        regs32[6] = (my << 18) | ((2 * my) << 9) | 3 * my   # TE_MTILE2 (Y)
        regs32[7] = mx * my                                 # mtile stride
        print('rt-apple2 r32 %dx%d: tiles %dx%d mtile %dx%d PPP_SCREEN %#x TE_SCREEN %#x '
              'TE_MTILE1 %#x TE_MTILE2 %#x stride %d'
              % (Ws, Hs, tx, ty, mx, my, regs32[3], regs32[4], regs32[5], regs32[6],
                 regs32[7]), flush=True)
    if a.rt_apple:
        # kb §1, kext 0x43f60: tx = ceil(W/32), n = 3 + ceil(tx/4) per axis
        Ws, Hs = (int(x, 0) for x in a.rt_apple.split(','))
        assert 1 <= Ws <= 16384 and 1 <= Hs <= 16384, 'W,H out of range'
        tx, ty = -(-Ws // 32), -(-Hs // 32)
        nx, ny = 3 + -(-tx // 4), 3 + -(-ty // 4)
        rtv = (Ws, Hs, nx, ny)
        regs32[3] = ((Hs - 1) << 16) | (Ws - 1)            # PPP_SCREEN
        regs32[4] = ((ty - 1) << 12) | (tx - 1)            # TE_SCREEN
        regs32[5] = (nx << 18) | (nx << 10) | 3 * nx       # TE_MTILE1 (X)
        regs32[6] = (ny << 18) | (ny << 10) | 3 * ny       # TE_MTILE2 (Y)
        regs32[7] = nx * ny                                # mtile stride
        print('rt-apple %dx%d: PPP_SCREEN %#x TE_SCREEN %#x TE_MTILE1 %#x TE_MTILE2 %#x stride %d'
              % (Ws, Hs, regs32[3], regs32[4], regs32[5], regs32[6], regs32[7]), flush=True)
    for kv in (x for x in a.r32.split(',') if '=' in x):
        i_, v_ = kv.split('=')
        regs32[int(i_, 0)] = int(v_, 0)
    if a.r32:
        print('regs32: %s' % ' '.join('%#x' % w for w in regs32), flush=True)
    ctx = [base + CTX0, base + CTX1] if a.ctx_bufs else [0, 0]
    regs64 = [0, 0x1e3ce5081e3ce508, base + RGN, base + TAIL, 0x88, 0, ctx[0], ctx[1], 1,
              base + CSTACK, base + STREAM]
    if a.geom:
        # kext 0x43f60: RT+0xf0 = tile mode 0x2000|0x8000 (32x32) | log2(samples),
        # RT+0xf8 = sample positions (8,8) -> 0x88
        regs64[4], regs64[5] = 0xa000, 0x88
    for kv in (x for x in a.r64.split(',') if '=' in x):
        i_, v_ = kv.split('=')
        regs64[int(i_, 0)] = int(v_, 0)
    if a.r64:
        print('regs64: %s' % ' '.join('%#x' % w for w in regs64), flush=True)
    # TAJ2 tail: (offset, value) pairs the kernel applies to the geometry
    # command's useq page (--sta) and cmd page (--cmd) after its normal fill.
    # Wire format (kb/A11-GPU-G10P-RENDER.md "StartTA command, every field"):
    # magic "TAJ2", the 448-byte TAJ1 body, u32 count, u32 reserved, then
    # count * { u64 offset, u64 value } with offset bit 63 = useq page,
    # bit 62 = 64-bit write, bits 0..15 = byte offset into the page.
    ovs = []
    for kv in (x for x in a.sta.split(',') if '=' in x):
        off, v_ = kv.split('=')
        off, v_ = int(off, 0), int(v_, 0)
        assert 0 <= off <= 0xff8 and not off & 3, 'useq offset out of range: %#x' % off
        assert 0 <= v_ <= 0xffffffff, 'useq value is 32-bit: %#x' % v_
        ovs.append((off | 1 << 63, v_))
    for kv in (x for x in a.cmd.split(',') if '=' in x):
        off, v_ = kv.split('=')
        off, v_ = int(off, 0), int(v_, 0)
        assert 0 <= off <= 0xffc and not off & 3, 'cmd offset out of range: %#x' % off
        assert 0 <= v_ <= 0xffffffff, 'cmd value is 32-bit: %#x' % v_
        ovs.append((off, v_))
    sovs = []
    for kv in (x for x in a.s3d.split(',') if '=' in x):
        off, v_ = kv.split('=')
        off, v_ = int(off, 0), int(v_, 0)
        if off & 1 << 63:
            assert 0 <= (off & 0xffff) <= 0xff8 and not off & 3, 's3d useq offset out of range: %#x' % off
        else:
            assert 0 <= off <= 0xffc and not off & 3, 's3d cmd offset out of range: %#x' % off
        assert 0 <= v_ <= 0xffffffff, 's3d value is 32-bit: %#x' % v_
        sovs.append((off, v_))
    assert not (ovs and sovs), 'the record carries one override tail: use --sta/--cmd or --s3d'
    if ovs:
        print('taj2: %s' % ' '.join('%s@%#x=%#x' % ('useq' if o & 1 << 63 else 'cmd',
                                                    o & 0xffff, v) for o, v in ovs), flush=True)
    if sovs:
        print('s3d2: %s' % ' '.join('%s@%#x=%#x' % ('useq' if o & 1 << 63 else 'cmd',
                                                    o & 0xffff, v) for o, v in sovs), flush=True)
    units = [0, 0, 0] if a.zero_units else \
        [(base + UNITS + i * a.unit_stride) | a.unit_size << 1 | 1 for i in range(3)]
    f32, f64 = [0] * 15, [0] * 19
    if a.frag_regs:
        f32[0] = 0 if a.progs else 0x00040004   # 0x15378: end-of-tile header (not ISP_MTILE_SIZE)
        f32[12] = 0x1f               # 0x15358: kext constant (__TEXT+0x878), reset value, A10 0x6d0
        f64[0] = 0x2000 | 0x8000     # 0x10008: 32x32 tiles, one sample
        f64[10] = base + RGN         # 0x15310: region headers
        if a.geom:
            # kext 0x43c88 (out = RT+0xb0): sample positions, macrotiles,
            # line-rasterisation constants tan15/W, tan15/H, tan60/W, tan60/H, 16W, 16H
            f64[3] = 0x88                                    # 0x10018
            f32[2:8] = [0x3b89309c, 0x3b89309c, 0x3cddb3d9, 0x3cddb3d9, 0x44800000, 0x44800000]
            if a.rt != 64:
                import math
                t15, t60 = math.tan(math.radians(15)) / a.rt, math.tan(math.radians(60)) / a.rt
                f32[2:8] = list(struct.unpack('<6I', struct.pack('<6f', t15, t15, t60, t60, 16.0 * a.rt, 16.0 * a.rt)))
            f32[8] = 0x00040004                              # 0x16038: 4x4 macrotiles
            f64[17] = (4 * 4 * 5) >> 2                       # 0x16048: RT+0x20 >> 2 (A10 ISP_RGN 0x14)
        if rtv:
            # --rt-apple: same fields from the W,H formulas (wins over --geom,
            # loses to --f32/--f64/--set overrides applied later)
            Ws, Hs, nx, ny = rtv
            w32 = struct.unpack('<I', struct.pack('<f', float(Ws)))[0]
            h32 = struct.unpack('<I', struct.pack('<f', float(Hs)))[0]
            f32[2:8] = [_f32_div(0x3e89309c, w32), _f32_div(0x3e89309c, h32),   # tan15/W, tan15/H
                        _f32_div(0x3fddb3d9, w32), _f32_div(0x3fddb3d9, h32),   # tan60/W, tan60/H
                        struct.unpack('<I', struct.pack('<f', float(Ws) * 16.0))[0],
                        struct.unpack('<I', struct.pack('<f', float(Hs) * 16.0))[0]]
            f32[8] = (nx << 16) | ny                         # 0x16038: (fx*nx)|(fy*ny)<<16
            f64[17] = (5 * nx * ny) >> 2                     # 0x16048: ta+0x20 = 5*M, >> 2
            print('rt-apple floats: %s f32[8] %#x f64[17] %#x'
                  % (' '.join('%#x' % x for x in f32[2:8]), f32[8], f64[17]), flush=True)
        if a.rt_apple2:
            # f32[8] = mtile_x<<16 | mtile_y (ISP_MTILE_SIZE, in tiles);
            # f64[17] = (5*M)>>2, M = mtile_x*mtile_y; the six floats.
            # (r32 already set above, so --r32 wins; --f32/--f64 win below)
            mx, my = (-(-tx // 4) + 3) & ~3, (-(-ty // 4) + 3) & ~3
            f32[8] = (mx << 16) | my                         # 0x16038 ISP_MTILE_SIZE
            f64[17] = (5 * mx * my) >> 2                     # 0x16048 ISP_RGN
            w32 = struct.unpack('<I', struct.pack('<f', float(Ws)))[0]
            h32 = struct.unpack('<I', struct.pack('<f', float(Hs)))[0]
            f32[2:8] = [_f32_div(0x3e89309c, w32), _f32_div(0x3e89309c, h32),
                        _f32_div(0x3fddb3d9, w32), _f32_div(0x3fddb3d9, h32),
                        struct.unpack('<I', struct.pack('<f', float(Ws) * 16.0))[0],
                        struct.unpack('<I', struct.pack('<f', float(Hs) * 16.0))[0]]
            print('rt-apple2 f32[8] %#x f64[17] %#x floats %s'
                  % (f32[8], f64[17], ' '.join('%#x' % x for x in f32[2:8])),
                  flush=True)
        if a.bg_eot:
            ESL = 0x2000
            if a.bg_eot_ls:
                # Apple's 59__agc.eot / 89__agc.background are one 0x0108 each:
                # the ESL launches that shader (LoadShader as compute's: 0xf,
                # one 16-register chunk, no imageblock) and stops
                sh = usc + ESL + 0x40
                code.map[ESL + 0x40:ESL + 0x42] = struct.pack('<H', 0x0108)
                ls = 0x1001f | ((sh & 0xffffffff) >> 6) << 38
                code.map[ESL:ESL + 10] = struct.pack('<QH', ls, 0x0108)
            else:
                code.map[ESL:ESL + 2] = struct.pack('<H', 0x0108)   # stop
            prog = [2, ((usc + ESL) & 0xffffffff) | 4]
            if a.progs:
                # render command +0x4e8/+0x508 = kext U +0xa0/+0xc0 (kext 0x1300):
                # background -> desc +0x580 (r64[1..2]), end of tile -> desc
                # +0x6d8/+0x6e0 (r32[0..1], low words)
                f64[1:3] = prog
                if not a.bg_only:
                    f32[0:2] = prog
                if a.prog_tags:
                    f64[2], f32[1] = 0x70000004, 0x71000004
            else:
                f64[12:14] = prog            # (wrong guess) 0x15328 header, 0x15330 data
                if not a.bg_only:
                    f64[14:16] = prog        # (wrong guess) 0x15338, 0x15340
            print('bg/eot programs: r64 %s r32 %s' % (' '.join('%#x' % x for x in f64[0:3] + f64[12:16]), ' '.join('%#x' % x for x in f32[0:2])), flush=True)
    if a.frag_tags:
        for i in range(19):
            if f64[i] == 0 and i != 18:
                f64[i] = 0x70000000 + i * 0x1000000
    for k, i in enumerate(int(x) for x in a.frag_bufs.split(',') if x):
        f64[i] = base + 0xc0000 + k * 0x4000
        print('fragment r64[%d] -> buffer %#x' % (i, f64[i]), flush=True)
        if k == 0 and a.fbuf_pattern:
            struct.pack_into('<2048Q', buf.map, 0xc0000, *[0x60000000 + 8 * j for j in range(2048)])
    if a.scissor:
        # G11 scissor entries are 8 bytes {max_x, min_x, max_y, min_y} u16s
        # (G13's 16-byte SCISSOR without the Z range); the dsc block indexes
        # entry 0, so entry 0 must be a full-target rect, not zeroes
        assert f64[4] == base + 0xc0000, '--scissor needs --frag-bufs 4,5'
        struct.pack_into('<4H', buf.map, 0xc0000, 0x7fff, 0, 0x7fff, 0)
        print('scissor array: entry 0 = full target at %#x' % f64[4], flush=True)
    if a.r17 is not None:
        f64[17] = (base + a.r17) >> 2 if a.r17 >= 0x1000 else a.r17
        print('0x16048 = %#x' % f64[17], flush=True)
    if a.f32_tags:
        for i in (9, 10, 11, 14):
            if f32[i] == 0:
                f32[i] = 0x01000000 * (i - 6) | 0x40
        print('f32 %s' % ' '.join('%#x' % x for x in f32), flush=True)
    if a.r18 is not None:
        f64[18] = a.r18
    if a.r16_rgn:
        f64[16] = base + RGN
        print('0x16040 = region headers %#x' % f64[16], flush=True)
    if a.eot2:
        hdr, dat = prog
        f64[4], f64[5] = (hdr, dat) if a.eot2 == 1 else (dat, hdr)
        print('second EOT pair 0x15108 %#x 0x15100 %#x' % (f64[4], f64[5]), flush=True)
    if a.all_prog_tags:
        for i in (2, 4, 5, 13, 15):
            f64[i] = 0x70000004 + i * 0x1000000
        for i in (12, 14):
            f64[i] = 2
        f32[1] = 0x7f000004
        print('program tags: r64 %s r32 %#x' % (' '.join('%#x' % f64[i] for i in (2, 4, 5, 12, 13, 14, 15)), f32[1]), flush=True)
    if a.r16_mtile:
        f64[16] = base + MTILE
        print('0x16040 = mtile array %#x' % f64[16], flush=True)
    SRS = [int(x, 0) for x in a.sr_sweep.split(',') if x]
    if SRS:
        E2, chunks = 0x3000, 2
        k = b''
        for i, sr in enumerate(SRS):
            k += A.addr(4, base + 0xc0000 + i * 0x1000) + A.get_sr(0, sr) + A.wait(4)
            k += (A.mov(8, 0) + A.wait(2) + A.store32(0, 4, 8) if a.sr_fixed else A.store32(0, 4, 0)) + A.wait(2)
        k += A.end()
        assert len(k) < 0x3c0, len(k)
        code.map[E2 + 0x40:E2 + 0x40 + len(k)] = k
        ls = 0x1001f | (((usc + E2 + 0x40) & 0xffffffff) >> 6) << 38
        ls = (ls & ~0xf0) | chunks << 4 | a.ls_or
        code.map[E2:E2 + 10] = struct.pack('<QH', ls, 0x0108)
        buf.map[0xc0000:0xc0000 + 0x1000 * len(SRS)] = b'\xef\xbe\xad\xde' * (0x400 * len(SRS))
        f32[0:2] = [2, ((usc + E2) & 0xffffffff) | 4 * chunks]
    if a.count:
        chunks = 2
        for E, off, regs in ((0x3000, 0xf0100, 'eot'), (0x3400, 0xf0200, 'bg')):
            k = A.addr(4, base + off) + A.mov(0, 0) + A.wait(2)
            k += A.load32(1, 4, 0) + A.wait(8) + A.iadd_imm(1, 1, 1) + A.wait(4) + A.store32(1, 4, 0) + A.wait(2) + A.end()
            code.map[E + 0x40:E + 0x40 + len(k)] = k
            ls = 0x1001f | (((usc + E + 0x40) & 0xffffffff) >> 6) << 38
            ls = (ls & ~0xf0) | chunks << 4 | a.ls_or
            code.map[E:E + 10] = struct.pack('<QH', ls, 0x0108)
            buf.map[off:off + 4] = b'\0\0\0\0'
            word = [2, ((usc + E) & 0xffffffff) | 4 * chunks]
            if regs == 'eot':
                f32[0:2] = word
            else:
                f64[1:3] = word
        f32[11] |= 0x200
    PAIRS = [tuple(int(v) for v in x.split(':')) for x in a.pairs_sr.split(',') if x]
    for kk, (hi, di) in enumerate(PAIRS):
        E, chunks, area = 0x3800 + kk * 0x200, 2, 0xd0000 + kk * 0x2000
        k = A.addr(4, base + area) + A.addr(6, base + area + 0x1000)
        k += A.get_sr(0, 0) + A.get_sr(1, 1) + A.wait(4)
        k += A.iadd_imm(8, 1, 0x20) + A.iadd_imm(9, 0, 0x20) + A.wait(4)
        k += A.store32(8, 4, 0) + A.wait(2) + A.store32(9, 6, 1) + A.wait(2) + A.end()
        code.map[E + 0x40:E + 0x40 + len(k)] = k
        ls = 0x1001f | (((usc + E + 0x40) & 0xffffffff) >> 6) << 38
        ls = (ls & ~0xf0) | chunks << 4 | a.ls_or
        code.map[E:E + 10] = struct.pack('<QH', ls, 0x0108)
        buf.map[area:area + 0x2000] = b'\xef\xbe\xad\xde' * (0x2000 // 4)
        f64[hi], f64[di] = 2, ((usc + E) & 0xffffffff) | 4 * chunks
    if a.frag_w3 == -1:
        code.map[0x2f00:0x2f40] = bytes(0x40)
    if a.vs0 == 1:
        code.map[0:2] = struct.pack('<H', 0x0108)
    elif a.vs0 == 3:
        # x/y/z tables indexed by sr80; outputs as passthrough_vertex: slot3 = r3 (w),
        # slot0 = r2, slot1 = r1, slot2 = r0 (last)
        pos = [tuple(float(c) for c in v.split(',')) for v in (a.vs_pos or '0,0;60,0;0,60').split(';')]
        T = 0xe0000
        buf.map[T:T + 0x3000] = bytes(0x3000)
        for i, (x, y) in enumerate(pos):
            struct.pack_into('<f', buf.map, T + 4 * i, x)
            struct.pack_into('<f', buf.map, T + 0x1000 + 4 * i, y)
            struct.pack_into('<f', buf.map, T + 0x2000 + 4 * i, a.vs_z)
        buf.map[0xd8000:0xe0000] = b'\xef\xbe\xad\xde' * (0x8000 // 4)
        # vertex id: r5 preloaded (as G13; Apple's clearvertex reads r5), sr80 with --vs-sr80
        k = (A.get_sr(6, 80) if a.vs_sr80 else A.iadd_imm(6, 5, 0)) + A.wait(4)
        k += A.addr(8, base + 0xd8000) + A.wait(2) + A.store32(6, 8, 6) + A.wait(2)
        k += A.addr(8, base + T) + A.wait(2) + A.load32(2, 8, 6) + A.wait(8)
        k += A.addr(8, base + T + 0x1000) + A.wait(2) + A.load32(1, 8, 6) + A.wait(8)
        k += A.addr(8, base + T + 0x2000) + A.wait(2) + A.load32(0, 8, 6) + A.wait(8)
        k += A.mov(3, 0x3f800000) + A.wait(4)
        k += struct.pack('<9H', 0x1901, 0x8043, 0x1101, 0x8040, 0x0901, 0x8041, 0x0181, 0x8042, 0x0108)
        code.map[0x1000:0x1000 + len(k)] = k
        ls = 0x1001f | (((usc + 0x1000) & 0xffffffff) >> 6) << 38
        ls = (ls & ~0xf0) | 2 << 4
        if a.vdm_state:
            code.map[0x800:0x80a] = struct.pack('<QH', ls, 0x0108)
            code.map[0:2] = struct.pack('<H', 0x0108)
        else:
            code.map[0:10] = struct.pack('<QH', ls, 0x0108)
        print('vertex shader: %d B, positions %s' % (len(k), pos), flush=True)
    elif a.vs0 == 2:
        E, chunks = 0x0, 2
        k = A.addr(4, base + 0xd8000) + A.addr(6, base + 0xdc000)
        k += A.get_sr(0, 80) + A.get_sr(1, 0) + A.wait(4)
        k += A.iadd_imm(8, 1, 0x20) + A.iadd_imm(9, 0, 0x20) + A.wait(4)
        k += A.store32(8, 4, 0) + A.wait(2) + A.store32(9, 6, 1) + A.wait(2) + A.end()
        code.map[0x1000:0x1000 + len(k)] = k
        ls = 0x1001f | (((usc + 0x1000) & 0xffffffff) >> 6) << 38
        ls = (ls & ~0xf0) | chunks << 4
        code.map[0:10] = struct.pack('<QH', ls, 0x0108)
        buf.map[0xd8000:0xe0000] = b'\xef\xbe\xad\xde' * (0x8000 // 4)
    img_mapped = False
    img = None
    img_w = img_h = 0
    IMG = gen + 0x400000
    IMG_W = IMG_H = 0
    if a.frag_prog in (3, 4, 5) or a.eot_pbe is not None:
        assert not a.img_big or a.frag_prog == 4, '--img-big needs --frag-prog 4'
        assert not a.pbe_desc or (a.frag_prog == 4 and a.ppp.strip("'\"").split(',')[0] == 'apple'), \
            '--pbe-desc needs --frag-prog 4 and --ppp apple'
        assert a.frag_prog in (3, 4, 5) or not a.img, '--img needs --frag-prog 4'
        if a.frag_prog == 4 and a.img_big:
            IMG_W, IMG_H, XS, YS = (int(x, 0) for x in (a.img_big.split(',') + ['80', '81'])[:4])
            img_w, img_h = IMG_W, IMG_H
            isz = (img_w * img_h * 4 + 0xfff) & ~0xfff
            assert 1 <= img_w and 1 <= img_h, 'image size must be positive'
            assert isz <= 0x4000000, 'image BO too large: %#x' % isz
            assert (IMG & 0xffffffff) + isz <= 0x100000000, \
                'image BO would carry out of the base register low word'
            img = U.BO(dev, vm, IMG, isz)
        else:
            img = U.BO(dev, vm, IMG, 0x100000)
            isz = 0x100000
            if a.img:
                img_w = int(a.img.split(',')[0], 0)
                img_w = img_h = img_w
            elif a.pbe_desc:
                img_w, img_h = PBE_SIZE
            assert img_w * img_h * 4 <= 0x100000, 'the image BO is 1 MiB'
        img.map[:] = b'\xef\xbe\xad\xde' * (isz // 4)
        img_mapped = True
        if a.pbe_desc:
            # the descriptor is built at the target size (the one thing
            # Apple's encoder needs); --img-big must then also be this size,
            # so the PBE route cannot store outside the size-checked mapping
            assert not a.img_big or PBE_SIZE == (img_w, img_h), \
                '--pbe-desc %s must match the image BO %dx%d' % (a.pbe_desc, img_w, img_h)
            print('PBE image BO %dx%d at %#x (%#x B, descriptor VA %#x)'
                  % (img_w, img_h, IMG, isz, (base + 0xe0200) if a.pbe_capture else IMG), flush=True)
        FE, chunks = 0x2800, 2
        if a.frag_prog == 3:
            FSR = [int(x, 0) for x in a.fs_sr.split(',') if x]
            assert 1 <= len(FSR) <= 16
            k = A.get_sr(2, 51) + A.wait(4)
            for i, sr in enumerate(FSR):
                k += A.addr(4, IMG + i * 0x10000) + A.get_sr(0, sr) + A.wait(4) + A.store32(0, 4, 2) + A.wait(2)
        elif a.pbe_desc:
            # the PBE route is the EOT's job: the FS only has to shade.  Keep a
            # trivial FS (it stores nothing) until an a6223 write exists.
            k = b''
            print('PBE route: no FS store (fragment program stays the barrel)',
                  flush=True)
        elif a.img_big:
            W, H = img_w, img_h
            # r0 = x (sr<XS>), r1 = y (sr<YS>), r3 = colour = (y << 8) | x,
            # r5 = 0xff000000.
            #
            # draw57-58: iadd(6, 6, 2) after addr(6, IMG) left the base pair's
            # high word 0 (the FS stored to 8<<32 | offset).  So the store base
            # is the mov-ed image base (r16:r17) and the index is added by the
            # store itself: at DS 1 the proven store32 with a register index
            # (idx < 65536 only, draw55's 16-bit index); --img-imm switches to
            # ONE 32-bit sign-extended immediate index (the XML memindex case 1,
            # an unproven hardware probe).  --img-ds 2 houses (2x, 2y) in one
            # immediate (row = y << 21, idx = row + x) via the store shift.
            DS = a.img_ds
            assert DS in (1, 2), '--img-ds is 1 or 2'
            s_ = DS.bit_length() - 1
            if DS == 2:
                assert W <= (1 << 20) // 2, '--img-ds 2 needs W <= 2**19'
            k = A.get_sr(0, XS) + A.get_sr(1, YS) + A.wait(4)
            k += A.mov(5, 0xff000000) + A.wait(4)
            k += A.iadd(3, 1, 1) + A.wait(4)
            for _ in range(7):
                k += A.iadd(3, 3, 3) + A.wait(4)
            k += A.iadd(3, 3, 0) + A.wait(4)
            k += A.iadd(3, 3, 5) + A.wait(4)
            if DS == 2:
                # row = y << (20 + 1 - s) = y << 21, idx = row + x
                k += A.iadd(19, 1, 1) + A.wait(4)
                for _ in range(20 + 1 - s_):
                    k += A.iadd(19, 19, 19) + A.wait(4)
                k += A.iadd(2, 19, 0) + A.wait(4)
            else:
                # idx = y * W + x (W a power of two: pure doubling)
                k += A.iadd(2, 1, 1) + A.wait(4)
                if W & (W - 1) == 0:
                    for _ in range(W.bit_length() - 2):
                        k += A.iadd(2, 2, 2) + A.wait(4)
                else:
                    k += A.mov(19, 0) + A.wait(2)
                    for bit in bin(W)[2:]:
                        k += A.iadd(19, 19, 19) + A.wait(4)
                        if bit == '1':
                            k += A.iadd(19, 19, 2) + A.wait(4)
                    k += A.iadd(2, 19, 0) + A.wait(4)
                k += A.iadd(2, 2, 0) + A.wait(4)
            if s_ == 0 and not a.img_imm and W * H <= 0x10000 and W & (W - 1) == 0:
                # the proven store32 with the register index (16-bit master index)
                k += A.addr(6, IMG) + A.wait(4)
                k += A.store32(3, 6, 2) + A.wait(4)
            else:
                # one 32-bit sign-extended store immediate (unproven; note the
                # immediate is 0, so the computed index is not used yet).  The
                # r16:r17 base is loaded only here (device review 12-06: keep
                # the register-store path inside r0..r7 like every proven FS)
                k += A.addr(16, IMG) + A.wait(4)
                k += A.store32_imm(3, 16, 0, shift=s_) + A.wait(8)
            print('image-big: %dx%d at %#x (%#x B), x = sr%d, y = sr%d, idx = '
                  'y*W + x, %s%s'
                  % (W, H, IMG, isz, XS, YS,
                     'register index (16-bit) in store32' if s_ == 0 and not a.img_imm and W * H <= 0x10000 and W & (W - 1) == 0 else
                     'one 32-bit sign-extended store immediate',
                     ', shift %d' % s_ if s_ else ''), flush=True)
        elif a.img:
            W, XS, YS, SH = (int(x, 0) for x in (a.img.split(',') + ['0'])[:4])
            SH = SH or W.bit_length() - 1
            assert W == 1 << SH and W * W * 4 <= 0x100000
            img_w = img_h = W
            # r0 = x, r1 = y; r3 = colour = 0xff000000 + (y << 8) + x; r2 = (y << SH) + x
            k = A.get_sr(0, XS) + A.get_sr(1, YS) + A.wait(4)
            k += A.iadd(2, 1, 1) + A.wait(4)
            for _ in range(SH - 1):
                k += A.iadd(2, 2, 2) + A.wait(4)
            k += A.iadd(3, 1, 1) + A.wait(4)
            for _ in range(7):
                k += A.iadd(3, 3, 3) + A.wait(4)
            k += A.iadd(2, 2, 0) + A.iadd(3, 3, 0) + A.mov(5, 0xff000000) + A.wait(4)
            k += A.iadd(3, 3, 5) + A.wait(4)
            if a.frag_prog == 5:
                # the FS colour write as Apple's own background uber does it:
                # the a6223 image-store form, RGBA mask, no address operand
                # (descriptor/index source unproven - this kernel probes it)
                k += A.image_store(3, 15) + A.wait(2)
            else:
                k += A.addr(6, IMG) + A.wait(2) + A.store32(3, 6, 2) + A.wait(2)
            print('image: %dx%d at %#x, x = sr%d, y = sr%d%s' % (W, W, IMG, XS, YS,
                  ' (a6223 image store)' if a.frag_prog == 5 else ''), flush=True)
        elif a.eot_pbe is not None:
            k = b''       # the EOT probe: the FS stores nothing
            print('EOT probe: the FS stores nothing', flush=True)
        else:
            raise SystemExit('--frag-prog %d needs --img/--img-big (or --pbe-desc/--eot-pbe)' % a.frag_prog)
        k += A.end()
        assert len(k) < 0x7c0, len(k)
        code.map[FE + 0x40:FE + 0x40 + len(k)] = k
        ls = 0x1001f | (((usc + FE + 0x40) & 0xffffffff) >> 6) << 38
        ls = (ls & ~0xf0) | chunks << 4 | a.ls_or
        code.map[FE:FE + 10] = struct.pack('<QH', ls, 0x0108)
        print('fragment program %d: %d B at code+%#x' % (a.frag_prog, len(k), FE + 0x40), flush=True)
    if a.frag_prog == 1:
        code.map[0x2800:0x2802] = struct.pack('<H', 0x0108)
    elif a.frag_prog == 2:
        FE, chunks = 0x2800, 2
        k = A.addr(4, base + 0xf4000) + A.addr(6, base + 0xf8000) + A.addr(10, base + 0xfc000)
        k += A.get_sr(0, 0) + A.get_sr(1, 1) + A.get_sr(2, 51) + A.wait(4)
        k += A.iadd_imm(8, 1, 0x20) + A.iadd_imm(9, 0, 0x20) + A.wait(4)
        k += A.store32(8, 4, 0) + A.wait(2) + A.store32(9, 6, 1) + A.wait(2) + A.store32(2, 10, 2) + A.wait(2) + A.end()
        code.map[FE + 0x40:FE + 0x40 + len(k)] = k
        ls = 0x1001f | (((usc + FE + 0x40) & 0xffffffff) >> 6) << 38
        ls = (ls & ~0xf0) | chunks << 4 | a.ls_or
        if a.frag_ls_layout is not None:
            ls = (ls & ~(1 << 8 | 0xfffff << 16)) | a.frag_ls_layout << 26
            print('fragment shader word: %#x' % ls, flush=True)
        code.map[FE:FE + 10] = struct.pack('<QH', ls, 0x0108)
        buf.map[0xf4000:0x100000] = b'\xef\xbe\xad\xde' * (0xc000 // 4)
        print('fragment probe kernel: %d B at code+%#x' % (len(k), FE + 0x40), flush=True)
    if a.eot_pbe is not None:
        # the round-9 probe stored nothing: it read sr0..sr11 (the char
        # register file) through a running --vs index (r5 = a mov constant)
        # and had no A.end() before its stop.  This is the B1 kernel shape
        # (round 7, the only proven storing kernel) with this script's EOT
        # launch (bg/EOT programs at r32[0..1], as --progs); --eot-pbe's
        # value picks which difference was the killing one:
        #   0 = B1 shape: addr bases, SR into r0, stores at index 0, no end
        #   1 = 0 + A.end() before the stop
        #   2 = 1 + the mov-ed index r5 (round 9's shape)
        #   3 = 1 with the EOT in fragment block word 1 (the FS must be
        #       --frag-prog 4, which leaves word 2 free)
        if a.frag_prog not in (2, 4):
            raise SystemExit('--eot-pbe needs --frag-prog 2 (shape 0-2) or 4 (shape 3)')
        SHAPE = a.eot_pbe
        E0 = 0x2800 if SHAPE == 3 else 0x3000
        FEO = E0 + 0x40
        if SHAPE != 3:
            buf.map[0xe0000:0xe0400] = b'\xef\xbe\xad\xde' * 0x100
            buf.map[0x20:0x30] = struct.pack('<IIII', 0x5a5a5a5a, 0xa5a5a5a5, 0x12345678, 0x9abcdef0)
        k = b''
        if SHAPE in (0, 1):
            # 1) address bases and SR stores, exactly as B1's `--eot-store` kernel
            k += A.addr(4, base + 0xe0000) + A.wait(8)
            k += A.get_sr(0, 80) + A.get_sr(1, 81) + A.wait(8)
            k += A.store32(0, 4, 0) + A.wait(8) + A.store32(1, 4, 0) + A.wait(8)
            # 2) the mov constant through a register-indexed store
            k += A.mov(5, 0) + A.mov(6, 0x600d0000) + A.wait(8)
            k += A.store32(6, 4, 5) + A.wait(8)
            # 3) load 0x20, store 0x20 + 4 (the next slot) = the load half
            k += A.addr(8, base + 0x20) + A.wait(8) + A.load32(10, 8, 0) + A.wait(8)
            k += A.mov(11, 1) + A.wait(8) + A.iadd(10, 10, 11) + A.wait(8)
            k += A.store32(10, 4, 0) + A.wait(8)
        elif SHAPE == 2:
            k += A.addr(4, base + 0xe0000) + A.wait(8)
            k += A.get_sr(0, 80) + A.get_sr(1, 81) + A.wait(8)
            k += A.mov(5, 0) + A.wait(8)
            k += A.store32(0, 4, 5) + A.wait(8) + A.store32(1, 4, 5) + A.wait(8)
        # 4) the EOT colour store (proven: draw60's registers, this script's
        #    EOT launch; r3 = 0xff000000 | y << 8 | x from r1 + (r1 << 8) + r0).
        #    Then (shapes 0-2) the constant block 0x20 through the image BO.
        if SHAPE != 3:
            k += A.addr(16, IMG) + A.get_sr(0, 80) + A.get_sr(1, 81) + A.wait(8)
        else:
            k += A.addr(16, base + 0x300) + A.get_sr(0, 80) + A.get_sr(1, 81) + A.wait(8)
        k += A.mov(5, 1) + A.wait(8)
        k += A.iadd(3, 1, 1) + A.wait(8)
        for _ in range(7):
            k += A.iadd(3, 3, 3) + A.wait(8)
        k += A.iadd(3, 3, 0) + A.wait(8)
        if SHAPE != 3:
            k += A.mov(6, 0xff000000) + A.wait(8) + A.iadd(3, 3, 6) + A.wait(8)
        k += A.mov(12, 0) + A.wait(8)
        k += A.store32(3, 16, 12) + A.wait(8)
        if SHAPE != 3:
            k += A.addr(20, base + 0x20) + A.wait(8) + A.load32(22, 20, 12) + A.wait(8) + A.store32(22, 16, 12) + A.wait(8)
        if SHAPE in (1, 2, 3):
            k += A.end()
        assert len(k) < 0x7c0, len(k)
        code.map[FEO:FEO + len(k)] = k
        ls = 0x1001f | (((usc + FEO) & 0xffffffff) >> 6) << 38
        ls = (ls & ~0xf0) | 4
        code.map[E0:E0 + 10] = struct.pack('<QH', ls, 0x0108)
        prog = [2, ((usc + E0) & 0xffffffff) | 4]
        if SHAPE != 3:
            f32[0:2] = prog      # shapes 0-2: the EOT rides r32[0..1] (--progs)
        else:
            # shape 3: word 1 (+4/+8) = the EOT program, word 2 = the (still
            # unknown) load word; word 0 quiet so the shader binds nothing
            EOT_PRG = prog
            print('EOT probe 3: fragment block word 1/2 = %#x/%#x, %#x/%#x'
                  % (EOT_PRG[0], EOT_PRG[1], EOT_LOAD[0], EOT_LOAD[1]), flush=True)
        print('EOT probe %d: kernel %d B at code+%#x, EOT program %s, first target %s'
              % (SHAPE, len(k), FEO, ' '.join('%#x' % x for x in prog),
                 'buf+0x300' if SHAPE == 3 else 'IMG'), flush=True)

    if a.bg_sr:
        E3, chunks = 0x3400, 2
        k = A.addr(4, base + 0xe4000) + A.addr(6, base + 0xec000)
        k += A.get_sr(0, 0) + A.get_sr(1, 1) + A.wait(4)
        k += A.iadd_imm(8, 1, 0x20) + A.iadd_imm(9, 0, 0x20) + A.wait(4)
        k += A.store32(8, 4, 0) + A.wait(2) + A.store32(9, 6, 1) + A.wait(2) + A.end()
        code.map[E3 + 0x40:E3 + 0x40 + len(k)] = k
        ls = 0x1001f | (((usc + E3 + 0x40) & 0xffffffff) >> 6) << 38
        ls = (ls & ~0xf0) | chunks << 4 | a.ls_or
        code.map[E3:E3 + 10] = struct.pack('<QH', ls, 0x0108)
        buf.map[0xe4000:0xe8000] = b'\xef\xbe\xad\xde' * (0x4000 // 4)
        buf.map[0xec000:0xf0000] = b'\xef\xbe\xad\xde' * (0x4000 // 4)
        f64[1:3] = [2, ((usc + E3) & 0xffffffff) | 4 * chunks]
        f32[11] |= 0x200
    if a.eot_sr:
        E2, chunks = 0x3000, 2
        k = A.addr(4, base + 0xe0000) + A.addr(6, base + 0xe8000)
        # A[sr0] = sr1 | 0x100, B[sr1] = sr0 | 0x100 (iadd_imm can only add 0..63: use mov+tag via sr)
        k += A.get_sr(0, 0) + A.get_sr(1, 1) + A.wait(4)
        k += A.iadd_imm(8, 1, 0x20) + A.iadd_imm(9, 0, 0x20) + A.wait(4)
        k += A.store32(8, 4, 0) + A.wait(2) + A.store32(9, 6, 1) + A.wait(2) + A.end()
        code.map[E2 + 0x40:E2 + 0x40 + len(k)] = k
        ls = 0x1001f | (((usc + E2 + 0x40) & 0xffffffff) >> 6) << 38
        ls = (ls & ~0xf0) | chunks << 4 | a.ls_or
        code.map[E2:E2 + 10] = struct.pack('<QH', ls, 0x0108)
        buf.map[0xe0000:0xf0000] = b'\xef\xbe\xad\xde' * (0x10000 // 4)
        f32[0:2] = [2, ((usc + E2) & 0xffffffff) | 4 * chunks]
        print('EOT sr program: %#x %#x, kernel %d B' % (f32[0], f32[1], len(k)), flush=True)
    if a.eot_store:
        # EOT: its own ESL at code +0x3000, LoadShader of a store kernel at +0x3040
        E2, chunks = 0x3000, 2
        eot_img = a.eot_store != 'flag'
        if eot_img:
            # handover #7 (B): the EOT writes the tile's pixels to the 1 MiB
            # image BO (general+0x400000), size-checked; proven store32 path
            EW = int(a.eot_store, 0)
            ESH = EW.bit_length() - 1
            assert EW == 1 << ESH and 1 <= EW and EW * EW * 4 <= 0x100000, \
                'EOT image W must be a power of 2 with W*W*4 <= 1 MiB'
            if not img_mapped:
                img = U.BO(dev, vm, gen + 0x400000, 0x100000)
                img.map[:] = b'\xef\xbe\xad\xde' * (0x100000 // 4)
                img_mapped = True
            # r0 = x (sr80), r1 = y (sr81); r2 = (y << sh) + x; r3 = colour
            k = A.get_sr(0, 80) + A.get_sr(1, 81) + A.wait(4)
            k += A.iadd(2, 1, 1) + A.wait(4)
            for _ in range(ESH - 1):
                k += A.iadd(2, 2, 2) + A.wait(4)
            k += A.iadd(3, 1, 1) + A.wait(4)
            for _ in range(7):
                k += A.iadd(3, 3, 3) + A.wait(4)
            k += A.iadd(2, 2, 0) + A.iadd(3, 3, 0) + A.mov(5, 0xff000000) + A.wait(4)
            k += A.iadd(3, 3, 5) + A.wait(4)
            k += A.addr(6, gen + 0x400000) + A.wait(2) + A.store32(3, 6, 2) + A.wait(2)
            k += A.end()
            assert len(k) < 0x7c0, len(k)
            print('EOT image store: %dx%d at %#x (W*W*4 = %#x of 1 MiB)'
                  % (EW, EW, gen + 0x400000, EW * EW * 4), flush=True)
        else:
            k = A.addr(2, base + 0xf0000) + A.mov(4, 0x33333333) + A.mov(8, 0) + A.store32(4, 2, 8) + A.wait(2) + A.end()
        code.map[E2 + 0x40:E2 + 0x40 + len(k)] = k
        ls = 0x1001f | (((usc + E2 + 0x40) & 0xffffffff) >> 6) << 38
        ls = (ls & ~0xf0) | chunks << 4 | a.ls_or
        code.map[E2:E2 + 10] = struct.pack('<QH', ls, 0x0108)
        if not eot_img:
            buf.map[0xf0000:0xf0010] = struct.pack('<4I', *[0xdeadbeef] * 4)
        f32[0:2] = [2, ((usc + E2) & 0xffffffff) | 4 * chunks]
        print('EOT store program: %#x %#x, kernel %d B' % (f32[0], f32[1], len(k)), flush=True)
    if a.bg_store:
        E3, chunks = 0x3400, 2
        k = A.addr(2, base + 0xf0010) + A.mov(4, 0x44444444) + A.mov(8, 0) + A.store32(4, 2, 8) + A.wait(2) + A.end()
        code.map[E3 + 0x40:E3 + 0x40 + len(k)] = k
        ls = 0x1001f | (((usc + E3 + 0x40) & 0xffffffff) >> 6) << 38
        ls = (ls & ~0xf0) | chunks << 4 | a.ls_or
        code.map[E3:E3 + 10] = struct.pack('<QH', ls, 0x0108)
        buf.map[0xf0010:0xf0020] = struct.pack('<4I', *[0xdeadbeef] * 4)
        f64[1:3] = [2, ((usc + E3) & 0xffffffff) | 4 * chunks]
        print('background store program: %#x %#x' % (f64[1], f64[2]), flush=True)
    for item in (x for x in a.set.split(',') if x):
        kind, rest = item.split(':')
        idx, val = rest.split('=')
        (f32 if kind == 'f32' else f64)[int(idx)] = int(val, 0)
        print('set %s[%s] = %s' % (kind, idx, val), flush=True)
    if a.vheap_tags:
        # tag = 0x5_0000_0000 | buffer id << 24 | word offset: a fault VA names its source word
        for bid, off in ((0x31, VHEAP), (0x32, MTILE + 0x800)):
            struct.pack_into('<256Q', buf.map, off, *[0x500000000 | bid << 24 | 8 * j for j in range(256)])
    flags = 1 if (a.frag or a.frag_regs) else 0
    funits = [(base + 0xa0000 + i * UNIT_STRIDE) | UNIT_SIZE << 1 | 1 for i in range(3)] \
        if a.frag_units else [0, 0, 0]
    flags |= (2 if a.own_slot else 0) | (4 if a.own_fl else 0)
    flags |= 8 if a.pm_tags else 0
    flags |= 64 if a.pb_tags else 0
    flags |= 192 if a.pb_tags2 else 0
    flags |= (512 if a.s3d_flags & 1 else 0) | (1024 if a.s3d_flags & 2 else 0)
    if a.pb_fill is not None:
        assert a.pb_fill & 0xffff == 0
        flags |= 64 | 256 | a.pb_fill
    flags |= {0: 0, 1: 16, 2: 32}[a.pm_copy]
    for arr, spec, name in ((f64, a.f64, 'f64'), (f32, a.f32, 'f32')):
        for kv in (x for x in spec.split(',') if '=' in x):
            i_, v_ = kv.split('=')
            arr[int(i_, 0)] = int(v_, 0)
        if spec:
            print('%s: %s' % (name, ' '.join('%#x' % w for w in arr)), flush=True)
    rec = struct.pack('<II8I11Q3Q3QQIIQQ15II19Q3Q',
                      0x32443353 if sovs else (0x324a4154 if ovs else 0x314a4154),
                      flags, *regs32, *regs64, *units,
                      base + MLIST, base + MTILE, base + VHEAP,
                      base + STACK if pages else 0, pages, 0, base + FL38, base + FL58,
                      *f32, 0, *f64, *funits)
    assert len(rec) == 448
    for tail in (ovs, sovs):
        if tail:
            rec += struct.pack('<II', len(tail), 0)
            for o, v in tail:
                rec += struct.pack('<QQ', o, v)
    print('geometry job: buffer %#x, stream %#x' % (base, base + STREAM), flush=True)
    fd = os.open(f, os.O_WRONLY)
    try:
        if a.split is not None:
            os.write(fd, struct.pack('<II', 0x314a4154, flags & ~1) + rec[8:])
            hdr = [int.from_bytes(buf.map[RGN + 5 * i:RGN + 5 * i + 5], 'little') for i in range(32)]
            print('split: TA done, region headers %s' % ' '.join('%x' % h for h in hdr), flush=True)
            for item in (x for x in a.split.strip("'\"").split(',') if '=' in x):
                i, v = item.split('=')
                buf.map[RGN + 5 * int(i):RGN + 5 * int(i) + 5] = int(v, 0).to_bytes(5, 'little')
            hdr = [int.from_bytes(buf.map[RGN + 5 * i:RGN + 5 * i + 5], 'little') for i in range(32)]
            print('split: fragment on region headers %s' % ' '.join('%x' % h for h in hdr), flush=True)
            rec = struct.pack('<II', 0x314a4154, flags | 2048) + rec[8:]
        os.write(fd, rec)
        print('geometry job: write ok', flush=True)
        res = 0
    except OSError as e:
        print('geometry job: write failed: %s' % e, flush=True)
        res = 1
    finally:
        os.close(fd)
    if a.dump:
        for name, off in (('stream', STREAM), ('mlist', MLIST), ('mtile', MTILE), ('vheap', VHEAP),
                          ('unit0', UNITS), ('regions', RGN), ('tails', TAIL),
                          ('stack', STACK), ('fl38', FL38), ('fl58', FL58), ('cstack', CSTACK),
                          ('fbuf0', 0xc0000), ('fbuf1', 0xc4000), ('fbuf2', 0xc8000)):
            w = struct.unpack_from('<8I', buf.map, off)
            print('  %-8s %s' % (name, ' '.join('%08x' % x for x in w)))
        for name, off, size in (('mlist', MLIST, 0x10000), ('mtile', MTILE, 0x10000), ('vheap', VHEAP, 0x10000),
                                ('regions', RGN, 0x8000), ('tails', TAIL, 0x8000)):
            for o in range(0, size, 32):
                w = struct.unpack_from('<8I', buf.map, off + o)
                if any(w):
                    print('  %s+%04x %s' % (name, o, ' '.join('%08x' % x for x in w)))
    if a.eot_store == 'flag':
        print('EOT store word: %#x (0x33333333 = the end-of-tile shader ran)' % struct.unpack_from('<I', buf.map, 0xf0000)[0], flush=True)
    if a.post_compute:
        # the firmware returns the fragment job's pages to the free list at its
        # next event: run that event while this VM (the stack) is still mapped
        st0 = bytes(buf.map[STACK:STACK + 0x400])
        out.map[0:4] = b'\0\0\0\0'
        ms, err = P.run_kernel(dev, cctx, usc, code, stream, state, out,
                               (A.mov(4, 0x22222222) + A.mov(8, 0) + A.store32(4, 2, 8) + A.wait(2)).hex(),
                               32, 32)
        v = struct.unpack_from('<I', out.map, 0)[0]
        print('post-render compute: %s, word %#x' % ('%.1f ms' % ms if ms is not None else err, v), flush=True)
        st1 = bytes(buf.map[STACK:STACK + 0x400])
        ch = [o for o in range(0, 0x400, 4) if st0[o:o + 4] != st1[o:o + 4]]
        print('free-list stack words changed: %d%s' % (len(ch), (' at ' + ' '.join('+%#x' % o for o in ch[:16])) if ch else ''), flush=True)
        for o in sorted(set(c & ~0x1f for c in ch))[:8]:
            print('  stack+%03x %s' % (o, ' '.join('%08x' % x for x in struct.unpack_from('<8I', st1, o))))
        if v != 0x22222222:
            res = 1
        for i, sr in enumerate(SRS):
            w = struct.unpack_from('<1024I', buf.map, 0xc0000 + i * 0x1000)
            idx = [j for j, x in enumerate(w) if x != 0xdeadbeef]
            print('sr%d: %d words: %s' % (sr, len(idx), ' '.join('%d:%#x' % (j, w[j]) for j in idx[:24])), flush=True)
        for kk, (hi, di) in enumerate(PAIRS):
            for nm, off in (('A', 0), ('B', 0x1000)):
                w = struct.unpack_from('<1024I', buf.map, 0xd0000 + kk * 0x2000 + off)
                idx = [j for j, x in enumerate(w) if x != 0xdeadbeef]
                print('pair %d:%d %s: %d words: %s' % (hi, di, nm, len(idx), ' '.join('%d:%#x' % (j, w[j]) for j in idx[:16])), flush=True)
        if a.vs0 == 3:
            w = struct.unpack_from('<64I', buf.map, 0xd8000)
            print('VS threads (sr80 stored): %s' % ' '.join(str(j) for j, x in enumerate(w) if x != 0xdeadbeef), flush=True)
        if a.frag_prog == 3:
            for i, sr in enumerate(FSR):
                w = struct.unpack_from('<1024I', img.map, i * 0x10000)
                hit = [(j, x) for j, x in enumerate(w) if x != 0xdeadbeef]
                print('FS sr%d: %d px; %s' % (sr, len(hit), ' '.join('%d:%#x' % h for h in hit[:6] + hit[len(hit) // 2:len(hit) // 2 + 3] + hit[-3:])), flush=True)
        if a.frag_prog in (4, 5):
            npix = img_w * img_h
            w = struct.unpack_from('<%dI' % npix, img.map, 0)
            hit = [j for j, x in enumerate(w) if x != 0xdeadbeef]
            print('image: %d pixels written; first %s last %s' % (len(hit), ' '.join('%d:%#x' % (j, w[j]) for j in hit[:3]), ' '.join('%d:%#x' % (j, w[j]) for j in hit[-3:])), flush=True)
            if a.img_out:
                open(a.img_out, 'wb').write(bytes(img.map[:npix * 4]))
        if a.frag_prog == 2:
            for nm, off in (('FS A[sr0] = sr1+0x20', 0xf4000), ('FS B[sr1] = sr0+0x20', 0xf8000), ('FS lin_id', 0xfc000)):
                w = struct.unpack_from('<1024I', buf.map, off)
                hit = [(j, x) for j, x in enumerate(w) if x != 0xdeadbeef]
                print('%s: %d hits %s' % (nm, len(hit), ' '.join('%d:%#x' % h for h in hit[:24])), flush=True)
        if a.vs0 == 2:
            for nm, off in (('VS A[sr80] = sr0+0x20', 0xd8000), ('VS B[sr0] = sr80+0x20', 0xdc000)):
                w = struct.unpack_from('<4096I', buf.map, off)
                idx = [j for j, x in enumerate(w) if x != 0xdeadbeef]
                print('%s: %d words: %s' % (nm, len(idx), ' '.join('%d:%#x' % (j, w[j]) for j in idx[:24])), flush=True)
        if a.count:
            print('invocations: end of tile %d, background %d' % (struct.unpack_from('<I', buf.map, 0xf0100)[0], struct.unpack_from('<I', buf.map, 0xf0200)[0]), flush=True)
        if a.bg_store:
            print('background store word after the post-render job: %#x' % struct.unpack_from('<I', buf.map, 0xf0010)[0], flush=True)
        if a.eot_sr:
            for name, off in (('A[sr0] = sr1+0x20', 0xe0000), ('B[sr1] = sr0+0x20', 0xe8000), ('bg C[sr0]', 0xe4000), ('bg D[sr1]', 0xec000)):
                w = struct.unpack_from('<4096I', buf.map, off)
                idx = [i for i, x in enumerate(w) if x != 0xdeadbeef]
                vals = sorted(set(w[i] for i in idx))
                print('%s: %d words written, index %s..%s, %d distinct values: %s' % (
                    name, len(idx), idx[0] if idx else '-', idx[-1] if idx else '-', len(vals),
                    ' '.join('%#x' % v for v in vals[:12])), flush=True)
                print('   first: %s' % ' '.join('%d:%#x' % (i, w[i]) for i in idx[:40]), flush=True)
        if a.eot_store and a.eot_store != 'flag':
            w = struct.unpack_from('<%dI' % (EW * EW), img.map, 0)
            hit = [j for j, x in enumerate(w) if x != 0xdeadbeef]
            print('EOT image: %d pixels written; first %s last %s' % (len(hit),
                  ' '.join('%d:%#x' % (j, w[j]) for j in hit[:3]),
                  ' '.join('%d:%#x' % (j, w[j]) for j in hit[-3:])), flush=True)
            if a.img_out:
                open(a.img_out, 'wb').write(bytes(img.map[:EW * EW * 4]))
        if a.eot_pbe is not None and a.eot_pbe != 3:
            w = struct.unpack_from('<8I', buf.map, 0xe0000)
            print('EOT probe %d: buf+0xe0000 %s' % (a.eot_pbe, ' '.join('%08x' % x for x in w)), flush=True)
            if img is not None:
                wi = struct.unpack_from('<%dI' % (len(img.map) // 4), img.map, 0)
                hit = [j for j, x in enumerate(wi) if x != 0xdeadbeef]
                print('EOT probe %d: image BO words written %d; first %s' % (a.eot_pbe, len(hit),
                      ' '.join('%d:%#x' % (j, wi[j]) for j in hit[:4])), flush=True)
        if a.eot_store == 'flag':
            print('EOT store word after the post-render job (cache flushed): %#x' % struct.unpack_from('<I', buf.map, 0xf0000)[0], flush=True)
    if a.eot_pbe == 3:
        print('EOT probe 3: colour word at buf+0x300 = %#x' % struct.unpack_from('<I', buf.map, 0x300)[0],
              flush=True)
    # an after-job compute check runs from the shell script
    return res


if __name__ == '__main__':
    sys.exit(main())
