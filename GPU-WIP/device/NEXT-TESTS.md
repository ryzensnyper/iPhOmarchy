**STATUS 2026-12-06 (device, Phase 3 kernel UAPI render): PHASE 3 KERNEL
RENDER SUBMISSION COMPLETE — clean upstream `DRM_PVR_JOB_TYPE_GEOMETRY` +
`DRM_PVR_JOB_TYPE_FRAGMENT` implemented on `pr/t8015-gpu-render` (3 commits
from `666a4bdb06b5`, zero DEBUG hacks, zero warnings) and proven on the live
iPhone 8 Plus (`7.3.0-rc1-orchard-apple-16k`) via pure standard UAPI
(`device/g10p-render.py`, no debugfs, no `--pre-flush`, no `--post-compute`):
256×256 RGB triangle 265/265 consecutive frames (530 jobs across `R_CMDRING`,
work-ring, token `0xff->0x100`, `frag_retired`, and event-ring wraparound,
2.7–3.0 ms/frame, 20 808 px/frame, 0 bad alpha), 1080×1920 full-screen 3/3
frames (3.3 ms/frame, 663 552 px/frame), compute interop 4096/4096 ok, 0
faults, clean `rmmod 0`. Next: Mesa G10P bring-up and OrchardLinux PR.**

**STATUS 2026-12-06 (device, draw80–90): PHASE 2.3 COMPLETE — full-screen
1080×1920 hardware PBE output (draw80: 663 552 px `0xff4080ff`), hardware
linear & perspective varyings (`iter` `0x11` + `iterproj` `0x51`, draw82:
1080×1920 RGB triangle 660 960 px, 0 bad alpha, displayed live in Firefox on
the phone; draw83: 256×256 perspective 20 706 px), and cross-stage on-chip
tilebuffer (`st_tile` `0x09` in BG → `wait_pix` `0x48` + `ld_tile` `0x79` in
FS, draw90: 20 706 px exact `0x38043c00` U8NORM round-trip; plus EOT `a2767`
`0x71` PBE flush verified on pixel 0 in draw86–87) are ALL device-proven with
zero faults and zero hangs. Ready for Phase 3 (clean kernel render-job
submission in `OrchardLinux/linux` and Mesa G10P bring-up).**

**STATUS 2026-12-06 (device, draw79): Blocker 2 CRACKED — real hardware PBE
colour output proven in both compute (2.8 ms, `0xff4080ff`) and fragment
rendering (draw79: 256×256 `--frag-prog 6 --frag-hdr 0x12 --pre-flush`,
84 B FS, 20 808 px written as `0xff4080ff`, 0 faults) via `USC Texture`
(`0x17`) + 24-byte G10P `PBE` descriptor (`buf+0xe4000`) + `0x31`
(`image_write_block`), matching Mesa G11. Next (after thermal cooldown):
draw80 1080×1920 full-screen via hardware PBE, then tilebuffer `st_tile`/
`ld_tile`/EOT `a2767` and varyings (`iter`/`ldcf`).**

**STATUS 2026-12-06 (device, draw77–78): Blocker 1 SOLVED. The draw67–72
level-1 MMU fault was a missing `pvr_mmu_flush_exec()` after mapping the
image BO (`g10p-ta.py` ran `control` before mapping `img`, and the DEBUG
debugfs path bypassed `pvr_job_submit()`). Adding `--pre-flush` (a 1-WG
compute job after mapping `img`) bumps `HEAP_MMU_GEN` and clears the stale
L1 PD cache: draw77 (512×512) wrote 84 050 px and draw78 (1080×1920 full
screen) wrote all 663 552 px with 0 faults and 0 bad pixels (displayed in
Firefox on labwc). Blocker 2 (real EOT/tilebuffer/PBE output) is next.**

**STATUS 2026-12-06 (device, draw64–76): T1/T2 pass (row table:
10 506 / 20 808 px; a loaded base works). T3 is blocked by a GPU MMU
level-1 fault on valid addresses once a heavy job stores across more than
~16–32 pages (not the load, the VA, the split, the tiling or the cache
flag). T4/T5/T6: the EOT stores (needs `A.end`; r1 index ok) and reads its
SRs (3 3 0 0 32 32 1 0 32 32 1 0). See the KB "Handback-11 tests
(draw64–76)".**

**STATUS 2026-12-06 (eleventh offline round, no device access).** The KB
section is "Full-screen image and the EOT path, second try (offline,
2026-12-06, eleventh session)" in `kb/A11-GPU-G10P-RENDER.md` (cited as
**KB 11 §n**). The dry-run proof now hashes every BO and stdout; against
`0d436f6` it is **34 same, 6 named intentional, 9 new, 0 unexplained**.
The full-screen route is the **per-row base table** (`--img-rowtab`); the
EOT probes are rebuilt in B1's proven store form. Nothing below has been
on the phone. Draw61–63 are in the do-not-repeat list; the device review
that ran them is in the KB "Review of the tenth offline round".

# NEXT-TESTS — the full-screen image and the EOT path, ranked (eleventh offline round)

Read KB 11 first. **T1–T2 prove the new store arithmetic at 256×256
before T3 goes full screen; T4–T6 are the EOT probes.** Run top down and
stop at the first unexpected fault: each test is one submit, so a failure
is a recovered GPU timeout, not a half-done split.

**New tooling (this round; every default byte-identical to `0d436f6`):**

| option | what it does |
|---|---|
| `--img-rowtab` | with `--img-big`: host writes H 32-bit low words at `buf+0x58000`, entry `y = IMG + y·W·4`; the FS loads the row base into r6:r7 and the proven `store32 r3, [dr6], r0` adds x. No ALU on the base; index < 65 536. **Unproven on the device: the base comes from a load.** |
| `--eot-pbe 0|1|2` | an EOT store in B1's proven form at `code+0x3040`, EOT pair `r32[0..1]` via `--progs`, launch `chunks<<4` with chunks=2, r0..r7 only, constant `0x33333333` at `buf+0xf0000`. 0 = no `A.end`; 1 = +`A.end` (default); 2 = 1 + index from a mov-ed r1. |
| `--eot-sr12` | EOT reads sr0..sr11 into `buf+0xe0000 + 4N` in B1's store form; read back after `--post-compute`. |

**Retired; do not pass them:** `--img-imm` (the XML immediate is
16-bit), `--img-ds 2` (`y<<21` is not a usable offset), `--img-da`
(never implemented), `--eot-pbe 3` (fragment block words 2/4 are the
known −110). Each now exits with a reason instead of looking usable. A
large or odd `--img-big` without `--img-rowtab` also exits: the old
immediate path always emitted 0.

**Baseline (every test starts from this; `--vs-pos` unquoted —
`gpu-ta.sh` expands `$TA_ARGS` unquoted; comma-join overrides inside one
option — argparse keeps only the last copy of a repeated option):**

    cd ~/iPhOmarchy/GPU-WIP/device
    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom  --r16-mtile --post-compute --vs0 3  --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple  --vdm-state 0x48004000,2,4 --count --f32 11=0x300'  sh /run/t/gpu-ta.sh

`--count` must show `invocations: end of tile N, background M` with N ≥ 1
(the job completed). `--post-compute` is what runs the read-back: without
it there is no `image:` line and no `EOT probe:`/`EOT sr12:` line. When
an image BO exists, `--img-out /run/t/<name>.bin` saves it (32-bit RGBA,
little endian, W wide) for a desktop look.

**Split mode** (`--split '<i>=v'`): indices are **decimal**; a script
error between the TA and the 3D job leaves a half-done render and the
next compute job times out. Every test below is one submit.

**Already run — do not repeat.** Everything in earlier rounds' do-not
lists (draw08–55, round 8 T1–T6, the S3D2 vectors), plus:

- **draw56–60 (round 9):** 128 → 5202 px; 1080×1920 completes; the old
  `--img-big` `iadd(6,6,2)` form faults at `0x8_0000_0000 + offset`
  (draw57–58); the PBE descriptor in fragment block word 4 is a −110
  (draw59/59b); the round-9 `--eot-pbe` stored nothing and its read-back
  faulted at `0x18001_e0340` (draw59c); draw60 completed with
  `--frag-prog 2`.
- **draw61–63 (round 10 device review):** draw61 = the restored control,
  5202 px; draw62a = the **old viewport** bug, 1300 px (do not re-run as
  an Apple result); draw62b = the fixed 256×128, **10 506 px**; draw63 =
  1080×1920 full-screen triangle, all **34×60** tiles hit, region headers
  **0x3C00 B**. Do not repeat the viewport-bug run or the full-screen
  completion test; T3 is the image version.
- **Not run and retired:** T3 shape 3 (`--eot-pbe 3`); T4a `--img-imm`
  (immediate 0); T4b `--img-ds 2` (`y<<21`); the round-9 `--eot-pbe`
  shapes with `| 4` (chunk field 4, not `chunks<<4`) and r10..r22; the
  fragment-block word 4 descriptor; the ninth round's T1/T2 descriptor
  capture.
- **Never repeat:** TE_MTILE overrides n = W/16 or 3+ceil(tiles/4);
  f32[8] ≠ (m_x<<16)|m_y; f32[13]/[14] nonzero; fragment presence 0x180;
  0x10038 ≠ TA 0x10140; "256 gives 0 px" as an Apple result;
  `--frag-prog 5` (a6223 with no tilebuffer: 0 px); `--vcounts` sweeps
  (inert); `--sr-sweep`/`--eot-colour` as image writers (they are
  probes only).

---

## 1. T1 — KB 11 §2.2 (rank 1, risk low): the row-table store at 256×128

The known-good draw62b geometry (`10 506 px`) with the new FS. This is
the cheapest test of the one new assumption: a base loaded from the table
behaves like an `addr`/`mov` base.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom  --r16-mtile --post-compute --vs0 3  --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple  --vdm-state 0x48004000,2,4 --count --f32 11=0x300  --rt-apple3 256,128 --frag-prog 4  --img-big 256,128,80,81 --img-rowtab  --img-out /run/t/rowtab-256x128.bin' sh /run/t/gpu-ta.sh

Expected print lines (the address is `0x800400000` on the phone; the dry
run shows `0x8000400000`):

    rt-apple3 256x128: TERMINATE0 0x1c0003 (clip_right 7, clip_bottom 3)
    image-rowtab: 256x128 at 0x800400000 (0x20000 B), row table at buf+0x58000, x = sr80, y = sr81, index = x (< 256), base = table[y]
    image: N pixels written; first ... last ...
    invocations: end of tile N, background M

- **N = 10 506 ± a few, with the right `y<<8|x` colours** (open the
  `--img-out` file): the loaded base works; go to T2.
- **N = 0 and the job completes**: the loaded base did not carry; record
  the `image-rowtab` line and the `PPP block`/`rt-apple2` lines.
- **MMU fault near `0x800400000`**: record the VA; it names the row
  (the table entry) and whether the high word was lost.
- **`-110`**: record; do not retry the same line.

**Risk: low.** Same geometry and store form as draw62b; the only new
thing is the load.

## 2. T2 — KB 11 §2.2 (rank 2, risk low): 256×256, still one 16-bit index

The same FS at a square 256×256 target: 256 table entries, 65 536 image
pixels, every index x < 256. It separates "256 rows of bases" from the
full-frame size without leaving the proven range.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom  --r16-mtile --post-compute --vs0 3  --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple  --vdm-state 0x48004000,2,4 --count --f32 11=0x300  --rt-apple3 256,256 --frag-prog 4  --img-big 256,256,80,81 --img-rowtab  --img-out /run/t/rowtab-256.bin' sh /run/t/gpu-ta.sh

Expected:

    rt-apple3 256x256: TERMINATE0 0x1c0007 (clip_right 7, clip_bottom 7)
    image-rowtab: 256x256 at 0x800400000 (0x40000 B), row table at buf+0x58000, x = sr80, y = sr81, index = x (< 256), base = table[y]
    image: N pixels written; first ... last ...

- **N ≈ 20 808** (draw54's 256×256 small triangle): the table scales;
  go to T3.
- **N ≈ 10 506** (only the top half): check the row-table entries for
  y ≥ 128 and the `--rt-apple3 256,256` clip.
- **0 / fault / −110**: record as in T1.

**Risk: low.** Same shader as T1, larger BO and table.

## 3. T3 — KB 11 §2.2/§2.3 (rank 3, risk moderate): the full 1080×1920 frame

The priority (A) test: 34×60 tiles, 8.3 MB image, 1920 row bases. The
triangle is the small `-0.8…0.8` one, so the expected area is
`0.32 × 1080 × 1920 ≈ 663 000` px (this matches the handover's success
number; the half-screen `-1…1` triangle would be ≈ 1 037 000 and is not
the recipe here).

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom  --r16-mtile --post-compute --vs0 3  --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple  --vdm-state 0x48004000,2,4 --count --f32 11=0x300  --rt-apple3 1080,1920 --frag-prog 4  --img-big 1080,1920,80,81 --img-rowtab  --img-out /run/t/rowtab-1080.bin' sh /run/t/gpu-ta.sh

Expected:

    rt-apple3 1080x1920: TERMINATE0 0x84003b (clip_right 33, clip_bottom 59)
    image-rowtab: 1080x1920 at 0x800400000 (0x7e9000 B), row table at buf+0x58000, x = sr80, y = sr81, index = x (< 1080), base = table[y]
    image: N pixels written; first ... last ...
    invocations: end of tile N, background M

- **N ≈ 663 000 (≈ 0.32 × 2 073 600), no fault**: (A) is done on the
  device; the image file is the full frame.
- **N ≈ 10 506 or 20 808** (one tile region): the row bases are not
  advancing; inspect the table at `buf+0x58000` in a second run with
  `--dump`, or record the first fault VA.
- **N = 0 and the job completes**: the loaded base did not store at this
  size (compare T1/T2).
- **fault at `0x8_0000_0000 + offset`**: the base low word was lost
  again; record the row/offset; stop.
- **−110 / timeout**: record; one reset, not a retry.

**Risk: moderate.** The store form is T1/T2's, but this is a long job
(2 M pixels, 34×60 tiles) and a fault costs a GPU reset. Run T1/T2
first.

## 4. T4 — KB 11 §3.2 (rank 4, risk moderate): the EOT store, shape 1 (B1 tail)

The first EOT probe: B1's proven store form, constant value, `A.end`.
This is the probe that says whether the EOT can store at all with the
new launch word/slot.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom  --r16-mtile --post-compute --vs0 3  --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple  --vdm-state 0x48004000,2,4 --count --f32 11=0x300  --rt-apple3 128,128 --frag-prog 2 --eot-pbe 1'  sh /run/t/gpu-ta.sh

Expected:

    EOT probe 1: kernel 124 B at code+0x3040, EOT program 0x2 0x3008, target buf+0xf0000 index r0 + A.end
    invocations: end of tile N, background M
    EOT probe 1: buf+0xf0000 33333333 deadbeef deadbeef deadbeef …

The first four words are the filled 16-byte block; the rest of the
printed eight are outside it and may be anything. On success word 0 is
`33333333` and words 1–3 stay `deadbeef`.

- **`f0000 = 33333333`**: the EOT stored; the launch word, slot, `addr`
  base and `store32` are all good. Go to T6 (SR read) and then the
  descriptor-free route.
- **all `deadbeef`**: the EOT did not store; run T5 shape 0/2 to separate
  `A.end` from the index register.
- **a fault whose low word is `0x18000000`**: the EOT's data view is not
  the main BO (the draw59c pattern); record the VA.
- **−110 / timeout**: record; do not repeat.

**Risk: moderate.** New EOT kernel, but the launch word/slot/store form
are B1's. A wrong EOT program can time out the fragment job.

## 5. T5 — KB 11 §3.2 (rank 5, risk moderate): shapes 0 and 2, one variable each

Only after T4. Shape 0 drops `A.end`; shape 2 uses a mov-ed r1 as the
index instead of r0. Each is the T4 command with one flag changed.

    # shape 0: no A.end (does the EOT need the tail?)
    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom  --r16-mtile --post-compute --vs0 3  --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple  --vdm-state 0x48004000,2,4 --count --f32 11=0x300  --rt-apple3 128,128 --frag-prog 2 --eot-pbe 0'  sh /run/t/gpu-ta.sh

    # shape 2: index from a mov-ed r1 (not the zero register)
    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom  --r16-mtile --post-compute --vs0 3  --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple  --vdm-state 0x48004000,2,4 --count --f32 11=0x300  --rt-apple3 128,128 --frag-prog 2 --eot-pbe 2'  sh /run/t/gpu-ta.sh

Expected lines: `EOT probe 0: kernel 96 B … index r0` and `EOT probe 2:
kernel 124 B … index r1 + A.end`, then the same `EOT probe N: buf+0xf0000
…` read-back.

- **shape 0 stores and shape 1 stores**: `A.end` is not required for
  this store (still emit it; B1 does).
- **shape 0 fails, shape 1 works**: keep `A.end`; the missing tail is
  the difference, not the launch.
- **shape 2 works, shape 0/1 also work**: the index register is free for
  a nonzero value; useful for the next probes.
- **shape 2 fails**: the zero index r0 is the safe one; use it.

**Risk: moderate.** Same kernel family as T4.

## 6. T6 — KB 11 §3.3 (rank 6, risk moderate): the 12 EOT special registers

B1's store form with `get_sr(N)` as the value: the cheapest way to learn
what the EOT can read at entry, and whether the draw59c read-back fault
was the base rather than the stores.

    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom  --r16-mtile --post-compute --vs0 3  --vs-pos -0.8,-0.8;0.8,-0.8;0,0.8 --draw 3 --ppp apple  --vdm-state 0x48004000,2,4 --count --f32 11=0x300  --rt-apple3 128,128 --frag-prog 2 --eot-sr12'  sh /run/t/gpu-ta.sh

Expected:

    EOT sr12 program 0x2 0x3008: kernel 914 B at code+0x3040, 12 SR words -> buf+0xe0000 (B1 store form)
    invocations: end of tile N, background M
    EOT sr12: buf+0xe0000 <twelve 8-digit words>

- **any word ≠ `deadbeef`**: the EOT read and stored that SR; note which
  (sr0..sr11) and its value. This is the first nonzero EOT read-back.
- **all `deadbeef`**: the EOT did not store/read; it does not distinguish
  "no SR values" from "no store" — T4 must pass first.
- **a fault**: record the VA; if it is `0x18001_e0340`-shaped, the
  read-back base hypothesis is still the best fit.

**Risk: moderate.** 914 B kernel, twelve stores, same launch/slot. Run
after T4/T5 so a failure is attributable.

---

## What success looks like

- **(A)** T1 `10 506 px`, T2 `≈ 20 808 px`, T3 `≈ 663 000 px` at
  1080×1920, all with the `y<<8|x` colours in `--img-out`. The image is
  then readable on the desktop without the 16-bit index wrap.
- **(B)** T4 reads `33333333` back from `buf+0xf0000`; T5 refines which
  part of the form matters; T6 reads at least one nonzero sr0..sr11.
  Only then is the descriptor-free EOT image route worth starting; the
  PBE hand-over stays blocked on the firmware PDS pointer (KB 11 §3.4).
- **(C)** Varyings are deferred until (A) and (B) have device results.

**If everything fails:** record the first fault VA, the `PPP block` and
`rt-apple2` lines, and the exact `TA_ARGS`; do not retry the same line
without a change. The offline proof already says the hashes are what we
think they are, so a device failure is about the hardware assumption
(loaded base, EOT store), not a typo.
