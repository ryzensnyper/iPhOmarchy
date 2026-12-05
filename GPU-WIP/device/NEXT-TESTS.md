# NEXT-TESTS — the fragment side for a binned primitive, ranked

Prepared 2026-12-05 (fifth offline round, updated after draw17–23).
Binning works (draw15: the VS token had rasterizer discard set;
`--vdm-state 0x48004000,2,4`). The fragment job now visits a binned tile
and the parameter buffer holds real TA output (the ISP state page and
per-tile control streams — decoded in the KB § "(c1)"), but the
fragment-shader probe records **0 hits**: the ISP has our ESL pointer and
never launches the FS. Every test below aims at that launch.

**No kernel change is needed for any test here** — they are all
control-stream or fragment-register value changes that `g10p-ta.py`
reaches. The `debug/t8015-ta-fields` kernel (TAJ2 `--sta`/`--cmd`) stays
as is.

**Success** for every test: the `FS A[sr0] = sr1+0x20: N hits` lines (and
`FS B…`/`FS lin_id`) report **N > 0** while the run stays non-hanging
(TA + fragment + post-render compute all complete, canary word
`0x11111111` alive).

**Baseline (every test starts from this; `--vs-pos` unquoted —
`gpu-ta.sh` expands `$TA_ARGS` unquoted):**

    cd ~/iPhOmarchy/GPU-WIP/device
    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --ppp apple --vdm-state 0x48004000,2,4 --frag-prog 2

    TA_ARGS='<the same args>' sh /run/t/gpu-ta.sh

The baseline's `PPP block 0` line must print
`000000c0 00000002 00002808 0000002c 00000000` (the fragment block) and
`VDM state: 48004000 00000002 00000800 00000004` (discard off). argparse
keeps only the **last** copy of a repeated option, so overrides are
comma-separated inside one option (`--ppp apple,outsel=0x10000`, never a
second `--ppp`; `--frag-bufs 4,5`, never two `--frag-bufs`).

**Already run — do not repeat.** draw08a–e, draw09a–h, draw10a–c,
draw11a–d (stream shape, OUTSEL 0, varyings, topologies, full-screen
triangle, PPP_CTRL 0, TE_MTILE 1–3, fragment block, R32 permutations);
the differential round's T1–T6 and draw12a–i; draw13-1..11 (StartTA
fields via TAJ2); draw14-1..4 (`--ctx-bufs`/`--r64 0` with discard on);
draw15-1/2 (the discard fix — **binning**); draw16-1/2 (FS probe = 0
hits); **draw17–23**: OUTSEL bit 16 (inert), fragment presence 0x180
(**hangs the TA — G10 is 0xc0**), `--frag-w3 -1` zeroed varyings table
(inert), ISP control 0/0x200/0x10000 (inert), `--r18` 0x100/0x200
(fragment job times out; **0x10038 must match the TA's 0x10140**; 0/0 is
consistent), `--f32 9=2` and `--f64 17=0x100000014` (no change),
`--frag-ls-layout` 47/54 and `--frag-hdr 0` (no change), `--count` (bg/EOT
run on 2 tiles with binning — the FS never launches); **draw24–27**: T1–T5
and M1 of this file (all 0 hits; `--f32 13=1` and `--f32 14=1` time the
fragment job out; PB +0c is a tiler-written constant, +10 is our control
word), scissor array + control 0x10000/0x50000 (no change).

---

## 1. T1 — scissor/depth-bias array bases (rank 1, risk low)

**D1 row:** 3D R64[4]/[5] (RGX 0x15108/0x15100) = the G11
`isp_scissor_base`/`isp_dbias_base`; ours are 0 while the dsc block
`{0x20, 0}` indexes entry 0 — with G11 semantics the ISP reads entry 0
from address 0. `--frag-bufs 4,5` maps zeroed 16 KiB buffers into those
slots and `--scissor` fills entry 0 with a full-target rect
`{max_x=0x7fff, min_x=0, max_y=0x7fff, min_y=0}` (8-byte G11 entries; a
zeroed entry would be an empty scissor). This **replaces** the baseline's
`--frag-bufs 16`.

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 4,5 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --ppp apple --vdm-state 0x48004000,2,4 --frag-prog 2 \
        --scissor

Expected: `fragment r64[4] -> buffer …c0000`, `fragment r64[5] -> buffer
…c4000`, `scissor array: entry 0 = full target`.

- **FS hits > 0:** the ISP needed the arrays; keep the buffers.
- **No change:** either the G10's 0x15108/0x15100 are not scissor/bias
  bases, or scissor-enable is off in the G10 control word (0x40000) and
  the arrays are unread — go to T2.
- **Fault:** the bases are live and something else in the entry layout is
  wrong; the fault VA names the read.

## 2. T2 — the varying-counts block (rank 2, risk low)

**D1 row:** G11 emits `{0xC0000, counts_32, counts_16}` with every VS
state; we emit none. `--vcounts 0,0` adds it (3 words) immediately before
the VS token.

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;-1.0,1.0;1.0,-1.0 \
        --draw 3 --ppp apple --vdm-state 0x48004000,2,4 --frag-prog 2 \
        --vcounts 0,0

Expected: a new `PPP block 6 … 000c0000 00000000 00000000` and the
terminate block becoming block 7 (the stream framing shifts by one
block).

- **FS hits > 0:** the ISP needed the counts block present.
- **No change:** inert (expected for zero varyings); keep it out.

## 3. T3 — the zero 3D fragment registers (rank 3, risk low)

**D1 rows:** f64[7] (0x15020) = G11's `0xc000 | dbias_is_int` flags word,
f64[8] (0x15048) = `height<<32 | width`, f32[13] (0x14658) = 1 in G11's
`{0x1f,0,0,1,0}` tail. All ours are 0. (f32[9]/tib is done: draw21, =2,
no change; f64[18] is done: draw20.)

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --ppp apple --vdm-state 0x48004000,2,4 --frag-prog 2 \
        --f64 7=0xc000,8=0x400000000040 --f32 13=1

Expected: the `f64:`/`f32:` lines show the overrides; the record digest
changes only in those words.

- **FS hits > 0:** one of the three was needed (bisect with single
  overrides: `--f64 8=0x400000000040` is the likeliest — the target size).
- **No change:** they stay 0; note it.
- **Fault:** the value is wrong for that register (e.g. 0x15020 is not
  the flags word on G10); the fault names it.

## 4. T4 — the tib-words-written bits in the fragment counts word (rank 4, risk low)

**D1 row:** fragment block word 1 = `counts | tib<<15` on G11, with bits
15–31 all-ones when the shader writes the last tilebuffer word. Ours = 2
(no tib bits). Only `--frag-hdr 0` was tried (draw22) — it showed the
word reaches the ISP state page (its word 0 follows it) but not what a
non-zero tib does.

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --ppp apple --vdm-state 0x48004000,2,4 --frag-prog 2 \
        --frag-hdr 0xffff8002

Expected: `PPP block 0 … 000000c0 ffff8002 …`, and the ISP state page's
word 0 (`pb 0xff` dmesg, needs the unfiltered log) becomes `ffff8002`.

- **FS hits > 0:** the ISP needed the tilebuffer-write mask.
- **No change:** keep 2 (Apple's background/EOT value).

## 5. T5 — everything combined (rank 5, risk low)

**D1 rows:** T1+T2+T3. Run only after the singles; if this works and the
singles did not, bisect. One option per flag — comma-joined lists, no
repeated flags.

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 4,5 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --ppp apple --vdm-state 0x48004000,2,4 \
        --frag-prog 2 --scissor --vcounts 0,0 \
        --f64 7=0xc000,8=0x400000000040 --f32 13=1

- **FS hits > 0:** bisect down to the minimal working set; that set is
  the G10 fragment-state recipe.
- **No change:** the stream-side fragment state is exhausted — the
  remaining suspects are in the firmware/ISP path (see M1/M2).

## 6. M1 (measurement) — the ISP state page's second control word

The state page (pb 0xff) shows `+0c: 00040000` **and** `+10: 00040000` —
two control-shaped words where our PPP block has one, and the KB's (c1)
decode could not name the second. After a binned run with
`--ppp apple,ispctl=X` for X in {0, 0x200, 0x10000, 0x40000}, record the
`pb 0xff` page (unfiltered dmesg) and check whether +10 tracks +0c (the
same word stored twice) or stays 0x40000 (an independent word — likely a
second control plane the FS launch reads). Also record +20…+44 across
two runs with different vertex positions: words that change are vertex
data; words that do not are state.

Risk: none (read-only observation around existing runs).

## 7. M2 (measurement) — the mask word and the second control-stream block

pb 0xd7 holds two primitive blocks: `2c170000` (mask_fmt 3) and, at
+0x80, `2c110000 … ffffff80` (mask_fmt 0 with the mask word `ffffff80`);
pb 0xe2 holds one. After a run with `--draw 6` (two triangles) and with a
full-screen triangle, dump the tile control-stream pages again and record
how the block count, mask words and `prim_base` offsets move. This nails
the SIPF2 mask encoding on G10 and whether the FS launch is per-block or
per-tile.

Risk: none.

---

## If T1–T5 all leave the FS probe at 0 hits

The stream-side fragment state is then exhausted and the remaining
suspects are in the firmware/ISP path, in this order: the state page's
second control word (M1), the mask/block semantics (M2), the
depth/visibility path (no depth buffer is bound — compare the G11
kernel's no-depth configuration word by word with ours before changing
anything), and the TA's control-stream builder itself (which units
`isp_state_size=3` covers). The next RE target is the firmware's ISP/FS
launch path — what reads the state page and starts the USC — not another
VDM-stream word.
