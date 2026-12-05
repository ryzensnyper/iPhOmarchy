**STATUS 2026-12-06 (device, after handback 9; draw56–60): 1080×1920
full-screen renders (FS in all 34 tile columns). `--rt-apple3` is
right (128 = 5202 px). Failures:
- `--img-big` faults (the iadd of the base reads r6 = 0);
- a PBE descriptor in fragment word 4 gives fragment job −110;
- the `--eot-pbe` kernel stores nothing.

T2 was not run. Handover #10 is out.**

**STATUS 2026-12-06 (ninth offline round, no device access): the KB has a
new section "Real output and full-screen targets (offline, 2026-12-06,
ninth session)". New script options, all additive: `--rt-apple3 W,H`
(the macrotile registers plus the W,H clip/viewport plus TERMINATE0 =
`(ceil(W/32)-1)<<18 | (ceil(H/32)-1)`), `--img-big W,H[,XSR,YSR]` (a
size-checked image BO and a 32-bit, non-wrapping store index), and the
PBE probes `--pbe-desc W,H` / `--pbe-capture` / `--eot-pbe`. Nothing here
has been run on the phone; T1/T2/T4 are the new tests, T3/T5/T6 close
the nine-round-old questions. This file replaces the eighth round's; run
it top down.**

# NEXT-TESTS — real output and full-screen targets, ranked (ninth offline round)

Prepared 2026-12-06 after the KB section "Real output and full-screen
targets (offline, 2026-12-06, ninth session)" (cited as **KB 9 §1–§5**
below). State: larger targets work (`--term`, draw53–55: 128 → 5202 px,
256 → 20 808 px, 512 → wrap). The prog-4 FS store index truncates at
65 536 pixels (draw55). Real output (EOT/PBE or the tilebuffer) is not yet
working; the PBE descriptor is decoded (KB 9 §4.1) but its delivery to the
EOT is a probe.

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
- **draw53–55 (round 9 device):** 128 → 5202 px, 256 → 20 808 px (clean,
  shown on the phone), 512 → 44 288 px **with the prog-4 index wrap at
  65 536 pixels** (the pixel at index 89 carries y = 128's colour). Don't
  re-test the wrap with `--img`; T3 is the fixed path.
- **Never repeat:** TE_MTILE overrides n = W/16 or 3+ceil(tiles/4);
  f32[8] ≠ (m_x<<16)|m_y; f32[13]/[14] nonzero; fragment presence 0x180;
  0x10038 ≠ TA 0x10140; "256 gives 0 px" as an Apple result; `--frag-prog 5`
  (a6223 with no tilebuffer: 0 px, done); `--vcounts` sweeps (inert).

---

## 1. T1 — KB 9 §4.5 (rank 1, risk low): does the EOT carry the PBE descriptor? (512×512, capture)

**What it proves.** The PBE descriptor (KB 9 §4.1) is now fully decoded;
the unknown is only whether the EOT program sees it. `--pbe-capture`
points the descriptor's VA at buf+0xe0200 (so even a wrong consumer cannot
store to the image) and `--eot-pbe` reads sr0..sr11 back. `--frag-bufs
4,5,6,7` gives the fragment block's `r64[4]`/`r64[5]`/`r64[6]`/`r64[7]`
mapped 16 KiB buffers (the G11-style PDS candidates), `--bg-eot --progs`
gives the EOT the background + EOT program pairs. The FS is an empty
barrel, so **every pixel is the EOT's or PBE's**.

    TA_ARGS='--frag-regs --frag-bufs 4,5,6,7 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 \
        --vdm-state 0x48004000,2,4 --ppp apple --f32 11=0x300 --count \
        --rt-apple3 512,512 --frag-prog 4 --pbe-desc 512,512 --eot-pbe \
        --img-big 512,512,80,81 --img-out /run/t/pbe512.bin' \
        sh /run/t/gpu-ta.sh

Expected lines: `rt-apple3 512x512: TERMINATE0 0x3c000f (clip_right 15,
clip_bottom 15)`, `PBE descriptor 512x512 at PPP block 0 +0x10: ff800082
00050000 0007f008 00050000 00000008`, `EOT PBE probe (sr0..11 as 4-byte
words): …`, `image: 0 pixels written` (the FS stores nothing here).

- **One probe word is `ff800082`** (or `00050000`): the EOT sees the
  descriptor; record which sr and go to T2 (write, not capture).
- **`image: N ≈ 83 000` with pixels**: the PBE route already writes —
  check the colours / `--img-out` PNG next; this would be success (B).
- **Every probe word `deadbeef`, job completes**: the EOT's PDS does not
  hand over the descriptor and sr0..11 are not it; the descriptor-free
  route (KB 9 §4.2) is then the way, and the next offline step is the
  EOT PDS offset at EOT-program variant +0x258 / +0x1a0.
- **−110 or timeout**: one of the new registers (`--frag-bufs 4..7`,
  `--pbe-desc`) is rejected; recover, record, and re-run with
  `--frag-bufs 16` and no `--pbe-desc` to localise.

**Risk: low.** One submit; no new register values (the PDS buffers are
script-mapped and zeroed); the descriptor VA points at a 24-byte buffer in
our own BO.

## 2. T2 — KB 9 §4.5 (rank 2, risk low): T1 with the descriptor pointing at the image (the write)

Same as T1 but the descriptor's VA is the image BO (no `--pbe-capture`):
the PBE path is asked to convert and store to `0x8000400000`.

    TA_ARGS='--frag-regs --frag-bufs 4,5,6,7 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 \
        --vdm-state 0x48004000,2,4 --ppp apple --f32 11=0x300 --count \
        --rt-apple3 512,512 --frag-prog 4 --pbe-desc 512,512 \
        --eot-pbe --img-big 512,512,80,81 --img-out /run/t/pbe-write.bin' \
        sh /run/t/gpu-ta.sh

Expected: the same lines as T1 with `…(VA 0x8000400000)`; `image: N` with
N ≈ 83 000 if the hardware conversion is in play, or 0 if the descriptor
is inert.

- **N ≈ 83 000, triangle colours, rest `deadbeef`**: (B) fixed-function
  works at 512; rank it first and go to T6 at full size.
- **N = 0**: the descriptor is accepted but the EOT variant that flushes
  it is not ours (variant 2, `[fb+0xba8]`); follow-up: the EOT variant
  field in the 3D state (offline).
- **N ≠ 0 but wrong colours / stride**: the descriptor field positions
  are wrong for G10P (KB 9 §4.1); compare with a real capture.

**Risk: low.** Same shape as T1; the descriptor size fields equal the
size-checked BO, so a PBE write cannot leave the mapping (the script
asserts `--pbe-desc` == `--img-big`).

## 3. T3 — KB 9 §3 (rank 3, risk low): the 512×512 wrap fix (`--img-big`)

The draw55 wrap is the 16-bit element index in the prog-4 store. The fix
computes the byte offset in 32-bit and adds it to the base register's low
word; 512×512 exercises index 262 143 > 65 536.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 \
        --vdm-state 0x48004000,2,4 --ppp apple --f32 11=0x300 --count \
        --rt-apple3 512,512 --frag-prog 4 --img-big 512,512,80,81 \
        --img-out /run/t/img512-big.bin' sh /run/t/gpu-ta.sh

Expected: `rt-apple3 512x512: TERMINATE0 0x3c000f …`, `image-big:
512x512 at 0x8000400000 (0x100000 B) …`, and `image: N pixels written`.

- **N ≈ 83 000 and index 89 carries (y = 0, x = 89)'s colour** (the first
  stored pixel of draw55 now has y = 0) and every index holds its own
  `y<<8|x`: **the wrap is fixed** → (A3) done.
- **Still the draw55 pattern (index 89 with y = 128's colour)**: the 16-bit
  truncation is not the index but the address (the store's offset field);
  next: store via a scratch BO indexed by a second load, or split W.
- **Job completes, `image: 0`**: the 16-byte FS program's extra loads do
  not preempt (`assert len(k) < 0x7c0` passes in the dry run); retry with
  `--frag-prog 4 --img 512,80,81` as the control.

**Risk: low.** The image BO is size-checked; the store target is the
script-mapped BO.

## 4. T4 — KB 9 §1 (rank 4, risk low): `--rt-apple3 128,128` — the same result as draw53, one option

The control for the new option: one flag must reproduce draw53's 5202 px
(TERMINATE0 `0xc0003`, clip 3×3, 127.5 viewport) with no `--term` and no
`--rt-apple2`.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 \
        --vdm-state 0x48004000,2,4 --ppp apple --f32 11=0x300 --count \
        --rt-apple3 128,128 --frag-prog 4 --img 128,80,81 \
        --img-out /run/t/img128.bin' sh /run/t/gpu-ta.sh

Expected: `rt-apple3 128x128: TERMINATE0 0xc0003 (clip_right 3,
clip_bottom 3)`, `PPP block 3 … 00000c00 00000003 00000003 43000000 …
c3000000 …`, `image: 5202 pixels written`.

- **5202 px**: `--rt-apple3` is equivalent to draw53's two flags; use it
  for every later size.
- **≠ 5202 with the same PPP words**: the draw differs elsewhere — record
  the `PPP block` and `rt-apple2` lines and diff against draw53's log.
- **−110**: the clip block is not the only difference; record.

**Risk: low.** Same registers as the proven draw53 recipe.

## 5. T5 — KB 9 §1/§2 (rank 5, risk low): 256×128, a non-square target

The first non-square target: `--vs-pos` stays inside 256×128 so (A)'s
pixel count is meaningful. Exercises TE_MTILE1 ≠ TE_MTILE2, the
rectangular viewport and the `--img-big` odd-width index (W = 256 is a
power of two; run 256×192 too if time allows — W = 256, H = 192).

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 \
        --vdm-state 0x48004000,2,4 --ppp apple --f32 11=0x300 --count \
        --rt-apple3 256,128 --frag-prog 4 --img-big 256,128,80,81 \
        --img-out /run/t/img256x128.bin' sh /run/t/gpu-ta.sh

Expected: `rt-apple3 256x128: TERMINATE0 0x1c0003 (clip_right 7,
clip_bottom 3)`, `rt-apple2 r32 256x128: tiles 8x4 mtile 4x4
PPP_SCREEN 0x7f00ff TE_SCREEN 0x3007 TE_MTILE1 0x10100c TE_MTILE2
0x10100c stride 16` (m = 4 on both axes: identical TE_MTILE; the separate
X/Y values only appear at m > 4), `image: N`.

- **N ≈ 8 · 5202 ≈ 4 100 inside x<256, y<128**: non-square works.
- **N ≈ half** (only y < 64 or x < 128): the clip's Y field or the
  viewport is wrong; record.
- **−110**: the target is fine but a register is not; record.

**Risk: low.** Same recipe shape as T4.

## 6. T6 — KB 9 §1/§2 (rank 6, risk moderate, last): the full 1080×1920 frame

The (A) goal: a full-screen triangle (32 % area, expected ≈ 663 000 px)
on the phone's screen. The image BO is 8 294 400 B (`0x7e9000`), checked
by the script; the triangle coordinates are the whole clip
(`-1..1`).

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 --draw 3 \
        --vdm-state 0x48004000,2,4 --ppp apple --f32 11=0x300 --count \
        --rt-apple3 1080,1920 --frag-prog 4 \
        --img-big 1080,1920,80,81 --img-out /run/t/full1080.bin' \
        sh /run/t/gpu-ta.sh

Expected: `rt-apple3 1080x1920: TERMINATE0 0x84003b (clip_right 33,
clip_bottom 59)`, `rt-apple2 r32 1080x1920: tiles 34x60 mtile 12x16
PPP_SCREEN 0x77f0437 TE_SCREEN 0x3b021 TE_MTILE1 0x303024 TE_MTILE2
0x404030 stride 192`, `f32[8] 0xc0010 f64[17] 0xf0`, `image-big: 1080x1920
at 0x8000400000 (0x7e9000 B)`, `image: N pixels written` with **N ≈
663 000**.

- **N ≈ 663 000, 1080×1920 file**: **(A) success** — a full-screen render
  target on the phone. (Do not expect it to be the desktop: the image is a
  file to copy off / show in Firefox as in draw54.)
- **N ≈ 663 000 but the image truncated at y = 682 (0x555… wrap)**: the
  1080-wide index still wraps somewhere — the 16-bit hypothesis in KB 9 §3
  needs its mechanism; record the first bad index.
- **N ≈ 20 808 or clipped at 512 px**: the region headers/param pages ran
  out (KB 9 §2 `U = 4`): run `--dump` and report how many region bytes the
  TA wrote (region entries beyond the script's 0x8000 are the cause).
- **−110 / timeout**: the count of macrotiles (12×16 = 192 param pages of
  256) is at the edge; try `--rt-apple3 512,512` (T3) and record.

**Risk: moderate.** Biggest BO (8.3 MiB), most param pages (192 of 256) and
most tiles (2040); a fault is a recovered job timeout. No device-hang
register is new. Do not combine with `--ctx-bufs` (it shares the
`+0x90000` area if the RGN/TAIL buffers are ever widened).

---

## If T1/T2 show no edit-path output at all

The FS tilebuffer route (KB 9 §4.2) is then the alternative: it needs
`r32[9] = 2` (tib), the fragment block word-1 tib bits and the LoadShader
tilebuffer word (`--ls-or 0x100211e10` is the G11 32×32 RGBA8 word: bit 8,
tile bytes 0x10 at 23:16, layout 47 at 31:26, 4 B/px at 35:32). Next
offline step: encode a6223 with those set and an a2767-style EOT read.

## If the full 1080×1920 frame needs the kernel (D2)

Nothing in this round needs a kernel change: every new value is a
userspace PPP stream word, a register the script already writes, or a BO
the script maps. D2 is therefore **not** delivered this round (no worktree,
no patch). If T6 faults on a read the script cannot reach, that will be
the first D2 candidate.
