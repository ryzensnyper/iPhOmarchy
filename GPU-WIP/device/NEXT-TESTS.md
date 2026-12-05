**STATUS 2026-12-06 (device review of round 10, draw61–63): fixed the
script's truncated readback/post-compute and the non-square viewport.
256×128 = 10 506 px. 1080×1920 hits all 34×60 tiles; region headers
0x3C00 B. T3/T4 not run (word-4 timeout; the immediate index is unused).
See the KB "Review of the tenth offline round + draw61–63".**

**STATUS 2026-12-06 (tenth offline round, no device access): the KB has a
new section "Full-screen image and the EOT path (offline, 2026-12-06,
tenth session)" (KB 10). Handback 9: `--rt-apple3` is right (128 → 5202
px), 1080×1920 completes, `--img-big` faulted at 8<<32 | offset, the PBE
descriptor in fragment block word 4 timed out, the `--eot-pbe` kernel
stored nothing and its read-back faulted at 0x18001_e0340. This round the
`--img-big` program was rebuilt (the round-9 iadd form is retired; the
proven register store is back), `--pbe-desc` is a probe in word 4 again,
and `--eot-pbe SHAPE 0–3` runs the B1 kernel shapes. Nothing below has
been on the phone.**

# NEXT-TESTS — the EOT path and the full-screen image, ranked (tenth offline round)

Prepared 2026-12-06 after the KB section "Full-screen image and the EOT
path (offline, 2026-12-06, tenth session)" (cited as **KB 10 §n**). Run
top down: T1–T2 are the low-risk lead-ins (known values), T3–T4 the EOT
probes, T5 the known-good full-frame recipe.

**New tooling** (this round, additive; every default byte-identical):

| option | what it does |
|---|---|
| `--rt-apple3 W,H` | macrotile math from W,H (kext `0x43f60`), clip+viewport from W,H with **ceil** tile counts, TERMINATE0 = `(tx-1)<<18 | (ty-1)`; `--term` still wins |
| `--img-big W,H[,XSR,YSR]` | a `round_up(W·H·4,0x1000)`-byte image BO at `general+0x400000` (≤ 1 MiB, checked) and a 32-bit index: `(y·W + x)·4` added to the base low word |
| `--pbe-desc W,H` | the 24-byte PBE descriptor as the fragment block's word 1..+0x1c; the FS stores nothing (the EOT is the writer) |
| `--pbe-capture` | the descriptor's VA field → a 24-byte buffer at buf+0xe0200 instead of the image |
| `--eot-pbe` | the EOT stores sr0..sr11 at buf+0xe0300 (twelve words) |

Equivalence vs `b908951`: `tools/g10p_ta_dryrun.py` (now hashing
`--img-out` bytes too) gives **identical record/buf/out hashes on all 41
common vectors**; only the new vectors differ (the old script `SKIP`s
them). `--r64-check --taj2-check --s3d-check --rt-apple2-check
--rt-apple3-check --imgbig-check`, `py_compile` and
`g10p_isa/run-tests.sh` pass. Every command below was parsed by
`g10p-ta.py`'s argparse and run through the dry-run fakes.

**Baseline (every test starts from this; `--vs-pos` unquoted —
`gpu-ta.sh` expands `$TA_ARGS` unquoted; comma-join overrides inside one
option — argparse keeps only the last copy of a repeated option):**

    cd ~/iPhOmarchy/GPU-WIP/device
    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple \
        --vdm-state 0x48004000,2,4 --f32 11=0x300 --count' \
        sh /run/t/gpu-ta.sh

`--count` must show `invocations: end of tile N, background M` with N ≥ 1
(the job completed). When an image BO exists, `--img-out /run/t/<name>.bin`
saves it for a desktop look (copy it off the phone and open it as 32-bit
RGBA, little endian, W wide).

**Split mode** (`--split '<i>=v'`): indices are **decimal**; a script
error between the TA and the 3D job leaves a half-done render and the next
compute job times out (the GPU resets). Every test below is one submit,
so a failure is a recovered timeout at worst.

**Already run — do not repeat.** Everything in earlier rounds' do-not
lists (draw08–43, T1–T6 of round 8, the S3D2 vectors), plus:

- **draw44–52 (round 8 device):** all six tests plus split-mode
  region-header patches. The corrected `--rt-apple2` values changed
  nothing at 128/256; editing region headers, `f64[17]` or `r64[8]` did
  not move the clip. Their conclusion ("the 3D walk visits only x<2,
  y<2") is now known to be an artefact of the hard-coded TERMINATE0
  `0x40001` region clip — **do not re-run them without `--rt-apple3/--term`.**
- **draw53–55 (round 9 device):** 128 → 5202 px, 256 → 20808 px (clean,
  shown on the phone), 512 → 44 288 px **with the prog-4 index wrap at
  65 536 pixels** (the pixel at index 89 carries y = 128's colour). Don't
  re-test the wrap with `--img`; T3 is the fixed path.
- **Never repeat:** TE_MTILE overrides n = W/16 or 3+ceil(tiles/4);
  f32[8] ≠ (m_x<<16)|m_y; f32[13]/[14] nonzero; fragment presence 0x180;
  0x10038 ≠ TA 0x10140; "256 gives 0 px" as an Apple result; `--frag-prog 5`
  (a6223 with no tilebuffer: 0 px, done); `--vcounts` sweeps (inert).

---

**Baseline (every test starts from this; `--vs-pos` unquoted —
`gpu-ta.sh` expands `$TA_ARGS` unquoted; comma-join overrides inside one
option — argparse keeps only the last copy of a repeated option):**

    cd ~/iPhOmarchy/GPU-WIP/device
    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple \
        --vdm-state 0x48004000,2,4 --f32 11=0x300 --count' \
        sh /run/t/gpu-ta.sh

The `--count` line must show `invocations: end of tile N, background M`.

**Split mode**: indices are **decimal**; a script error between the TA and
the 3D job leaves a half-done render and the next compute job times out
(the GPU resets). Every test is one submit.

**Already run — do not repeat.** Everything in earlier rounds' do-not
lists (draw08–55) and handback 9's draw56–63: the old `--img-big` iadd
form (draw57–58), the PBE descriptor in fragment block word 4 (draw59,
−110), the round-9 `--eot-pbe` (draw59c: stores nothing, read-back fault at
0x18001_e0340) and draw60 (1080×1920 with `--frag-prog 2`). The ninth
round's T1/T2 (descriptor capture) were never run and are retired with
that layout.

---

## 1. T1 — KB 9 §1 (rank 1, risk low): `--rt-apple3 128,128`, the control

One flag must reproduce draw53's 5202 px.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 \
        --vdm-state 0x48004000,2,4 --ppp apple --f32 11=0x300 --count \
        --rt-apple3 128,128 --frag-prog 4 --img 128,80,81 \
        --img-out /run/t/img128.bin' sh /run/t/gpu-ta.sh

Expected: `rt-apple3 128x128: TERMINATE0 0xc0003`, `image: 5202 pixels
written`.

- **5202 px**: `--rt-apple3` == draw53's two flags; use it everywhere.
- **different**: record the `PPP block` and `rt-apple2` lines.

**Risk: low.** Same registers as the proven draw53.

## 2. T2 — KB 10 §1 (rank 2, risk low): the rebuilt `--img-big` at 256×128

The rebuilt `--img-big` uses the proven register store
(`store32 r3, [dr6 = IMG], r2`, index < 65 536). This is its first device
test.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 \
        --vdm-state 0x48004000,2,4 --ppp apple --f32 11=0x300 --count \
        --rt-apple3 256,128 --frag-prog 4 --img-big 256,128 \
        --img-out /run/t/img256x128.bin' sh /run/t/gpu-ta.sh

Expected: `rt-apple3 256x128: TERMINATE0 0x1c0003`, `image-big: 256x128 at
0x8000400000 (0x20000 B) … register index (16-bit) in store32`, `image: N`.

- **N ≈ 2·5202 = 10404 with the right colours (y<<8|x)**: the store works;
  `--img-big` is usable up to 65536 pixels.
- **N = 0 and the job completes**: the register store does not land
  (record).
- **fault / −110**: record.

**Risk: low.** The store is the proven form; the BO is size-checked.

## 3. T3 — KB 10 §2.1 (rank 3, risk moderate): the EOT programme in the fragment block's word 1

Round 9 put the PBE descriptor at word 4 (0x10 into a 5-word block) and the
fragment job timed out. Shape 3 puts the **EOT programme** at word 1
(+4/+8) and a load word at word 2, B1's binding; `--pbe-desc` is only there
so the FS programme exists — its descriptor is NOT sent (that layout is
retired). The EOT then stores `y<<8|x` and a block word to the image BO:

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vdm-state 0x48004000,2,4 --ppp apple --f32 11=0x300 --count \
        --rt-apple3 512,512 --frag-prog 4 --pbe-desc 512,512 --img-big 512,512 \
        --eot-pbe 3 --img-out /run/t/pbe512-3.bin' sh /run/t/gpu-ta.sh

Expected: `PPP block 0 @…: 000000c0 00000000 00000000 0000002c 00000000`,
`PPP block 0 words 1-4 -> EOT 0x2/0x2804, load 0x2/0x2002`,
`EOT probe 3: fragment block word 1/2 = …`.

- **the job completes and `image: N > 0`**: the fragment block's word 1 is
  the programme — the EOT path works from the fragment block; go to T6's
  colour programme at full size.
- **the job completes, `image: 0`**: the EOT ran but did not store (same
  answer as T1/T2, through another launch).
- **−110**: record; the 0xc0 block takes no programme at word 1.

**Risk: moderate** (a fragment timeout is recovered).

## 4. T4 — KB 10 §1 (rank 4, risk moderate): the 32-bit store immediate, then the store shift

The immediate index is the XML `memindex` case 1 (bit 16 = 1, sign-extended);
it is unproven. (a) with `--img-imm` at 512×512 the store index is the
immediate 0 against the mov-ed image base (does the base pair survive a
store with no register index?); (b) with `--img-ds 2` the index is
`(y << 21) + x` and the store shift 3 bytes houses (2x, 2y):

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 \
        --vdm-state 0x48004000,2,4 --ppp apple --f32 11=0x300 --count \
        --rt-apple3 512,512 --frag-prog 4 --img-big 512,512 --img-imm \
        --img-out /run/t/img512-imm.bin' sh /run/t/gpu-ta.sh

then the same line plus `--img-ds 2` and `--img-out /run/t/img512-ds2.bin`.

- **a: `image: 0` with no fault**: the base pair is intact (the round-9
  fault was the iadd) → b decides the index.
- **a: a fault near the image base**: record the VA.
- **b: pixels on every other row (idx 0, 4, 8 …)**: the store shift is
  applied → the full frame needs only W·H ≤ 2**31.
- **b: pixels at consecutive indices**: the store shift is 0.

**Risk: moderate.**

---

## If T3–T4 all show a running EOT that cannot store

The EOT's stores may need a different launch word (the FS is in block word
1 for shape 3; the EOT is at word 1/2) or the EOT is a background-only
programme. Next offline step: compare this script's EOT pairs with the
kext's `EndOfTileProgramVariant` (KB 9 §4.2) and the Start3D PDS words.

## 5. T5 — KB 10 §2 (rank 5, risk low): the known-good full-frame recipe, unchanged

Handover #10's plain recipe (proven: draw60 completes with the FS in all 34
tile columns). It re-establishes the baseline after the probes, and with
`--dump` gives the region-header byte count (KB 10 §3).

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 --draw 3 \
        --vdm-state 0x48004000,2,4 --ppp apple --f32 11=0x300 --count \
        --rt-apple3 1080,1920 --frag-prog 2' sh /run/t/gpu-ta.sh

Expected: draw60's lines, `invocations: end of tile 352, background 18`.

- **same as draw60**: the rebuild did not disturb the proven path.
- **different**: record; something in the rebuild changed the job.

**Risk: low** (the known-good recipe).
