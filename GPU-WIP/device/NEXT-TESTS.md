# NEXT-TESTS — the StartTA words we still zero, ranked

Prepared 2026-12-05 from the offline decode in
`kb/A11-GPU-G10P-RENDER.md` § "StartTA command, every field". The register
side is proven (draw12) and is not the blocker; what we have never sent is
the rest of the firmware StartTA command: the useq words outside the
R32/R64 arrays and the cmd+0x474/cmd+0x56c blocks. The decode found the
words the 0x22 handler really reads and one register it builds from them
(RGX 0x10208), plus a per-unit state record seeded from the free list's
first word. Every test below is a TAJ2 tail (`--sta` / `--cmd`) on top of
the same baseline that runs but bins nothing.

**Kernel + script prerequisites** (this round): kernel branch
`debug/t8015-ta-fields` (commit `542caa5ad39e`, patch
`0001-DEBUG-drm-imagination-apple-TAJ2-user-space-override.patch` in the
handover folder) and `g10p-ta.py` with `--sta`/`--cmd`. The TAJ2 record is
the old 448-byte TAJ1 body plus a tail; a plain TAJ1 record still works, so
the old commands are unchanged.

**Already run — do not repeat.** draw08a–e, draw09a–h, draw10a–c, draw11a–d
(stream shape, OUTSEL, varyings, point/line topologies, full-screen
triangle, PPP_CTRL 0, TE_MTILE 1–3, fragment block, R32 permutations), the
differential round's T1–T6 and draw12a–12i (`--r64 9=0`, unit size,
R64[4]/[5] packings, R64[0], R64[6]) — none binned, no hangs.

**Baseline (common to every test; note `--vs-pos` is unquoted — `gpu-ta.sh`
expands `$TA_ARGS` unquoted):**

    cd ~/iPhOmarchy/GPU-WIP/device
    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple

What "binned" means in our dump (any one of these):

- the 32 region headers at `base+0x70000` stop matching the empty pattern
  (below) — a non-zero primitive count or region size in any header;
- non-zero data in the PM data pages (the parameter buffer the free list
  maps) or in the vertex heap table at `base+0x30000` (PM slot +0xb0 →
  RGX 0x145f8), which stays zero today;
- the new `unit state` dump in dmesg showing a record the FinalizeTA
  handler rewrote with stamps for a unit that actually binned.

Empty region-header pattern after the TA (this is "not binned"):

    regions+0000 00000020 00002000 00600000 60000000 00000000 00000060 00006000 00600000
    regions+0020 60000000 00000000 00000060 00006000 00600000 60000000 00000000 00000060
    regions+0040 00006000 00600000 60000000 00000000 00000020 0000b000 00600000 70000000

Always check the first line prints `control: … word 0x11111111`; if the
canary is dead, stop and reboot.

Risk levels: **low** = a useq/cmd word changes that the handler reads as a
value; the job may complete, be skipped or fault, and the existing recovery
(watch the stamp, then the post-render compute) covers it. **medium** = the
change makes the firmware read a different address or take a code path we
have never executed; a fault is an acceptable, informative outcome. **high**
= reserved for deliberate fault probes; none of the tests below needs one.

The TAJ2 record appears in the script's `taj2:` line, e.g.
`taj2: useq@0x1c=0x1 cmd@0x474=0x1`, and the kernel ignores the tail for the
fragment job, so `--frag` runs behave as before on the 3D side.

---

## 1. T1 — RGX 0x10208 low 6 bits, via useq +0x24 (rank 1, risk low)

**D1 row:** useq+0x24 (`[[TA+0x248]+4]` for Apple, 0 for us) →
`RGX 0x10208 = (useq[+0x1c] << 8) | (useq[+0x24] & 0x3f)` (fw e188..e194).
The only StartTA-driven register where we knowingly write 0 and Apple writes
a draw-derived value; it sits in the 0x101xx block next to the PPP
registers.

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --sta 0x24=0x3f

then `--sta 0x24=0x1` and `--sta 0x24=0x2`.

Expected: the `taj2:` line shows `useq@0x24=…`; everything else identical to
the baseline.

- **Bins:** 0x10208 gates the tiler's primitive fetch (or the PPP state it
  reads). Sweep the low 6 bits to find the working value and keep it.
- **No change:** the register is not the blocker (or the low bits alone are
  not enough — combine with T2). Go to T2.
- **Fault/skip:** the value is consumed and rejected; note which value,
  recover, continue.

## 2. T2 — RGX 0x10208 high byte, via useq +0x1c (rank 2, risk low)

**D1 row:** useq+0x1c (`cmd+0xc` = `[x20+0xdf4]` for Apple, 0 for us) → the
high byte of RGX 0x10208 (fw e188..e194).

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --sta 0x1c=1

then `--sta 0x1c=0x2`, `--sta 0x1c=0xff`, and combinations with the best T1
value (e.g. `--sta 0x1c=1,0x24=0x3f`).

Expected: `taj2: useq@0x1c=…`; otherwise identical.

- **Bins:** the high byte was the missing piece; keep the working pair.
- **No change:** 0x10208 is not the blocker. Go to T3.
- **Fault:** recover, note the value, continue.

## 3. T3 — the 1-sample flag, useq +0x48 = 1 (rank 3, risk low)

**D1 row:** useq+0x48 = `(byte[TA+0x850] == 2)` (kext 0x4452c) — Apple sets
1 for a 1-sample target, we send 0. The static decode says the 0x22 handler
never reads it, so this is a cheap control: if it changes anything, the
"not read" conclusion is wrong.

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --sta 0x48=1

- **Bins:** the word is live somewhere else in the firmware — re-audit the
  handler list for reads of the StartTA entry's +0x48.
- **No change (expected):** the word is inert; keep it at Apple's value
  anyway for exactness.

## 4. T4 — the free-list word in the per-unit record (rank 4, risk medium)

**D1 row:** the unit-state record's +0x10 = `*(u32*)useq[+0x0c]` (fw
e402..e404). Our free list +0x0 is never written, so the TA is handed 0;
Apple's value is unknown. This test repoints useq+0x0c at a scratch word
inside the cmd page so we choose the value. Firmware VAs are
`0xb0000000 + heap offset`; the geometry cmd page is heap `0x71000`
(`HEAP_GEOM_FRAG 0x6c000` + `R_CMD 0x5000`), so `cmd+0x600` is fw VA
`0xb00071600`.

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple \
        --sta 0x0c=0xb00071600 --cmd 0x600=0x5a5a5a5a

Expected: `taj2: useq@0x0c=0xb00071600 cmd@0x600=0x5a5a5a5a`; the dmesg
`unit state` dump shows `+10: 5a5a5a5a` in the ran unit's record.

- **Bins:** the record word matters (a per-unit output base/limit); sweep
  values (0, small counts, the real free-list semantics) to find what the
  TA wants.
- **No change:** the record word is inert; our 0 is as good as anything.
- **Fault / PM misbehaves:** something else also dereferences useq+0x0c
  (e.g. the PM loader); recover, and instead make the *real* free list's
  first word non-zero in a follow-up kernel change.

## 5. T5 — negative control: the skip flag, useq +0x2c = 1 (rank 5, risk low)

**D1 row:** useq+0x2c = `byte[TA+0xcd0]` (kext 0x44510); the handler
early-outs when it is non-zero: PM slot +0xb8 = 1, r11 = 1, straight to the
record write (fw e168..e16c → 0x1014e). Apple's byte is 0 after the ctor,
like ours — this proves the flag and the early-out.

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple --sta 0x2c=1

Expected: the job completes quickly; the `after ta` slot dump shows
`slot +b8: …00000001` (the skip value) and the region headers keep whatever
the previous run left (the TA did not touch them).

- **Exactly that:** the +0x2c skip bit is confirmed; our 0 (run) is right.
- **Binned:** the "skip" path is not what the decode says — re-audit.

## 6. T6 — the cmd+0x474 block path, live (rank 6, risk medium — run last)

**D1 row:** the block handler (fw e2f8 → 0x101c6 → 0x10db8) runs when
`*(u32*)cmd[+0x474] != 0`. Apple's constructor writes 0 there too, so this
is a liveness probe of a path neither side takes on a plain draw — but it
maps 16 block words into RGX (0x17420..0x17524, 0x14c20..0x14c3c — including
the R64[9]/[10] slots) and calls the PM loader `0x15fa4`, so it exercises
the map in the KB section (b).

    sudo python3 g10p-ta.py --frag-regs --frag-bufs 16 --bg-eot --progs \
        --geom --r16-mtile --post-compute \
        --vs0 3 --vs-pos -1.0,-1.0;1.0,-1.0;-1.0,1.0 \
        --draw 3 --vdm-state 0x4800c040,2,4 --ppp apple \
        --cmd 0x474=1 --cmd 0x4c0=0x5a5a0000 --cmd 0x4c4=0x5a5a0004

Expected: `taj2: cmd@0x474=0x1 …`; the job either completes (the block path
ran; the block registers are now known-live) or faults with a VA naming one
of the block words — both outcomes confirm the decode. Do **not** pair this
with `--frag`: the block path skips the mlist kick the fragment job consumes.

- **Completes:** the block path is live and safe to explore; a follow-up can
  fill the 16 block words with Apple-shaped values.
- **Fault:** the VA in the fault record names the first block word the
  firmware consumed; recover, and treat the block as live.
- **Hang:** use the draw09g recovery (wait for the fence; reboot if the
  post-compute cannot run). Do not repeat without a reboot.

---

## If all six leave the region headers empty

The StartTA command side is then as close to Apple's as this offline round
can make it: every word the 0x22 handler reads is either Apple-exact or
swept. The remaining suspects are outside the StartTA command entirely —
the vertex-output store address (the A11 equivalent of PDS_VS_DATA/DOUTU,
where the `st_var`s write) and the VCE/vertex-heap table contents (PM slot
+0xb0 → RGX 0x145f8; the TA reads the table, and ours is zero). The next RE
target is the kext's vertex-output setup, not another command-word sweep.
