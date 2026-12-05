**STATUS 2026-12-05 night (device, after handback 7): B1, B2, A2, A1, B3
and C1 run (draw36–43), no hang. The 3D side renders only the top-left
64×64 pixels at any target size — the TA bins correctly (row-major, 4n
per row) and the formula registers are not the cause. A3/A4 skipped.
See the KB "Handback-7 tests (draw36–43)". Handover #8 is out (the 3D
macrotile walk).**

**STATUS 2026-12-05 late (handover #7, offline round): the render-target
geometry is derived (kext 0x43f60/0x43c88) and `--rt-apple W,H` programs
every size-dependent register; the corpus store forms are decoded
(a6223 image store, a4495 uniform stores; EOT uber has no memory store —
the TIB→memory write is fixed-function + descriptor). This file replaces
the sixth round's; run the tests top down.**

# NEXT-TESTS — larger targets and the tilebuffer store, ranked (seventh offline round)

Prepared 2026-12-05 after the KB section "Render targets, tilebuffer output
and varyings (offline, 2026-12-05, seventh session)" (cited as KB §1–§5
below). State: the fragment recipe works at 64×64 (0x15308 = 0x300, PPP
0xc0, VS token 0x48004000); at 128 the TA bins correctly but the 3D side
shades only part. KB §1 proves the macrotile values at 128 are *identical*
to 64×64 — the previous 128 overrides (TE_MTILE = n = W/16, f32[8] =
0x80008) were wrong values, not missing pieces.

**New tooling** (committed, dry-run-proven): `--rt-apple W,H` (every
size-dependent register from the formulas, exact f32 division for the six
line floats), `--frag-prog 5` (FS colour write via the corpus a6223 image
store), `--eot-store W` (EOT shader stores pixel words to the 1 MiB image
BO, size-checked), `g10p_asm.image_store`. All 20 pre-existing dry-run
vectors are byte-identical to `ba7b8d6`; `--r64-check`, `--taj2-check`,
`py_compile` and `g10p_isa/run-tests.sh` pass.

**Success (A):** `image: N pixels written` close to the triangle's area —
the (-0.8,-0.8)/(0.8,-0.8)/(0,0.8) triangle covers ≈ 32 % of the target
(≈ 21 000 px at 256×256). **Success (B):** the image BO holds the colour
at the triangle's pixels, written by the EOT store and not the FS.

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

**Already run — do not repeat.** Everything in the sixth round's list
(draw08–27, T1–T6, the S3D2 vectors), plus:

- **draw28–29 (the launch):** handback-6 T1–T4 re-runs (0 FS hits, no
  hangs), **T5 = the fix: `--f32 11=0x300`** (0x15308 bit 8 = bg mask;
  0x100 alone also works), full-screen 1024 hits, small triangle 496 =
  Σy, rasterizer discard kills it, bg skipped on fully covered tiles.
  0x15308 bits 8/9 are settled — do not sweep them further.
- **draw30:** the FS special-register sweep (`--frag-prog 3 --fs-sr`):
  sr48/49 = x/y in tile, sr51 = index in tile, sr52/58 = quad lane,
  sr53 = quad index, sr59 = 4, **sr80/81 = pixel x/y in the target**,
  sr0 = tile column, sr50/56/57/82 = 0.
- **draw31–32:** the image path (`--frag-prog 4 --img W,80,81`): 1352 px
  at 64×64 (≈ the triangle); `--rt 128` alone shades only x 0–63/y 0–63;
  `--rt 256` alone shades nothing.
- **draw33–34:** TE_MTILE = 0x202018 (n = W/16 — **wrong formula, KB §1**)
  ± f64[17] = 80 ± R32[7] = 32: partial shading, never complete;
  **f32[8] = 0x80008 alone = fragment job −110** (recovers) — never set
  f32[8] to a non-formula value again; `--rt-apple` computes it.
- **draw35:** f64[8] = 0x8000000080 (inert).
- **Never repeat:** TE_MTILE overrides with n = W/16; f32[8] ≠
  (n_x << 16)|n_y; f32[13]/[14] nonzero; fragment presence 0x180 (hangs
  the TA); 0x10038 ≠ TA 0x10140.

---

## 1. B1 (rank 1, risk none) — can the EOT store into the image BO?

**D1 row:** KB §3 (the EOT uber has no memory store; the store is
fixed-function + descriptor) and §5.5. The EOT program runs per tile
(`invocations: end of tile 2` at 64×64); whether its shader sees
per-pixel sr80/81 or per-tile state is open. This test is pure added
kernel on the all-proven 64×64 recipe — nothing new is asked of the
registers, so it cannot hang for register reasons.

    TA_ARGS='<baseline> --frag-prog 2 --eot-store 64 --img-out /tmp/eot64.bin' \
        sh /run/t/gpu-ta.sh

Expected: the existing lines unchanged (FS probe 0 hits at 64×64 with
`--frag-prog 2` and this triangle — the lin_id probe area differs; the
counts line is what matters), plus `EOT image store: 64x64 at 0x…400000
(W*W*4 = 0x4000 of 1 MiB)` and `EOT image: N pixels written`.

- **N ≈ 4·1024 = 4096 (full tiles) or a per-pixel pattern:** the EOT
  shader runs per pixel — the store path works; go straight to B3 with
  the triangle colours.
- **N = 2..8 words, one per tile:** the EOT is per-tile (as expected);
  sr80/81 inside it are tile coordinates — use sr48/sr51-derived
  addressing next and treat the EOT store as the tile-flush engine.
- **N = 0:** the EOT store kernel did not run or its stores were
  dropped — compare `invocations: end of tile` with the B1 run of the
  old `--eot-store` flag (out+0x100 = 0x33333333) to separate "EOT did
  not run" from "store lost".

## 2. B2 (rank 2, risk low) — the corpus a6223 image store from the FS

**D1 row:** KB §3 (a6223 = the background uber's per-RT store; o1 = mask
1/3/7/15 at bits 12..15; the descriptor/index source is the open
unknown — o5 = 0xe in every corpus instance) and §5.6. `--frag-prog 5`
is the proven prog-4 addressing with the final `store32` replaced by
`A.image_store(3, 15)`. A wrong store target faults recoverably (the
MMU record names it) — that is the measurement.

    TA_ARGS='<baseline> --frag-prog 5 --img 64,80,81 --img-out /tmp/fs5.bin' \
        sh /run/t/gpu-ta.sh

Expected: `image: 64x64 at 0x…400000, x = sr80, y = sr81 (a6223 image
store)` and `fragment program 5: 294 B at code+0x2840`.

- **`image: N pixels written` with N ≈ 1352 (the triangle) and the
  colours right:** the a6223 form works without an explicit descriptor —
  the FS colour write is solved; B3 becomes the full level-2 path.
- **N = 0, job completes:** the instruction needs the image
  descriptor/index block (KB §3's unknown) — the next RE target is
  AGXMetalA11's descriptor builder (`PBEStateEncoderGen5`), and the FS
  colour write waits for it.
- **MMU fault (read the dmesg record):** the fault VA/requester identify
  what the instruction dereferenced — that alone maps o5/index to a
  descriptor location. Record it in the KB either way.
- **Fragment job −110 or TA hang:** retire the exact byte pattern used,
  note it, fall back to prog 4.

## 3. A2 (rank 3, risk low) — 128×128 with the formula values (the invariant test)

**D1 row:** KB §1 worked table, 128 column: **every macrotile value keeps
its 64×64 value** (n = 4: TE_MTILE 0x10100c, stride 16, f32[8] 0x40004,
f64[17] 20); only PPP_SCREEN 0x7f007f, TE_SCREEN 0x3003 and the six
floats change. The device already accepted those two at 128 (draw32). If
128 still shades partially with the *correct* values, the blocker is the
3D-side walk (region-header array size, KB §1 unknowns), not the
registers.

    TA_ARGS='<baseline> --rt 128 --rt-apple 128,128 --frag-prog 4 --img 128,80,81 \
        --img-out /tmp/rt128.bin' sh /run/t/gpu-ta.sh

Expected: `rt-apple 128x128: PPP_SCREEN 0x7f007f TE_SCREEN 0x3003
TE_MTILE1 0x10100c TE_MTILE2 0x10100c stride 16` and floats
0x3b09309c/0x3c5db3d9/0x45000000; `image: N pixels written` with
N ≈ 0.32·16384 ≈ 5300 across all 16 tiles.

- **N ≈ 5300 spread over 16 tiles:** 128 solved — the KB §1 formulas are
  the whole story; go to A1 (256, where the macrotile values change).
- **Same partial pattern as draw32 (x 0–63/y 0–63):** the registers are
  right and something size-dependent outside them is wrong — the
  region-header array sizing (KB §1 unknowns) and the mtile-array
  contents are the suspects; run `--dump` and compare the 128 mtile
  array against the 16-entry stride-16 prediction.
- **Fragment job −110:** the changed floats (0x3b09309c …) or
  PPP_SCREEN/TE_SCREEN at 128 interact badly — bisect by re-running with
  `--geom` (64 floats) on top of `--rt-apple` via `--f32 2=…` overrides.

## 4. A1 (rank 4, risk moderate) — 256×256, the success criterion for (A)

**D1 row:** KB §1 worked table, 256 column — the first size where the
macrotile values actually change: TE_MTILE1/2 = 0x14140f, stride 25,
f32[8] = 0x50005, f64[17] = 31, floats 0x3a89309c/0x3bddb3d9/0x45800000.
Never tried on the device (the old runs used 0x80008 = wrong).

    TA_ARGS='<baseline> --rt 256 --rt-apple 256,256 --frag-prog 4 --img 256,80,81 \
        --img-out /tmp/rt256.bin' sh /run/t/gpu-ta.sh

Expected: `rt-apple 256x256: … TE_MTILE1 0x14140f … stride 25`, floats as
above, and `image: N pixels written` with **N ≈ 21 000** (32 % of
65 536), spread over all 64 tiles.

- **N ≈ 21 000, all tiles:** **(A) is done.** The formulas hold at the
  first size where n grows; 512 (A3) and 1080×1920 become
  confirmations, not experiments. Update the KB §1 table with ✓ marks.
- **Complete but partial shading again:** the macrotile walk breaks at
  the n = 5 boundary — dump and compare the mtile array (25 entries × 8 B
  expected) and the region-header rows against the 128 run; the array
  *size* fields (KB §1 unknowns: region-header array size, ta+0x10 =
  80·M, ta+0x138 = 128·M) are then the prime suspects — 5·M = 125 and
  80·M = 2000/128·M = 3200 must fit the buffers.
- **−110 / hang:** one of the new values wedges the walk — bisect with
  `--r32 5=…`/`--f32 8=…` overrides one at a time (they still win over
  `--rt-apple`), starting by reverting f32[8] to 0x40004.

## 5. A3 (rank 5, risk moderate) — 512×512, the image BO exactly fits

**D1 row:** KB §1 worked table, 512 column (TE_MTILE 0x1c1c15, stride 49,
f32[8] 0x70007, f64[17] 61). 512² × 4 B = 1 MiB exactly — the whole
target is visible in one image.

    TA_ARGS='<baseline> --rt 512 --rt-apple 512,512 --frag-prog 4 --img 512,80,81 \
        --img-out /tmp/rt512.bin' sh /run/t/gpu-ta.sh

Expected: `rt-apple 512x512: … TE_MTILE1 0x1c1c15 … stride 49`;
`image: N pixels written` with N ≈ 0.32·262144 ≈ 84 000.

- **N ≈ 84 000:** n = 7 confirmed too — (A) is solved for every
  power-of-2 target the image BO can hold.
- **Partial:** the pattern of *which* tiles shade (compare
  `--img-out` PNGs at 128/256/512) localises the walk bug — e.g. only
  the first macrotile row per region vs the first n tiles.
- **Hang/−110:** as A1, bisect; also watch the free-list/stack pressure
  (512 = 256 tiles, the PB pages may need `--pb-fill`).

## 6. B3 (rank 6, risk low) — the (B) success test: EOT-written colour, FS silent

**D1 rows:** KB §3 (the TIB→memory write is fixed-function + descriptor;
A10's descriptor = {fmt, size, addr >> 1 | bit 63}) and §5.5. With the FS
stopped, anything in the image BO came from the EOT/fixed-function side —
the handover's (B) discriminator.

    TA_ARGS='<baseline> --frag-prog 1 --eot-store 64 --f32 11=0x300 \
        --img-out /tmp/eot-only.bin' sh /run/t/gpu-ta.sh

(`--frag-prog 1` = stop-only FS at code+0x2800: the ISP still runs, the
FS shades nothing.)

- **The image holds triangle-shaped colour:** the fixed-function store
  path works end to end — level 2 reached; the remaining work is
  pointing the descriptor at a real render-target layout (A10 shape,
  addr >> 1 | bit 63, G10P format nibbles from a4301's o1 corpus values).
- **Empty (expected if the descriptor is unset):** the descriptor words
  are the missing piece; the next offline step is AGXMetalA11's
  EOT/PBE descriptor builder (KB §3's `PBEStateEncoderGen5` lead), then a
  `--eot-desc` option writing the decoded descriptor into the record.
- **The image holds garbage in tile-shaped blocks:** the store ran but
  the TIB content/format is wrong — cross-check r32[9] (tib) = 4 and the
  f32[9] G11 tib-bits reading (KB §3 cross-checks).

## 7. C1 (rank 7, risk none) — varyings plumbing for one vec4

**D1 row:** KB §4 (st_var slots 0..3 device-proven; Varying Counts
smooth/flat/linear 8b each; G11 word 3 = varyings table; draw19: a zeroed
table is inert). The FS read side (iter/ldcf) has no decoded encoding
yet, so this test only verifies the *write* side extends to a second
vec4 without breaking the job.

    TA_ARGS='<baseline> --frag-prog 2 --vcounts 1,0,0 --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8' \
        sh /run/t/gpu-ta.sh

Expected: `varying counts: 01000000 00000000`-style line, everything else
as the baseline, `invocations` unchanged, no hang.

- **No change (expected):** the varyings plumbing is inert as at draw19 —
  C retires until the FS read encoding exists (offline: find an
  ld_vary-shaped form in a fragment corpus with known varyings; the
  ds-g10p fragment mains are too small to contain one).
- **Job breaks:** the varyings word or table matters more than draw19
  suggested — bisect `--vcounts` vs the word-3 table before touching
  anything else.

## 8. A4 (stretch, rank 8, risk moderate) — 1080×1920, the non-square formulas

**D1 row:** KB §1 worked table, 1080×1920 column — the first non-square
target: TE_MTILE1 0x303024 ≠ TE_MTILE2 0x484836, stride 216, f32[8]
0xc0012, f64[17] 270, asymmetric floats. The image BO cannot hold it
(1 MiB < 1080·1920·4); run it for the *register* validation and the
completion/shading pattern only (the FS probe counts, or a 512-wide
window via `--img 512,80,81`, accepting aliasing for x ≥ 512).

    TA_ARGS='<baseline> --rt 2048 --rt-apple 1080,1920 --frag-prog 2 --count' \
        sh /run/t/gpu-ta.sh

Expected: `rt-apple 1080x1920: PPP_SCREEN 0x77f0437 TE_SCREEN 0x3b021
TE_MTILE1 0x303024 TE_MTILE2 0x484836 stride 216`, floats
0x3982138a/0x391255fc/0x3ad234f4/0x3a6c7b92/0x46870000/0x46f00000,
f32[8] 0xc0012, f64[17] 0x10e.

- **Job completes with shading in the expected 216-mtile pattern:** the
  formulas hold at display sizes; the KB table gets its final ✓.
- **−110/timeout:** fall back to 1024×1024 (`--rt-apple 1024,1024`) to
  separate "non-square" from "big"; then to 1080×512 (non-square X only).
- Note: buffer sizing still follows `--rt` (RGN/MLIST/MTILE are sized
  for 2048); the region-header array may need more than the formula
  knows (KB §1 unknowns) — a fault record naming the RGN/MTILE area is
  the size-formula answer.

---

## If A2 still shades partially with the correct values

The registers are then exonerated at 128 and the search moves to what
the 3D side reads *through* them (KB §2: R64[16] = the mtile-array
pointer is the only pre-stall read):

1. `--dump` at 64 and 128; diff the mtile arrays (16 entries at both) and
   the region-header rows (0xa0 row stride at 128 per the draw32 dump).
2. Check the mtile entries against the KB §1 prediction
   (`{k << 24 | 0x28·m, 0x08001700 + row}` shape) — if the TA writes
   stride-16 entries but the 3D walk expects a different entry size, the
   walk stops early exactly as observed.
3. Only then consider the firmware's macrotile-walk decode (fw side of
   0x15378/0x15380 and the 0x10008 tile-mode word) — KB §5's order.
