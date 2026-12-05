# NEXT-TESTS — binning a triangle on the A11 (TA), ranked

**Status 2026-12-05 (evening): T1, T2, T4, T5 (as 10a–c) and points/lines/cull
variants ran (draw08–draw10): none bins. See the KB section "Device round
draw08–draw10".**

Prepared 2026-12-05 from the offline RE in `kb/A11-GPU-G10P-RENDER.md`
("Vertex output and binning (offline RE)"). Nothing here has been run on the
device yet. Every test below is expected to be the same *class* of failure
as the current draw tests (TA never faults, fragment may still time out and
recover); none of these should wedge the GPU. The one test that could
plausibly hang is last and is marked as such.

Reminder of the baseline that runs but bins nothing:

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --ppp 'ispctl=0x40000,ispa=0x002e0f00,ispb=0x0e000000,outsel=0x04000000,pppctrl=0x4a0,vp=1,wclamp=0x1e3ce508,back=1,clip=1' \
        --vdm-state 0x4800c040,2,4

Always check the `control:` line prints `0x11111111` first — if the compute
canary is dead, nothing downstream is meaningful.

What "binned" means here: region headers at `base+0x70000` change from the
empty `0x20` / last-tile `0xb0` to non-empty values for the tiles the
triangle covers ((0,0), (1,0) and (0,1) in a 2×2 64×64 target), and the
parameter buffer (`pb`) gains non-page-table content (dump with `--dump`).

---

## Triage: what the offline RE already rules out / in

Established statically (see the KB section):

- Apple **never** emits a single combined Rogue block. It emits six blocks,
  one per group, each with its own presence bitmap word
  (`0x20000` OUTSEL=0, `0x1f` ISP, `0xc00` clip+viewport, `0x210000`
  WCLAMP+PPP_CTRL, `0x20` DBSC, plus the unconditional 5-word fragment
  block). Our combined block is **not** a shape the hardware has been seen
  to accept.
- Apple's OUTSEL is **0**. Our `0x04000000` (vtxsize=4) is not.
- Apple emits **no varying words** for a position-only pipeline; ours declares
  varying0..2 present with zero words.
- Apple's command stream *always* contains the 5-word **fragment program
  block** (presence word + 4 words, one of them a runtime-patched 64-bit VA).
  Our stream has none.
- Apple's VDM token for a 4-output position VS is
  `{0x4800c040, 2, ESL|0 low6, 4}` — exactly what we send.
- The position outputs use Apple's exact `st_var` encodings already
  (0x1901/0x1101/0x0901/0x0181 with `0x804x` slots) — our `--vs0 3` mirrors
  `passthrough_vertex`.

Order of tests: cheapest/surest first. T1–T4 are all non-hanging.

---

## T1 — Apple-layout split blocks (expected best bet)

Use the exact six-block sequence Apple emits, in order, with correct framing.
`tools/g10p_vdm.py apple` prints it:

    fragment (needs the fragment variant; may be omitted for a *binning*
              smoke test — see T5)
    outsel   : { 0x20000, 0x0 }
    isp      : { 0x1f, 0x40000, 0x2e0f00, 0x0e000000, 0x2e0f00, 0x0e000000 }
    clip+vp  : { 0xc00, 1, 1, 32.0, 32.0, 32.0, -32.0, 0.0, 1.0 }  (6 f32)
    wclamp   : { 0x210000, 0x1e3ce508, 0x4a0 }
    dbsc     : { 0x20, 0 }
    then the INDEX_LIST draw, the terminate block { 0x2000000, 0x00040001, 0 }
    and STREAM_TERMINATE (0xc0000000), as today.

Implementation (one place to change): teach `--ppp` in `g10p-ta.py` a new
value `apple` that writes the six blocks instead of the combined one, using
`tools/g10p_vdm.py` (or paste the words). Diff sketch:

```python
--- a/device/g10p-ta.py
+++ b/device/g10p-ta.py
@@
-        if a.draw and a.ppp:
+        if a.draw and a.ppp == 'apple':
+            import sys
+            sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
+            import g10p_vdm as VDM
+            blk = b''
+            for name, b in VDM.apple_render_blocks(64, 64):
+                w = [ (len(b) << 8) | ((st >> 32) & 0xff), st & 0xffffffff ] + b
+                blk += struct.pack('<%dI' % len(w), *w)
+                st += len(w) * 4
+            ...
         else:
             ...
```

**Command:**

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos '-1.0,-1.0;1.0,-1.0;-1.0,1.0' \
        --draw 3 --ppp apple --vdm-state 0x4800c040,2,4

**Expected if the hypothesis holds:** TA completes, region headers for the
three covered tiles change from `0x20`/`0xb0` to non-empty, `pb` gains
primitive words, and the fragment job runs against real coverage. This is
the single most likely fix.

- If nothing changes → the block layout was not the (only) problem; go to
  T2/T3 to eliminate the other two deltas, then T5.
- If the job faults (requester 0x02, unmapped PPP) → framing bug in the new
  path; diff `g10p-ta.py` against `tools/g10p_vdm.py current`.
- If it completes and bins *with the fragment block omitted*, the fragment
  program state is not required for binning.

## T2 — Apple's OUTSEL=0 (one-word change to today's stream)

    ... --draw 3 --ppp 'ispctl=0x40000,ispa=0x002e0f00,ispb=0x0e000000,outsel=0x0,pppctrl=0x4a0,vp=1,wclamp=0x1e3ce508,back=1,clip=1' --vdm-state 0x4800c040,2,4

**Expected:** if `OUTSEL.vtxsize` was poisoning the TA, binning appears.
If nothing changes, OUTSEL is inert on G10 (plausible; Apple's 0 could be a
legacy value). Either way the instruction is one argument.

## T3 — Combined block without the varying words

The current combined block declares `varying0..2` present (`7<<18`) with
three zero words. Remove those bits/words and add the DBSC block word
(`0x20, 0`) at the end instead. No good CLI for this today — either use
`tools/g10p_vdm.py apple` (T1) or patch `g10p-ta.py` to drop
`7 << 18` and the three zeros and append `0x00000020, 0` before pppctrl's
terminate words.

**Expected:** distinguishes "varying presence with garbage/empty varyings
confuses the TA" from "layout is fine". If T1 works and T3 does too, the
varying words were the bug.

## T4 — Combined block, OUTSEL=0 **and** no varying words

T2 + T3 together. Cheapest combined hypothesis test; also try with
`--vs-pos '0,0;60,0;0,60'` (pixel-style coordinates) in case the TA does
its own viewport transform and NDC is wrong for it. (Old `draw04a/b` used
NDC positions but with the pre-RE block layout and OUTSEL=4; re-test both.)

## T5 — Fragment program block with presence = 0 (safe probe)

Add a 5-word block `{0x00000000, 0, 0, 0, 0}` after the DBSC block (edit
`apple_render_blocks(..., fragment=(0, 0, 0, 0, 0))` or hand-insert).
presence = 0 means "no PDS state pointers present"; the TA should skip it.

**Expected:** unchanged behaviour if the fragment block is only consumed by
the fragment stage; a PPP fault (0x02 requester, recoverable) would mean
the TA walks it regardless and the presence bitmap is not what we think.
Either outcome is informative; neither is destructive.

If T5 passes and binning works, next probe (still safe): presence `0x3c0`
(`pres_pds_state_ptr0..3`, Rogue's value) with the four words pointing at
four zeroed 64-byte buffers in the BO. If that faults with 0x02 pointing
at those buffers, we've confirmed the bitmap semantics and the missing
piece is a real fragment program (not a binning issue).

## T6 — VDM_STATE word1 sweep (weak evidence that it matters)

    --vdm-state 0x4800c040,0,4    (vs current ...,2,...)
    --vdm-state 0x4800c040,2,4    (baseline)
    --vdm-state 0x4800c040,0x12,4 (t = 21<<4-ish; arbitrary but legal encoding)

All non-hanging (VS always runs; worst case is no binning). **Expected:**
no change — Apple's own w1 for small programs is 2 and the VS already runs.
If T1–T4 all fail and only one of these bins, the VS-state word1 is doing
real work and we need the exact encoder-byte formulas from the KB.

## T7 — Fragment-variant presence probe (higher risk — run last)

Only after T5/T6 fail. Manually extend `g10p-ta.py` to emit the fragment
block with presence `0x3c0` and four pointers into a zeroed BO. Risk: TA
fetches through them; zeros are safe (mapped), so worst case is a hang that
the 2-second watchdog recovers. **Do not** point these at unmapped memory.
Expected if correct: fragment stage runs (it partially does already) and —
crucially — the VS outputs are actually consumed for rasterization.

## T8 — Sanity checks that must stay green

- Compute canary `0x11111111` (first line of every run).
- `--draw 3` with no `--ppp` and no `--vdm-state` still faults with
  requester 0x02 at an unmapped PPP address (known-good negative control;
  confirms the block is actually being fetched each run).
- `--vdm-state` with ESL VA pointing at the `stop` ESL (current behaviour
  when `--vdm-state` is omitted) vs the real shader — unchanged.

---

## What success looks like

`--dump` after a successful run should show:

- `regions` nonzero/changed for tiles 0,1,2 (entries `00000060`/`00000070`
  style flags instead of `0x20`/`0xb0`);
- `pb` (parameter buffer) containing non-pagetable words before the
  free-list words;
- possibly new dmesg lines from the fragment job (it ran to completion
  without changes before; that is expected — it ran on an empty tile list).

If T1 succeeds, follow-up: compare one pixel of `out` against the known-good
triangle from the A10 work (`tools/a10/...` self-test) to validate the
whole path, then bisect backwards to find which single delta (OUTSEL?
varying words? presence split? fragment block?) was load-bearing, and
record it in `kb/A11-GPU-G10P-RENDER.md`.
