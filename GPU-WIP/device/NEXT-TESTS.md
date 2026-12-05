**STATUS 2026-12-06 00:05: LARGER TARGETS WORK. The 64×64 clip was the
PPP terminate TERMINATE0 (hard-coded 0x00040001 = 2×2 tiles); `--term
(tx-1)<<18|(ty-1)` gives 5202 px at 128 and 20 808 px at 256. See the KB
"LARGER RENDER TARGETS WORK (draw53–55)".**

**STATUS 2026-12-06 (device, after handback 8): all six tests run plus
split-mode region-header patches (draw44–52), no reboot. The corrected
`--rt-apple2` values change nothing at 128/256. The 3D walk visits only
tiles x<2, y<2 whatever the region headers, f64[17] or r64[8] say. See
the KB "Handback-8 tests (draw44–52)". Handover #9 is out (firmware
Start3D walk extent).**

**STATUS 2026-12-05 night (device, after handback 7): B1, B2, A2, A1, B3
and C1 run (draw36–43), no hang. The 3D side renders only the top-left
64×64 pixels at any target size — the TA bins correctly (row-major, 4n
per row) and the formula registers are not the cause at 128. A3/A4 skipped.
See the KB "Handback-7 tests (draw36–43)". Handover #8 is out (the 3D
macrotile walk).**

**STATUS 2026-12-05 late (handover #8, eighth offline round): the round-7
macrotile formula `n = 3 + ceil(tiles/4)` was WRONG. Apple's kext 0x43f60
and IMG's own upstream `pvr_hwrt.c` both compute `m = round_up(ceil(
tiles/4), 4)`, so m = 4 up to 16 tiles/axis (512 px) and only grows at
1024/1080 — the 256 values the device ran (draw43a/b) were invalid. The
new `--rt-apple2 W,H` sends the correct values. This file replaces the
seventh round's; run the tests top down.**

# NEXT-TESTS — the corrected macrotile values and the 64×64 clip, ranked (eighth offline round)

Prepared 2026-12-05 after the KB section "The 3D macrotile walk (offline,
2026-12-05, eighth session)" (cited as KB §1–§2 below). State: the
fragment recipe works at 64×64 (0x15308 = 0x300, PPP 0xc0, VS token
0x48004000); at 128 the TA bins correctly but the 3D side shades only
x,y < 64 (draw38). KB §1 proves the macrotile registers at 128 are
*identical* to 64×64 (m = 4), so they are not the clip; KB §1 also proves
the round-7 **256** values were wrong (m = 5, not 4).

**New tooling** (this round, additive, defaults unchanged):
`--rt-apple2 W,H` — every size-dependent register from the kext 0x43f60
(= upstream `pvr_hwrt.c`): PPP_SCREEN, TE_SCREEN, TE_MTILE1/2 = `m<<18 |
2m<<9 | 3m`, stride = `m_x·m_y`, `f32[8]` = `m_x<<16 | m_y`, `f64[17]` =
`(5·m_x·m_y)>>2`, the six line floats. `--r32/--f32/--f64/--set` still win.
All 25 pre-existing dry-run vectors are byte-identical to `73780ca`;
`--rt-apple2-check`, `--r64-check`, `--taj2-check`, `--s3d-check`,
`py_compile` and `g10p_isa/run-tests.sh` pass.

**Success (A):** at 128×128, `image: N pixels written` ≈ 5300 with pixels
outside (0..63, 0..63); then 256×256 ≈ 21 000.

**Baseline (every test starts from this; `--vs-pos` unquoted —
`gpu-ta.sh` expands `$TA_ARGS` unquoted; comma-join overrides inside one
option — argparse keeps only the last copy of a repeated option):**

    cd ~/iPhOmarchy/GPU-WIP/device
    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple \
        --vdm-state 0x48004000,2,4 --f32 11=0x300 --count' \
        sh /run/t/gpu-ta.sh

(the 64×64 working recipe: fragment block 0xc0, 0x15308 = 0x300; the
`--count` line must show `invocations: end of tile N, background M` with
N ≥ 1 so the job completed.)

**Already run — do not repeat.** Everything in earlier rounds' do-not
lists (draw08–35, T1–T6, the S3D2 vectors), plus:

- **draw28–35:** the launch (`--f32 11=0x300` is the fix; 0x15308 bits
  8/9 settled), the FS special-register sweep, and the image path.
- **draw36:** B1 `--eot-store 64` → the EOT runs **once per tile** (4
  words at (0,0),(32,0),(0,32),(32,32)); inside it sr80/81 = the tile
  origin, not a pixel. The EOT is the per-tile flush hook.
- **draw37:** B2 `--frag-prog 5` (a6223 RGBA image store) → job completes,
  **0 pixels**, no fault. a6223 does not write memory without a descriptor.
- **draw38:** A2 `--rt 128 --rt-apple 128,128` → identical to draw32:
  **650 px, all inside x<64, y<64**.
- **draw39:** 128, tiny triangle at tile (3,0) → TA writes entry 3, 0 px.
- **draw40:** 128, tiny triangle at tile (1,3) → TA writes entry 49, 0 px.
- **draw41:** B3 `--frag-prog 1 --eot-store 64` → same 4 EOT words (the
  option replaces the EOT program: not a discriminator).
- **draw42:** C1 `--vcounts 1,0` → accepted, inert (the option takes
  C32,C16: the round-7 plan's `1,0,0` was a typo).
- **draw43a/b:** A1 `--rt 256 --rt-apple 256,256` (± `--r32 7=20 --f64
  17=25`) → completes, **0 px**. **INVALID as an Apple test: `--rt-apple`
  sent m = 5 (TE_MTILE 0x14140f, stride 25, f32[8] 0x50005, f64[17] 0x1f);
  Apple uses m = 4 (§1).** Redo with `--rt-apple2` (test 2).
- **Never repeat:** TE_MTILE overrides with n = W/16 or n = 3+ceil(tiles/4)
  (both wrong); f32[8] ≠ (m_x<<16)|m_y; f32[13]/[14] nonzero; fragment
  presence 0x180 (hangs the TA); 0x10038 ≠ TA 0x10140; "256 gives 0 px"
  as an Apple result (wrong values).

---

## 1. A2f (rank 1, risk none) — 128×128 with `--rt-apple2` (the corrected, identical-to-64 values)

**KB §1 row:** m = 4 at 128 → TE_MTILE1/2 = 0x10100c, stride 16,
f32[8] = 0x40004, f64[17] = 20 — the *same* values 64×64 already rendered
with. `--rt-apple2 128,128` should therefore produce a byte-identical
fragment register set to the 64×64 recipe (only PPP_SCREEN 0x7f007f,
TE_SCREEN 0x3003 and the six floats differ). This is the clean control:
if even the Apple-identical macrotile values clip at 64, the clip is
provably structural (not a register), and test 3 onward localise it.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple \
        --vdm-state 0x48004000,2,4 --f32 11=0x300 --count \
        --rt 128 --rt-apple2 128,128 --frag-prog 4 --img 128,80,81 \
        --img-out /run/t/rt128b.bin' sh /run/t/gpu-ta.sh

Expected: `rt-apple2 r32 128x128: tiles 4x4 mtile 4x4 PPP_SCREEN 0x7f007f
TE_SCREEN 0x3003 TE_MTILE1 0x10100c TE_MTILE2 0x10100c stride 16`,
`rt-apple2 f32[8] 0x40004 f64[17] 0x14`, and `image: N pixels written`.

- **N ≈ 5300, pixels outside (0..63,0..63):** 128 solved — done for (A);
  the round-7 formula was the only thing wrong at 128. Go to A1f.
- **N ≈ 650 (draw38 pattern) again:** the registers are identical to
  64×64 yet 128 clips → the clip is structural. Run test 3 (the mtile
  array and mlist) and test 4 (`f64[17]`).
- **−110:** bisect the floats with `--f32 2=0x3b89309c,…` (64 floats).

## 2. A1f (rank 2, risk moderate) — 256×256 with the CORRECT m = 4 (the decisive redo)

**KB §1 row:** at 256, m = 4 (NOT 5): TE_MTILE1/2 = 0x10100c, stride 16,
f32[8] = 0x40004, f64[17] = 20 — again identical to 64×64. draw43a/b ran
the *wrong* m = 5 and saw 0 px; this is the valid 256 test. If 256 shades
fully with m = 4, the macrotile count is confirmed and the 128 clip is
specific to the 4-tile-per-axis edge.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple \
        --vdm-state 0x48004000,2,4 --f32 11=0x300 --count \
        --rt 256 --rt-apple2 256,256 --frag-prog 4 --img 256,80,81 \
        --img-out /run/t/rt256b.bin' sh /run/t/gpu-ta.sh

Expected: `rt-apple2 r32 256x256: … mtile 4x4 … stride 16`, floats
0x3a89309c/0x3bddb3d9/0x45800000; `image: N pixels written`.

- **N ≈ 21 000, all 64 tiles:** (A) is done — m = 4 is the whole story;
  the round-7 256 result was a wrong-value artefact.
- **N ≈ 5300, only x,y < 128:** each macrotile covers 4×4 = 128 px; only
  the first macrotile shades → the walk visits one macrotile only. The
  fix is the region-array stride / mlist count (test 3).
- **N ≈ 650 again:** the clip is absolute at 64 px, independent of m —
  the ISP is reading the wrong region header for tiles ≥ 2 (test 3).
- **−110/hang:** bisect f32[8] back to 0x40004 (already), then stride.

## 3. RGN (rank 3, risk low) — dump the mtile array and mlist at 128, count slices

**KB §2 candidates 1–2 / §1 mtile format:** the PM writes 16 mtile entries
(entry k = {k<<24 | (k·5·r32[7]/2)&0x7f, 0x08001700 + …}) and an mlist.
If the clip is "only macrotile 0 is visited", the mtile array and mlist
should still hold all 16; the question is how many mlist entries describe
non-empty macrotiles vs the m² (16) expected. Read-only (no new
registers), so it cannot hang.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple \
        --vdm-state 0x48004000,2,4 --f32 11=0x300 --count \
        --rt 128 --rt-apple2 128,128 --frag-prog 4 --img 128,80,81 --dump' \
        sh /run/t/gpu-ta.sh

Expected: the `mtile+…` lines hold the 16-entry shape (`k<<24 | offset`,
last entry `0x80000058`-style), the `mlist` lines the macrotile list, and
`regions+…` the 0xa0-row layout from draw38.

- **All 16 mtile entries + full mlist present, still 650 px:** the TA
  wrote everything; the ISP walk stops early → test 4 (`f64[17]`).
- **Mlist has fewer than m² entries:** the TA only described the first
  macrotile → the geometry-side mlist sizing is the cause; record the
  count.
- **Mtile entries look wrong (offsets/size):** compare to the predicted
  `k·0x28` step; a mismatch localises the mtile-stride source.

## 4. R17 (rank 4, risk moderate) — sweep f64[17] (ISP_RGN) around the formula at 128

**KB §1/§2 candidate 1:** `f64[17]` (0x16048) is `ISP_RGN` = dwords to
fetch per region (a macrotile's headers = 5·r32[7]/2 bytes = 40 bytes =
10 dwords at r32[7] = 16). The round-7 runs used 20 (`(5·m²)>>2` with
m = 4 → 20). If the walk spends its per-macrotile budget of RGN dwords on
the *first* slice and stops when the counter runs out, the wrong RGN can
truncate to one slice. Known: `f64[17] = 0` alone times out the fragment
job; 0x14 and 0x20 both complete. Sweep the region slice size (10 dwords
= 0x28/4) instead of m²·5/4.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple \
        --vdm-state 0x48004000,2,4 --f32 11=0x300 --count \
        --rt 128 --rt-apple2 128,128 --f64 17=10 --frag-prog 4 --img 128,80,81 \
        --img-out /run/t/rt128-r17.bin' sh /run/t/gpu-ta.sh

(also try `--f64 17=0x280` and `0x100` — the region-header byte size vs
the round-5 device observation of a 0x280 = 640-byte array at 128.)

- **N rises above 650:** `f64[17]` is the walk's region budget; dial it to
  the true value (the region array = m² slices × 40 bytes; at 128 =
  640 = 0x280 bytes = 0xa0 dwords → try `--f64 17=0xa0`).
- **No change (still 650):** `f64[17]` only sets the fetch size, not the
  count → the clip is the mlist/mtile count itself (go back to test 3 /
  read the ISP walk in the firmware).
- **−110/timeout:** `f64[17] = 0` is the known timeout; nonzero is safe
  (draw 14–26); a hang here would be new — recover and record.

## 5. A3f (rank 5, risk moderate) — 1024×1024, the first size where m really changes

**KB §1 row:** at 1024, m = 8, TE_MTILE 0x202018, stride 64, f32[8]
0x80008, f64[17] 80. This is the first target where the macrotile registers
differ from 64×64 — the true test of the corrected formula (the image BO
cannot hold 1024² at 4 B/px = 4 MiB, so run it for completion + the FS
probe counts and a 512-wide window `--img 512,80,81`, accepting x ≥ 512
aliasing).

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple \
        --vdm-state 0x48004000,2,4 --f32 11=0x300 --count \
        --rt 1024 --rt-apple2 1024,1024 --frag-prog 2 --img 512,80,81 \
        --img-out /run/t/rt1024.bin' sh /run/t/gpu-ta.sh

Expected: `rt-apple2 r32 1024x1024: … mtile 8x8 … TE_MTILE1 0x202018
… stride 64`, `f32[8] 0x80008 f64[17] 0x50`; job completes; the FS probe
counts show shading beyond tile 1 (x ≥ 64).

- **Shading spans the window:** m = 8 works; the corrected formula holds
  at the first true m change.
- **Still only x,y < 64:** the clip is independent of m entirely — the
  ISP never reads past the first 2×2 tiles whatever m is; the walk falls
  back to the 16-entry array order (test 3/4) → firmware decode needed.
- **−110/hang:** fall back to `--rt-apple2 512,512` (m = 4).

## 6. A4f (stretch, rank 6, risk moderate) — 1080×1920 (non-square, corrected)

**KB §1 row:** 1080×1920 → tiles 34×60, m 12×16, TE_MTILE1 0x303024 ≠
TE_MTILE2 0x404030 (non-square: the two Y values differ), stride 192,
f32[8] 0xc0010, f64[17] 0xf0. Run for register validation + completion
only (the image BO cannot hold it). Never tried with the correct values
(the round-7 A4 skipped and its table was wrong anyway).

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple \
        --vdm-state 0x48004000,2,4 --f32 11=0x300 --count \
        --rt 2048 --rt-apple2 1080,1920 --frag-prog 2' sh /run/t/gpu-ta.sh

Expected: `rt-apple2 r32 1080x1920: tiles 34x60 mtile 12x16 PPP_SCREEN
0x77f0437 TE_SCREEN 0x3b021 TE_MTILE1 0x303024 TE_MTILE2 0x404030 stride
192`, `f32[8] 0xc0010 f64[17] 0xf0`; job completes.

- **Completes:** the non-square formula is accepted; note the FS counts.
- **−110/timeout:** separate "big" (`--rt-apple2 1024,1024`) from
  "non-square" (`--rt-apple2 1080,512`) — a fault naming the RGN/MLIST area
  is the region-array size formula.

---

## If A2f/A1f still clip at 64 with the exact Apple values

The registers are then exonerated (KB §1) and the clip is in the ISP walk
itself. Next (offline, in order):

1. Read the firmware's macrotile walk from the R64[16] pointer
   (0x16040): find the loop bound — `ISP_RGN` (0x16048) usage, the mlist
   (+0xa0) usage, and how the `k<<24` byte of each mtile entry becomes a
   tile coordinate. The walk reads the mtile array via 0x16040 (the only
   pre-stall unknown-read register, round 5).
2. Compare the PM-walk mlist count from test 3 against m² (16 at m = 4).
3. Only if the walk needs a word the script cannot reach: a kernel patch
   (D2) to write it.
