#!/usr/bin/env python3
"""G10P VDM control stream builder (Apple A11).

Builds the VDM control stream for the debug A11 GPU, both in the shape
`device/g10p-ta.py` emits today (one combined Rogue-order PPP_STATE_UPDATE
block) and in the split-block layout recovered from AGXMetalA11 (one
PPP_STATE_UPDATE per state group, each payload prefixed by a Rogue
STATE_HEADER presence bitmap).

Named-field packing is driven by Mesa's public CSBgen XML
(rogue_vdm.xml / rogue_ppp.xml, MIT, (c) Imagination Technologies). The XML
is NOT part of this repository. Fetch it once with:

    gh api repos/openbsd/xenocara/contents/lib/mesa/src/imagination/csbgen/rogue_vdm.xml \\
       -H "Accept: application/vnd.github.raw" > rogue_vdm.xml
    gh api repos/openbsd/xenocara/contents/lib/mesa/src/imagination/csbgen/rogue_ppp.xml \\
       -H "Accept: application/vnd.github.raw" > rogue_ppp.xml

and put both files either next to this script, in ~/.cache/g10p-re/, or in
the directory named by $G10P_ROGUE_XML. Without them, named-field packing
is unavailable but the G10-specific block builders (Apple's block layout,
the VsStateToken) still work; everything they need is inline.

Evidence tags in comments: [static (0x...)] = disassembled AGXMetalA11,
[device-proven] = ran on the A11 (see GPU-WIP/kb/A11-GPU-G10P-RENDER.md),
[hypothesis] = not yet verified.
"""

import argparse
import math
import os
import struct
import sys
import xml.etree.ElementTree as ET

# ---------------------------------------------------------------- XML side

_XML_DIRS = [os.path.dirname(os.path.abspath(__file__)),
             os.path.expanduser('~/.cache/g10p-re')]


class Xml:
    """Minimal reader for the Mesa csbgen XML subset (structs + enums)."""

    def __init__(self, path):
        self.structs = {}
        self.enums = {}
        root = ET.parse(path).getroot()
        for child in root:
            if child.tag == 'struct':
                fields = []
                for f in child:
                    if f.tag != 'field':
                        continue
                    fields.append({
                        'name': f.get('name'),
                        'start': int(f.get('start')),
                        'end': int(f.get('end')),
                        'type': f.get('type'),
                        'default': f.get('default'),
                    })
                self.structs[child.get('name')] = fields
            elif child.tag == 'enum':
                self.enums[child.get('name')] = {
                    v.get('name'): int(v.get('value'), 0) for v in child}

    def pack(self, struct, **fields):
        """Pack one 32-bit word of `struct`. Missing fields use the enum
        default if any, else 0. Enum-typed fields accept names."""
        word = 0
        for f in self.structs[struct]:
            v = fields.get(f['name'])
            if v is None:
                d = f.get('default')
                v = self.enums.get(f['type'], {}).get(d, 0) if d else 0
            elif isinstance(v, str):
                v = self.enums[f['type']][v]
            n = f['end'] - f['start'] + 1
            word |= (int(v) & ((1 << n) - 1)) << f['start']
        return word


def _load():
    """Load the two Rogue XML files; return (vdm, ppp) or raise."""
    dirs = list(_XML_DIRS)
    env = os.environ.get('G10P_ROGUE_XML')
    if env:
        dirs.insert(0, env)
    for d in dirs:
        v, p = os.path.join(d, 'rogue_vdm.xml'), os.path.join(d, 'rogue_ppp.xml')
        if os.path.exists(v) and os.path.exists(p):
            return Xml(v), Xml(p)
    raise FileNotFoundError(
        'rogue_vdm.xml / rogue_ppp.xml not found; see the docstring at the '
        'top of this file for how to fetch them')


_VDM = None
_PPP = None

def vdm():
    global _VDM
    if _VDM is None:
        _VDM, _ = _load()
    return _VDM


def ppp():
    global _PPP
    if _PPP is None:
        _, _PPP = _load()
    return _PPP


# ----------------------------------------------------------- frame helpers

def frame(payload_words, addr):
    """PPP_STATE_UPDATE framing: one 8-byte header for a block.

    word0 = (len(payload) << 8) | (addr >> 32), word1 = addr & 0xffffffff.
    [static: AGXMetalA11 encodeAndEmitRenderState 0x209d453fc, all blocks]
    """
    if not (0 <= addr < 1 << 48):
        raise ValueError('addr out of 48-bit range')
    return [(len(payload_words) << 8) | (addr >> 32), addr & 0xffffffff] + list(payload_words)


def ppp_block(presence, words):
    """One PPP block: presence bitmap word + state words (Rogue order).

    Every G10 PPP block emitted by AGXMetalA11 starts with a STATE_HEADER
    presence bitmap (bits from rogue_ppp.xml STATE_HEADER): block 0x2f =
    0xc00 (region_clip|viewport), 0x2c = 0x1f (ispctl|fa|fb|ba|bb),
    0x30 = 0x210000 (wclamp|ppp_ctrl), block 2 = 0x20000 (outselects),
    0x31 = 0x20 (ispctl_dbsc).
    [static (0x209d46aa4..0x209d46d1c)]
    """
    return [presence, *words]


# Rogue presence bits (rogue_ppp.xml STATE_HEADER), kept here so the G10
# paths need no XML at runtime.
PRES = {
    'ispctl': 0x1, 'ispctl_fa': 0x2, 'ispctl_fb': 0x4,
    'ispctl_ba': 0x8, 'ispctl_bb': 0x10, 'ispctl_dbsc': 0x20,
    'pds_state_ptr0': 0x40, 'pds_state_ptr1': 0x80,
    'pds_state_ptr2': 0x100, 'pds_state_ptr3': 0x200,
    'region_clip': 0x400, 'viewport': 0x800,
    'wclamp': 0x10000, 'outselects': 0x20000,
    'varying_word0': 0x40000, 'varying_word1': 0x80000,
    'varying_word2': 0x100000, 'ppp_ctrl': 0x200000,
    'stream_out_size': 0x400000, 'stream_out_program': 0x800000,
    'context_switch': 0x1000000, 'pres_terminate': 0x2000000,
}

# G10 (Apple) out-of-line presence words, as emitted by the driver:
APPLE_DBSC = PRES['ispctl_dbsc']                      # {0x20, 0}
APPLE_OUTSEL = PRES['outselects']                     # {0x20000, OUTSEL=0}
APPLE_ISP = 0x1f                                      # ispctl|fa|fb|ba|bb
APPLE_CLIP_VP = PRES['region_clip'] | PRES['viewport']  # 0xc00
APPLE_WCLAMP_PPP = PRES['wclamp'] | PRES['ppp_ctrl']  # 0x210000
TERMINATE_HDR = PRES['pres_terminate']                # 0x02000000

STREAM_TERMINATE = 0xc0000000  # VDM_STATE block_type 6 (rogue_vdm.xml)


def terminate_block():
    """PPP terminate block: framing + {0x02000000, TERMINATE0, TERMINATE1}.

    Same constants Apple's init path leaves in the command buffer and the
    A10 self-test used; [device-proven on A10; matches Apple's G10P
    framing in encodeAndEmitRenderState]. TERMINATE0/1 payload words are
    passed through unchanged from the render-pass setup.
    """
    return [TERMINATE_HDR, 0x00040001, 0]


def region_clip(w32, h32, mode=0):
    """Apple's region clip words for a w×h pixel target.

    (pix-1)>>5 per axis, 9-bit fields; word0 = right | left<<16,
    word1 = bottom | top<<16. Apple zero-fills top/left (mode 0).
    [static (0x209d4ebf0..: ucvtf/ushr path and the 0x50ec staging store)]
    """
    cx = min((w32 - 1) >> 5, 0x1ff)
    cy = min((h32 - 1) >> 5, 0x1ff)
    return [(cx & 0x1ff) | ((0) << 16), (cy & 0x1ff) | ((0) << 16)]


def viewport(w, h):
    """Apple's viewport: {a0, m0, a1, m1, a2, m2} with
    a = (w/2, w/2, h/2, -h/2, 0.0, 1.0) in f32.
    [static (0x209d4ec0c..0x209d4ec24: f0 = w/2, s0 = -h/2, m2 = 1.0f)]
    """
    return list(struct.unpack('<6I', struct.pack(
        '<6f', w / 2.0, w / 2.0, h / 2.0, -h / 2.0, 0.0, 1.0)))


def isp_words(ispctl=0x40000, ispa_f=0x002e0f00, ispb_f=0x0e000000,
              ispa_b=None, ispb_b=None):
    """Apple's ISP block payload (presence is separate): ISPCTL, ISPA_f,
    ISPB_f, ISPA_b, ISPB_b. Apple always emits the back-face copies
    (front == back by default).
    [static (0x209d46b00..0x209d46c14; constants at 0x209ebd7c8/d70)]
    """
    if ispa_b is None:
        ispa_b = ispa_f
    if ispb_b is None:
        ispb_b = ispb_f
    return [ispctl, ispa_f, ispb_f, ispa_b, ispb_b]


def apple_render_blocks(w=64, h=64, wclamp=0x1e3ce508, ppp_ctrl=0x4a0,
                        outsel=0, fragment=None):
    """Apple's render-state blocks, in Apple's emission order
    (encodeAndEmitRenderState 0x209d453fc): the (unconditional) fragment
    program block, then dirty-bit 2 (OUTSEL), 0x2c (ISP), 0x2f (clip+vp),
    0x30 (wclamp+ppp_ctrl), 0x31 (DBSC).

    fragment: (presence, w1, addr, w4) for the fragment-program block or
    None to omit it (the only block whose presence bitmap is unknown;
    see [static] note in kb/A11-GPU-G10P-RENDER.md, deliverable 1e).
    """
    blocks = []
    if fragment is not None:
        presence, w1, addr, w4 = fragment
        lo, hi = addr & 0xffffffff, (addr >> 32) & 0xffffffff
        blocks.append(('fragment', [presence, w1, lo, hi, w4]))
    blocks.append(('outsel', ppp_block(APPLE_OUTSEL, [outsel])))
    blocks.append(('isp', ppp_block(APPLE_ISP, isp_words())))
    blocks.append(('clipvp', ppp_block(APPLE_CLIP_VP,
                                       region_clip(w, h) + viewport(float(w), float(h)))))
    blocks.append(('wclamp', ppp_block(APPLE_WCLAMP_PPP, [wclamp, ppp_ctrl])))
    blocks.append(('dbsc', ppp_block(APPLE_DBSC, [0x0])))
    return blocks


# --------------------------------------------------- VsStateToken (G10)

def vs_token(cfg, enc, arg_a=0, arg_b=0):
    """VsStateToken ctor, AGXMetalA11 0x209d616f8, exactly as disassembled.

    cfg: dict with keys reg_count (cfg+0x0), out_count (cfg+0xc),
         vary_lo (cfg+0x8), vary_hi (cfg+0x10)
    enc: dict with keys u32_0x08, u32_0x10, u32_0x54, u8_0x00, u8_0x24,
         u8_0x50, u8_0x58 (fields of G1010::ESLEncoder; from the encoder
         object, not from the shader bytes)
    arg_a: bool/int -> if 0, token word0 gets 0x8040 (bit 15 + bit 6)
    arg_b: int in [0,3] -> flatshade_control in bits 1:2 (Rogue VDM_STATE0)

    Returns [w0, w1, w2, w3]. The ESL address is NOT in here on Apple's
    path: at emit time (emitVertexProgramVariantAndArguments 0x209d51dec)
    word2's upper 26 bits are replaced by ESL_va & ~0x3f; word2's low 6
    bits survive. See emit_token().
    """
    out_count = cfg['out_count'] & 0xff
    if out_count < 9:
        cam = 0x4000
    elif out_count < 25:
        cam = 0x2000
    elif out_count < 33:
        cam = 0x1800
    elif out_count < 65:
        cam = 0x1000
    elif out_count < 129:
        cam = 0x0800
    else:
        cam = 0x0400
    w0 = 0x48000000 | cam
    if not arg_a:
        w0 |= 0x8040            # VDM_STATE0.uvs_scratch_size_select | G10 bit 15
    w0 |= (arg_b & 3) << 1      # flatshade_control

    t = max(cfg['reg_count'], enc.get('u32_0x54', 0)) + 0x1f
    v = 0 if (t >> 5) == 8 else (t >> 4) & 0xe
    w1 = 2 if t < 0x20 else v
    w1 |= ((enc.get('u8_0x58', 0) << 1) + 0xe) & 0x1f0
    w1 |= ((enc.get('u8_0x00', 0) << 7) + 0x180) & 0xe00

    diff = (enc.get('u32_0x10', 0) - enc.get('u32_0x08', 0)) & 0xffffffff
    v = (diff >> 6) & 3 if (diff & 0x1fffff00) == 0 else 0
    n = max(enc.get('u8_0x50', 0), enc.get('u8_0x24', 0))
    n = 2 * n - 1 if n else 0
    q = (n + 0x10) // 0x10
    w2 = v | (0 if q == 0x10 else (q << 2) & 0xf)

    return [w0 & 0xffffffff, w1 & 0xffffffff, w2 & 0xffffffff, out_count]


def vs_token_position_only(esl_va, out_count=4, w1=2, flatshade=0, low6=0):
    """The token form g10p-ta.py emits today: word1 = 2 (zeroed encoder
    bytes), word2 = (esl_va & ~0x3f) | low6, word3 = output count.

    This is what the device has accepted so far (draw05/06/07); the exact
    low 6 bits of word2 (VaryingCount) have not been isolated.
    [device-proven for w0/w2-va/w3; w1=2 hypothesis]
    """
    w0 = 0x4800c040 | ((flatshade & 3) << 1)
    return [w0, w1, (esl_va & ~0x3f) | (low6 & 0x3f), out_count & 0xff]


def emit_token(words, esl_va):
    """Apply the emission rewrite from emitVertexProgramVariantAndArguments
    (0x209d51dec): word2's upper 26 bits are replaced by esl_va & ~0x3f,
    keeping word2's low 6 bits."""
    w = list(words)
    w[2] = (esl_va & ~0x3f) | (w[2] & 0x3f)
    return w


# ----------------------------------------- stream pieces (today's format)

STREAM_TERM = 0xc0000000
TERMINATE_HWORD = 0x6e440600  # INDEX_LIST0, index_size=B32, topology=TRI_LIST, count/offset/split present


def draw_nonindexed(count, instances=1):
    """The exact INDEX_LIST block g10p-ta.py emits for --draw
    (0x6e440600, count, instances-1, offset=0, split=0xaa).
    [matches Apple's drawPrimitives non-indexed form 0x209e60be4]"""
    return [0x6e440600, count, instances - 1, 0, 0xaa]


def current_stream(draw, ppp_block, vdm_words, stream_addr):
    """Reproduce the stream device/g10p-ta.py writes NOWg for
    `--draw N --ppp '...' [--vdm-state h,w1,outs]`, as a list of words for
    STREAM. `ppp_block` is the PPP_STATE_UPDATE payload for STREAM+0x100
    exactly as g10p-ta.py builds it; `stream_addr` is the GPU address of
    STREAM; `vdm_words` is the 4-word VDM_STATE or [] for no --vdm-state.

    Returns (stream_words, block_words): words for STREAM and for
    STREAM+0x100 respectively. The framing's high half (word count << 8)
    and the block's own address are filled from `stream_addr`.
    """
    st = stream_addr + 0x100
    block_words = ppp_block
    words = [(len(block_words) << 8) | (st >> 32), st & 0xffffffff]
    words += vdm_words + draw_nonindexed(draw) + [STREAM_TERM]
    return words, block_words


def combined_ppp_block(opts=None):
    """The single combined Rogue-order PPP_STATE_UPDATE g10p-ta.py builds
    for --ppp, byte-for-byte (same presence-bit choices, same defaults).

    Defaults match AGXMetalA11 render-context init (0x209d4ebd0..):
    ispctl=0x40000, ispa=ispb front==back (0x2e0f00 / 0x0e000000),
    viewport 32/32/32/-32/0/1, wclamp 0x1e3ce508, ppp_ctrl 0x4a0,
    outsel 0x04000000  <-- Apple emits 0 (see apple_render_blocks) -->
    """
    o = dict(ispctl=0x40000, ispa=0x002e0f00, ispb=0x0e000000,
             outsel=0x04000000, pppctrl=0x4a0, vp=1, wclamp=0x1e3ce508,
             back=1, clip=1)
    if opts:
        o.update(opts)
    hdr = 1 | 2 | 4 | 1 << 16 | 1 << 17 | 7 << 18 | 1 << 21 | 1 << 25
    words = [o['ispctl'], o['ispa'], o['ispb']]
    if o['back']:
        hdr |= 8 | 16 | 32
        words += [o['ispa'], o['ispb'], 0]
    if o['clip']:
        hdr |= 1 << 10
        words += [1, 1]
    if o['vp']:
        hdr |= 1 << 11
        words += viewport(64, 64)
    words += [o['wclamp'], o['outsel'], 0, 0, 0, o['pppctrl'], 0x00040001, 0]
    return [hdr] + words


def vdm_state_from_args(spec, usc):
    """Parse --vdm-state 'h,w1,outs' like g10p-ta.py: ESL goes at usc+0x800."""
    h, w1, outs = (int(x, 0) for x in spec.split(','))
    return [h, w1, (usc + 0x800) & 0xffffffc0, outs]


# ----------------------------------------------------------------- CLI

def _hx(words):
    return ' '.join('%08x' % w for w in words)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('check', help='self-checks: XML packing vs known constants')
    p.add_argument('--xml', action='store_true', help='also exercise the XML path')

    p = sub.add_parser('token', help='print the VsStateToken for a position-only VS')
    p.add_argument('--esl', type=lambda s: int(s, 0), default=0x1000)
    p.add_argument('--out-count', type=lambda s: int(s, 0), default=4)
    p.add_argument('--w1', type=lambda s: int(s, 0), default=2)
    p.add_argument('--low6', type=lambda s: int(s, 0), default=0)

    p = sub.add_parser('current', help='print the exact stream g10p-ta.py emits today')
    p.add_argument('--draw', type=int, default=3)
    p.add_argument('--ppp', action='store_true', help='include the combined PPP block (as --ppp)')
    p.add_argument('--vdm-state', default=None, help='h,w1,outs')

    p = sub.add_parser('apple', help="print Apple's split-block layout")
    p.add_argument('--w', type=lambda s: int(s, 0), default=64)
    p.add_argument('--h', type=lambda s: int(s, 0), default=64)

    a = ap.parse_args(argv)
    if a.cmd == 'token':
        print(_hx(vs_token_position_only(a.esl, a.out_count, a.w1, low6=a.low6)))
        return 0
    if a.cmd == 'current':
        blk = combined_ppp_block() if a.ppp else [0x02000000, 0x00040001, 0]
        usc = 0x1000  # placeholder base; real value is the USC heap GPU VA
        vs = vdm_state_from_args(a.vdm_state, usc) if a.vdm_state else []
        stream, blk = current_stream(a.draw, blk, vs, 0)
        print('stream words (%d): %s' % (len(stream), _hx(stream)))
        print('block words  (%d): %s' % (len(blk), _hx(blk)))
        return 0
    if a.cmd == 'apple':
        for name, blk in apple_render_blocks(a.w, a.h):
            print('%-8s %2d words: %s' % (name, len(blk), _hx(blk)))
        print('%-8s %2d words: %s' % ('terminate', 3, _hx(terminate_block())))
        return 0
    if a.cmd == 'check':
        ok = True
        # Known-good vectors (device + Apple statics).
        tok = vs_token_position_only(0x1000, 4)
        ok &= tok == [0x4800c040, 2, 0x1000, 4]
        ok &= draw_nonindexed(3) == [0x6e440600, 3, 0, 0, 0xaa]
        ok &= combined_ppp_block()[0] & 0x02000000 != 0
        blocks = dict(apple_render_blocks())
        ok &= blocks['outsel'] == [0x00020000, 0x0]
        ok &= blocks['isp'] == [0x1f, 0x40000, 0x2e0f00, 0xe000000, 0x2e0f00, 0xe000000]
        ok &= blocks['dbsc'] == [0x20, 0]
        ok &= blocks['wclamp'] == [0x210000, 0x1e3ce508, 0x4a0]
        ok &= blocks['clipvp'][0] == 0xc00 and len(blocks['clipvp']) == 9
        s, blk = current_stream(3, combined_ppp_block(), [], 0)
        ok &= s == [(len(combined_ppp_block()) << 8) | 0, 0x100,
                    0x6e440600, 3, 0, 0, 0xaa, STREAM_TERM]
        s2, _ = current_stream(3, combined_ppp_block(),
                               [0x4800c040, 2, 0x800, 4], 0)
        ok &= s2 == [(len(combined_ppp_block()) << 8) | 0, 0x100,
                     0x4800c040, 2, 0x800, 4,
                     0x6e440600, 3, 0, 0, 0xaa, STREAM_TERM]
        print('builtin vectors:', 'ok' if ok else 'FAIL')
        if a.xml:
            try:
                v, p = _load()
                assert v.pack('VDM_STATE0', block_type='VDM_STATE_UPDATE',
                              vs_data_addr_present=1, cam_size=0x80,
                              uvs_scratch_size_select='ONE') | 0x8000 == 0x4800c040
                assert v.pack('INDEX_LIST0', block_type='INDEX_LIST',
                              index_count_present=1,
                              index_instance_count_present=1,
                              index_offset_present=1,
                              split_count_present=1,
                              index_size='B32',
                              primitive_topology='TRI_LIST') == 0x6e440600
                print('xml vectors     : ok')
            except Exception as e:
                ok = False
                print('xml vectors     : FAIL (%s)' % e)
        return 0 if ok else 1
    return 2


if __name__ == '__main__':
    sys.exit(main())
