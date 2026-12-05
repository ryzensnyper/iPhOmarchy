**STATUS 2026-12-05 evening (draw30-35): FIRST VISIBLE TRIANGLE (64x64, level 1: FS stores to a linear image, CPU shows it). >64x64 targets only partly shaded (macrotile formula open). Handover #7 (size formulas, tilebuffer + EOT store, varyings) is out; its NEXT-TESTS will replace this file.**

**STATUS 2026-12-05 (draw28-29): THE FS RUNS.** `--f32 11=0x300` (0x15308 ISP_BGOBJVALS bit 8 = mask) launches the fragment shader for the binned triangle: 1024 hits for a full-screen tri, 496 (an exact triangle) for a small one. See the KB section "FIRST FRAGMENT SHADER LAUNCH". The tests below are history; next is colour output plus an EOT store to a render target.

# NEXT-TESTS — the fragment shader launch, ranked (sixth offline round)

Prepared 2026-12-05, after the sixth round's KB section "Fragment shader
launch (offline, 2026-12-05, sixth session)". That section settles the
register side: every Start3D register is now Apple-exact, device-proven
inert, or 0-also-on-the-working-A10; 0x14658/0x14610 are 0 on Apple's
side (rodata pair + `str wzr`), and PB +0x0c is the firmware's own
ISP-control word (fw 0x5650..0x56d6, bit 18 from job-state +0x128). What
is left points at the per-tile walk and the record's undecoded tail.

**Kernel:** the new S3D2 record (fragment-command overrides) is needed
only by T6 (ranked last). Everything else runs on the existing
`debug/t8015-ta-fields` module plus the updated `g10p-ta.py`
(`--s3d`, additive; the dry run is byte-identical on all pre-existing
vectors — `tools/g10p_ta_dryrun.py` proof in HANDBACK.md).

**Success** for every test: the `FS A[sr0] = sr1+0x20: N hits` lines (and
`FS B…`/`FS lin_id`) report **N > 0** while the run stays non-hanging
(TA + fragment + post-render compute complete, canary `0x11111111`
alive). `--count` is on every test so the
`invocations: end of tile N, background M` line shows the fragment job
still completed on 2 tiles.

**Baseline (every test starts from this; `--vs-pos` unquoted —
`gpu-ta.sh` expands `$TA_ARGS` unquoted; comma-join overrides inside one
option — argparse keeps only the last copy of a repeated option):**

    cd ~/iPhOmarchy/GPU-WIP/device
    TA_ARGS='--frag-regs --frag-bufs 16 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -1.0,-1.0;3.0,-1.0;-1.0,3.0 --draw 3 --ppp apple \
        --vdm-state 0x48004000,2,4 --frag-prog 2 --count' \
        sh /run/t/gpu-ta.sh

The baseline's `PPP block 0` line must print
`000000c0 00000002 00002808 0000002c 00000000` and
`VDM state: 48004000 00000002 00000800 00000004`.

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
run on 2 tiles with binning — the FS never launches); **draw24–27**:
T1 scissor bases + `--scissor` (no change), T2 `--vcounts 0,0` (no
change), T3/T5 `--f32 13=1` / `--f32 14=1` (**fragment job -110** —
0x14658/0x14610 are context-restore registers Apple writes 0 to; see KB
(a)), T4 `--frag-hdr 0xffff8002` (no change), M1 (PB +0c = the tiler's
constant 0x40000, +10 = our control word, stencil word gated by control
bit 18), `--f64 7=0xc000` / `--f64 8=0x400000000040` alone (inert),
scissor + control 0x10000/0x50000 (no change). **Never set f32[13]/
f32[14] nonzero via `--f32` again**; T6 is the only sanctioned form.

---

## 1. T1 (measurement, rank 1, risk none) — do the region-header pointers resolve?

**D1 row:** ranked conclusion 1. The bg/EOT programs are per-tile and
run; the FS is per-primitive and never launches. The ISP reads each
tile's control stream through the region headers, and the binned
entries' 32-bit pointer fields are unresolved (fifth session §(c2):
entry 16 = flag 0x00 field 0x00000020, entry 17 = flag 0x90 field
0x08000000). If they do not resolve into the PM pages, the ISP finds no
primitives — no fault, exactly what we see.

Run the baseline with `--dump` and capture the unfiltered dmesg:

    TA_ARGS='<baseline> --dump' sh /run/t/gpu-ta.sh
    sudo dmesg | grep -E 'pb (0xd7|0xd2|0xdb|0xe2|0xdd|0xfb)' | tail -40

Expected: the `regions+…` lines (the dump prints every non-zero 32-byte
row of the 0x8000-byte region-header array) and the `pb …` pages.

- **Entry 16's field (0x20) or entry 17's (0x08000000) matches an offset
  into pb 0xd7/0xe2 (the SIPF2 control streams) in byte, word or 64-byte
  units:** the pointer unit is solved — recompute the header encoding and
  compare against the A10's binned headers.
- **No match in any unit:** the tile walk cannot find the control
  streams; the search moves to how the TA/PM derives them (the mlist
  entries `0080c3xx` in the same dump).
- **The headers are all-empty flags again (0x20/0x60):** binning did not
  happen in this run — check the mlist line before concluding anything.

## 2. T2 (measurement, rank 2, risk none) — the ISP state record's +0x1c..+0x44 run

**D1 row:** ranked conclusion 2. The record's front matter is decoded
(counts, ESL, +0x0c firmware control, +0x10 our control, ISPA, ISPB) but
+0x1c..+0x44 is not; it shifts up one word when the stencil word is
absent (M1) and the G10 3D array has no ZLS/depth slots, so this run is
the only place that config can live.

    TA_ARGS='<baseline>' sh /run/t/gpu-ta.sh;  sudo dmesg | grep 'pb 0xff' 
    TA_ARGS='<baseline with --draw 6>' sh /run/t/gpu-ta.sh; sudo dmesg | grep 'pb 0xff'
    TA_ARGS='<baseline with --vs-pos 0.0,0.0;1.0,0.0;0.0,1.0>' sh /run/t/gpu-ta.sh; sudo dmesg | grep 'pb 0xff'

Expected: three `pb 0xff` pages.

- **Words that move with `--draw 6` (per-primitive count) vs words that
  move only with the positions (per-primitive data) vs words that never
  move (config):** label each offset; the config words are the next RE
  target (cross-check the ZLS suspects: G11's `zls_ctrl`, depth/stencil
  bases — all absent from the G10 3D array).
- **The whole run is byte-identical across all three:** it is constant
  tiler state — decode it once from the firmware's record writer.

## 3. T3 — RGX 0x15028 = 3 (rank 3, risk low)

**D1 row:** (b) useq+0x54. The firmware writes **0x15028 = (useq+0x54 ==
0) ? 6 : 3** around the 0x15000 = 0,1,2 sequence; we always send 0 → 6,
while Apple's obj+0x791 is an accumulated event bitmask that can be
nonzero at submit time → 3. Kernel flag 512 (`--s3d-flags 1`) already
writes useq+0x54 = 1; the handler does nothing else with the word, so
this is non-hanging by construction.

    TA_ARGS='<baseline> --s3d-flags 1' sh /run/t/gpu-ta.sh

- **FS hits > 0:** 0x15028 = 3 was needed; keep it (and work out which
  kext event sets obj+0x791).
- **No change:** 6 stays; note it and move on.
- **Fragment job -110:** 0x15028 = 3 wedges this configuration (would
  contradict the kext decode — re-check before believing).

## 4. T4 — tib at the A10's value (rank 4, risk low)

**D1 row:** (a) r32[9] (0x11f70). Ours 0; the G11 computes
⌈utile_w·utile_h·samples·sample_size_B/2048⌉ (= 2 here, tested inert,
draw21) and the **A10's working draw uses 4** (its 0xfd8 slot). 4 is the
one value never tried.

    TA_ARGS='<baseline> --f32 9=4' sh /run/t/gpu-ta.sh

Expected: the `f32:` line shows slot 9 = 4; the record digest changes
only there.

- **FS hits > 0:** the tilebuffer size word was the gate.
- **No change:** f32[9] retires (0, 2 and 4 all inert).

## 5. T5 — the G11-exact combination, minus the hanging words (rank 5, risk low)

**D1 rows:** (a)/(d). Every piece is proven inert alone (25-1/25-2,
T1/draw24, T2/draw24, the bg runs) but the combination was never run —
and T3 of the last round only failed because of `--f32 13=1`, which is
now known to be wrong (Apple writes 0 there). This is the closest a
single run gets to the G11 `rn_frag` job with the parts the G10 does not
have removed.

    TA_ARGS='--frag-regs --frag-bufs 4,5 --bg-eot --progs --geom \
        --r16-mtile --post-compute --vs0 3 \
        --vs-pos -1.0,-1.0;3.0,-1.0;-1.0,3.0 --draw 3 --ppp apple \
        --vdm-state 0x48004000,2,4 --frag-prog 2 --count --scissor \
        --vcounts 0,0 --f64 7=0xc000,8=0x400000000040 --f32 11=0x300' \
        sh /run/t/gpu-ta.sh

Expected: `f64: … 0xc000 0x400000000040 …`, `f32: … 0x300 …`, the
scissor line, the counts block as PPP block 5, `invocations` > 0.

- **FS hits > 0:** bisect down (drop one option at a time) to the
  minimal working set — that set is the G10 fragment-state recipe.
- **No change:** the stream/register side is exhausted; T1/T2's
  firmware-path suspects carry the search.

## 6. T6 — 0x14658/0x14610 through the context-restore block (rank 6, LAST; expect -110)

**D1 rows:** (a) r32[13]/[14] and (b) the cmd+0x748 block. The R32-array
route is retired (draw25/26: -110). The sanctioned form: the block at
cmd+0x748 (fw 0x10c26) restores RGX 0x14658/0x1465c from block +0x108/
+0x10c and RGX 0x14610/0x14614 from +0x110/+0x114, then sets
RGX 0x1038 |= 0x10 (context dirty) and returns to the normal flow —
this is the only writer Apple's own firmware has for nonzero values
there, and it is the "candidate counterpart" the safety rules require.
Word 0 of the block gates the path (Apple writes 0; we write 1). Needs
the **S3D2** record (kernel commit `DEBUG: … S3D2 …`, this round).

    TA_ARGS='<baseline> --s3d 0x748=1,0x850=0x1,0x854=0x0,0x858=0x1,0x85c=0x0' \
        sh /run/t/gpu-ta.sh

(cmd page 0x850/0x854 = block +0x108/+0x10c → 0x14658/0x1465c =
0x00000000_00000001; cmd page 0x858/0x85c = block +0x110/+0x114 →
0x14610/0x14614 = 0x00000000_00000001. The block's +0x04..+0x10 →
RGX 0x16100..0x1610c stay 0 — unknown registers, restored as zeros.)

Expected: the `s3d2:` line prints the five overrides; the record digest
changes only in the S3D2 tail.

- **FS hits > 0:** the registers matter and the restore path is how
  Apple would set them — pursue what they are (probably per-context
  USC/ISP state).
- **No change (and no hang):** the restore happened but the values are
  inert through this path too; retire the thread.
- **Fragment job -110 again:** the nonzero value wedges the fragment
  engine regardless of the write path — retire the thread permanently
  and record it in the KB.
- Note: the DEBUG after-fragment dump does not read 0x14658/0x14610, so
  "the restore happened" is not directly observable; the dmesg fault
  record and the stamps are the evidence.

---

## If T1–T6 leave the FS probe at 0 hits

The register/command side is then exhausted (KB (a)–(d)): every value we
program is Apple-exact or proven inert, and the remaining unknowns are
all firmware-internal — the region-header pointer units (T1), the
record's +0x1c..+0x44 run (T2), and the tiler's ISP-state-record writer
itself. The next RE target is the firmware's binning path: find where it
writes the record (the control-word builder at fw 0x5650..0x56d6 is the
anchor), decode the +0x20.. run word by word, and only then come back to
the device with a new knob.
