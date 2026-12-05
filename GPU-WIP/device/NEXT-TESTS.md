# NEXT-TESTS — binning a triangle on the A11 (TA), ranked

**Status 2026-12-05 (third session): T1–T5 ran as draw12a–i. None binned and none hung. T6 was skipped deliberately (the stream base is already proven). R64[4] and R64[0] are live: they change the mtile and region layouts. See the KB section "Device round draw12".**

Prepared 2026-12-05 from the offline differential in
`kb/A11-GPU-G10P-RENDER.md` § "Binning differential: A10 triangle vs A11".
The differential proves the eight StartTA R32 words and six of the eleven
R64 slots are Apple-exact, and leaves five register-side suspects (plus the
per-unit size). Every test below is a single `--r64`/`--unit-size` change to
the same baseline that runs but bins nothing.

**Already run — do not repeat.** All of draw08a–e, draw09a–h, draw10a–c and
draw11a–d (16+ runs, no hang, 30.8–33.3 °C). They covered the stream shape,
OUTSEL, varyings, point/line topologies, a full-screen triangle, PPP_CTRL 0,
TE_MTILE 1–3, the fragment block, and R32 slot permutations. None binned.
The baseline used below is the same one; the only new things are the R64
slots and the per-unit size, which were never varied.

**Baseline (common to every test):**

    cd ~/iPhOmarchy/GPU-WIP/device
    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple

What "binned" means: after the run, the 32 region headers at `base+0x70000`
(the `--dump` output, or the driver's own log) change from all-zero to a
non-zero primitive count / region size, and the post-render compute still
prints `word 0x22222222`. A run that leaves the headers zero is the same
result as the baseline. Always check the first line prints
`control: … word 0x11111111`; if the canary is dead, stop and reboot.

Risk levels: **low** = only a register value changes, no new address is
fetched; the job may complete, fault or be skipped, and the existing
recovery (wait for the fence, then the post-render compute) covers it.
**medium** = the change can make the TA read from an address we did not
validate, so a fault is expected; the debugfs write still returns and the
post-compute is the recovery check. **high** = the only test that could
plausibly hang the TA; run it last and keep the same recovery procedure as
draw09g.

---

## 1. T1 — R64[9] = 0 (rank 1, risk low)

**D1 row:** `vdm_call_stack (0x418) → R64[9] → 0x14c30`; Apple's source is
TA-object +0xc08, which `0x3f4c0` resets to 0; ours is `base+CSTACK`
(`0x8c000` offset).

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --r64 9=0

Expected: `regs64: 0x0 0x1e3ce5081e3ce508 … 0x0 0x…` (slot 9 = 0), then the
usual geometry write and post-compute.

- **Bins:** the VDM call-stack register was the blocker. Keep `9=0` as the
  new default and move on to the fragment side.
- **No change:** the call-stack value is not the blocker. Go to T2.
- **TA does not complete / fragment times out:** the pointer was being used
  (the job needed a non-zero stack). Recover as in draw09g, record it, and
  go to T2; this outcome is itself evidence that 0x14c30 is a real base.

## 2. T2 — R64[4]/[5] packing (rank 2, risk low)

**D1 row:** `multi_sample_ctl (0xc80) → R64[4]/[5] → 0x10148/0x10138`;
Apple's source is RT+0xf0..+0xff, where +0xf0/+0xf4 are vtable outputs and
+0xf8 is zeroed by `0x43f60`. The split and the packing are not proven.

Run the three alternatives; stop at the first that bins.

    # 2a: 32x32 tiles, no sample-position word
    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --r64 4=0x2000,5=0

    # 2b: swapped (sample positions in [4], tile mode in [5])
    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --r64 4=0x88,5=0xa000

    # 2c: 32x32 tiles with the sample-position word
    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --r64 4=0x2000,5=0x88

Expected: `regs64: … 0x2000 0x0 …`, `… 0x88 0xa000 …`, `… 0x2000 0x88 …`.

- **One bins:** that is the A11 packing. Keep it.
- **None bins:** the tile/sample words are not the blocker (or the real
  packing is a fourth combination). Go to T3.
- **A run faults:** the value is being consumed and rejected; note which,
  recover, and continue with the others.

## 3. T3 — per-unit size (rank 3, risk low)

**D1 row:** per-unit entries `R64[11..13] → 0x11850`; the kext's size field
comes from object+0xca4 and is unknown; ours is 1 (2 bytes), never
validated because the A10 self-test left its unit array zero.

    # 3a: size 0x4000 -> 0x8000 bytes, exactly one stride
    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --unit-size 0x4000

    # 3b: size 0x1000 -> 0x2000 bytes
    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --unit-size 0x1000

Expected: the `geometry job:` line is unchanged; the only difference is the
unit entries in the 448-byte record (`0x…40003` becomes `0x…48001` for 3a
and `0x…42001` for 3b).

- **Bins:** the per-unit size bounded the primitive output; keep it and
  report the value.
- **No change:** the unit entry is not (or not only) a size. Go to T4.
- **Fault:** the unit buffer is being read as a table and 2 bytes was the
  safe value; recover and go to T4.

## 4. T4 — R64[0] (rank 4, risk low)

**D1 row:** `teaa (0xc00) → R64[0] → 0x10140`; Apple's value is 0/0x100/0x200
from object byte 0x850, and we only know it is 0 for a descriptor whose
halfword `[x1+0x11]` is 2.

    # 4a
    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --r64 0=0x100

    # 4b
    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --r64 0=0x200

Expected: `regs64: 0x100 …` / `0x200 …`.

- **One bins:** the sample/mode byte was wrong; keep that value.
- **No change:** the slot is inert for this target. Go to T5.
- **Fault:** 0x10140 is consumed as a mode and the value is invalid; recover.

## 5. T5 — R64[6] negative control (rank 5, risk medium)

**D1 row:** `R64[6]/[7] → 0x10110/0x10118`; Apple's source is object+0xc48/
+0xc50, which the reset leaves zero, and our baseline is already 0.

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --r64 6=1,7=0

Expected: `regs64: … 0x1 0x0 …` at slots 6/7.

- **No change:** the slot is inert at 0 and at 1; our 0 is safe.
- **Bins:** the slot matters and Apple's draw-time value is 1, not 0; that
  would mean the reset path is not the one used for a real draw.
- **Fault / no completion:** the slot is consumed; 0 is the correct value.
  Recover and go to T6.

## 6. T6 — R64[10] = 0 (rank 6, risk high — run last)

**D1 row:** `vdm_ctrl_stream_base (0x408) → R64[10] → 0x14c20`; Apple's
source is object+0xba8 & ~3. A zero stream base should fault, so this is a
liveness/negative test, not a likely fix.

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --r64 10=0

Expected: the TA reads its stream from 0 and faults, or the job is skipped;
the post-render compute still runs.

- **TA faults:** 0x14c20 is the stream base (good — the mapping is live).
  Recover; this is the expected outcome.
- **No change:** the firmware derives the stream base elsewhere; the slot is
  not what we think.
- **Bins:** the stream base was wrong (unlikely). Keep the value that worked.
- **Hang:** use the draw09g recovery (wait for the fence, reboot if the
  post-compute cannot run). Do not repeat without a reboot.

---

## If all six leave the region headers empty

The StartTA register side is then as close to Apple's as this offline work
can make it, and the blocker is the vertex-output / primitive-list path:
the A11 equivalent of A10 `PDS_VS_DATA`/`DOUTU` — where the `st_var`s write
and where the VDM reads the primitives. That is the next RE target, not
another register sweep.
