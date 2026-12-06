# A11 (G10P) render jobs: geometry (TA) and fragment (3D), offline RE

Phase 2.1, started 2026-12-04. Sources: the G10P firmware (`gfx-t8015.bin`,
disassembled as Thumb, file offset = firmware address) and the AGXG10P kext's
`__TEXT_EXEC` disassembly (`g10p_exec.asm`, linked at 0; its `adrp` target
`-0x1610000` is kext `__TEXT` + 0x5c0). No Apple bytes here: offsets and
meanings only. Tools: `tools/g10p_skuops.py` (ops the kext emits) and
`tools/g10p_regmap.py` (RGX writes of a firmware handler, symbolic).

## SKU (microsequence) dispatcher

Firmware `0xda4e`: opcode = first word & 0x3f, `tbh` at `0xda5e` indexed by
opcode - 1, opcodes 1..0x2c (0x2d+ panics "Unknown SKU command type").
Unsupported: 7 RegWriteStream (`0x10bea`), 0x0d Jump, 0x1c Call, 0x1d Return.

Ops the kext emits (size = bytes the encoder reserves; cursor at encoder+0x68):

| op | first word | size | kext site | meaning | fw handler |
|----|-----------|------|-----------|---------|-----------|
| 0x01 | 0x101 / 0x201 / 0x801 | 4 | 436c8 / 40e84 / 448f8 | wait, event bits << 8: **compute 1, 3D 2, TA 8** (each job class's wait method) | 0xdaba |
| 0x05 | reg << 12 \| src << 8 \| 5, value | 8 | 40ea8 | RGX write32; src 2 = immediate next word | 0xdba2 |
| 0x0b | reg << 12 \| 0xb, mask, value | 12 | 40ec4 | RGX poll until (reg & mask) == value | 0xdc42 |
| 0x18 | 0x40000018 | 4 | 58b50 | End (the encoder's close; returns the stream's address, stored at cmd+useq) | 0x10820 |
| 0x19 | 0x19 / 0x80000019 | 0x20 | 58c1c | timestamp before (bit 31) / after a job; per command type offsets (TA 0x57c..0x5a4); optional, our compute jobs work without | 0xdd8e |
| 0x1f | 0x1f, flag bits 27/28/31 | 0x10 | several | TBD (around TA/compute starts, conditional) | 0xe09c |
| 0x22 | 0x22 | 0x60 | 44554 | **StartTA** | 0xe10e |
| 0x23 | 0x23 | 0x34 | 44678 | **FinalizeTA** | 0xe468 |
| 0x24 | 0x24 | 0x74 | 404e4 | **Start3D** (A10 Start3D is 29 words = 0x74 too) | 0xe756 |
| 0x25 | 0x25 | 0x48 | 405c0 | Finalize3D | 0xeabe |
| 0x26 | 0x26 | 0x48 | 40810 | 3D variant (partial render / store?) TBD | 0xebba |
| 0x27 | 0x27 | 0x34 | 40934 | 3D variant finalize TBD | 0xec62 |
| 0x29 | 0x29 | 0x48 | 43430 | StartCompute (driver verified) | 0xed3a |
| 0x2a | 0x2a | 0x2c | 434c8 | FinalizeCompute (driver verified) | 0xee48 |
| 0x2b / 0x2c | | 0x20 / 0x30 | 14f58 / 12684 | TBD | |

Method check: the kext's StartCompute takes `cmdVA + {0x18, 0x68}` from a
kext constant pair; that is exactly what the working driver writes.

## StartTA (op 0x22, 0x60 bytes), as the kext fills it

`x19` = the firmware command (CPU copy), `w22` = its firmware VA.

| word | value | A10 StartTA equivalent |
|------|-------|-----------------------|
| +0x04 | cmd + 0x3b4: 32-bit register array | w1 regs32 |
| +0x08 | cmd + 0x30: 64-bit register array | w2 regs64 |
| +0x0c | cmd[+0x20] (fw VA) | w3 free list |
| +0x10 | fw VA of a kext object (`[x21+0xdb8]`); the firmware reads its +0xa4/+0xac/+0xb4 | w4 PM slot (+0xa0 mlist, +0xa8 mtile array, +0xb0 vheap table) |
| +0x14 | fw VA of a units block + 4 | w5 units + 4 |
| +0x18 | fw VA (`[x20+0x90]`) | w6 channel |
| +0x1c | cmd[+0xc] | (A10 w7 skip ptr) TBD |
| +0x20..+0x38 | kext TA-object fields (0xda8, byte 0xcd0, 0xdf0, …) | TBD |
| +0x34 | cmd[+0x558] | scheduling token (A10 cmd+0x558) |
| +0x3c / +0x40 | cmd + 0x474 / cmd + 0x56c | TBD |
| +0x4c | cmd[+0x560] | TBD |
| +0x50 | u64 cmd[+0x4] | sequence number (as compute +0x3c) |
| +0x58 | context state + 0x6c | cancel threshold (as compute +0x44) |

The TA command keeps its microsequence address/size at **+0x464 / +0x468**,
as on the A10; the kext reads +0x54c (u64) into FinalizeTA.

## RGX writes (g10p_regmap.py)

**StartTA** (fw 0xe10e), R32 = word +0x04 array, R64 = word +0x08 array:

- R32[0..7] -> 0x14c88, 0x10130, 0x10120, 0x10128, 0x14c78, 0x14c68, 0x14c70, 0x14c80
- R64[0..10] -> 0x10140, 0x14820, 0x14c98, 0x14ca0, 0x10148, 0x10138, 0x10110, 0x10118, 0x14c38, 0x14c30, 0x14c20
- then per unit: 0x11000 = unit index, 0x11850 <- R64[11 + i]
- PM slot (word +0x10): +0xa0/a4 -> 0x14440, +0xa8/ac -> 0x14600, +0xb0/b4 -> 0x145f8
- also 0x10150, 0x10208; kick-ish writes of 1 to 0x14470, 0x14430, 0x14cc8, 0x10100

Rogue correspondence: **0x14c68/70/78/80/88 = A10 0xc08/10/18/20/28 + 0x14060**
(te_mtile1, te_mtile2, te_screen, mtile_stride, te_psg), 0x14c98/0x14ca0 =
0xc38/0xc40 (region header, tail pointers). The PPP registers (A10 0xc78,
0xc88, 0xc98) look moved to 0x10120..0x10130.

**FinalizeTA** (fw 0xe468): 0x14cb0 <- 0x40000000, MMU invalidations at
0x17020, cache flush 0x18030 <- 0x17.

**Start3D** (fw 0xe756):

- R32[0..14] -> 0x15378, 0x15380, 0x15120, 0x15128, 0x15130, 0x15138, 0x15140, 0x15148, 0x16038, 0x11f70, 0x15300, 0x15308, 0x15358, 0x14658, 0x14610
- R64[0..18] -> 0x10008, 0x15368, 0x15370, 0x10018, 0x15108, 0x15100, 0x15110, 0x15020, 0x15048, 0x15320, 0x15310, 0x15318, 0x15328, 0x15330, 0x15338, 0x15340, 0x16040, 0x16048, 0x10038
- per unit: 0x11890 <- R64[19 + i]; 0x15000 = 0..2 with 0x15028 <- 6, 0x1502c <- 0
- kick: 0x10040 <- 1. 0x15378 = A10 0xf18 (isp_mtile_size) + 0x14460.

Finalize3D (0x25) and 0x27 write no RGX directly (calls); 0x26 writes 0x14420 <- 2.

## Command types and the 3D side (second pass)

Command type (first word), from the kext's timestamp helper (kext 0x58c10,
switch on cmd[0]): **0 geometry** (stamps around +0x57c..+0x5a4), **1
fragment** (+0x8d0..+0x8f8), **3 compute** (+0x28c..+0x2b4; the driver's
type 3), 2 another command (+0x5fc..+0x628), TBD.

**3D command** (kext 0x403d4..0x40638), the A10 layout almost verbatim:
32-bit registers at **+0x3b0**, 64-bit at **+0x68**, microsequence address /
size at **+0x14 / +0x18**; cmd[+0x8ac] -> Start3D +0x40 (scheduling token),
cmd[+0x8b4] -> Start3D +0x64 and Finalize3D +0x04, u64 cmd[+0x8a0] ->
Finalize3D +0x08 (stamp address, value).

**Start3D (0x24, 0x74 bytes)**: +0x04 cmd+0x3b0, +0x08 cmd+0x68, +0x0c PM slot,
+0x10 units + 8, +0x14 cmd+0x860, +0x18 cmd+0x864 (partial-render words),
+0x1c cmd+0x890 (skip), +0x20 channel, +0x24 cmd, +0x28 cmd[+0xc], +0x2c..+0x3c
kext 3D-object fields, +0x40 cmd[+0x8ac], +0x44 flag, +0x48 cmd+0x748, +0x4c
cmd+0x8c0, +0x50..+0x60 flags, +0x64 cmd[+0x8b4], +0x68 u64 sequence, +0x70
context state + 0x6c (cancel). The A10's Start3D, with the sequence widened
to 64 bits and the partial/skip words moved into the command.

**Finalize3D (0x25, 0x48 bytes)**: +0x04 cmd[+0x8b4], +0x08 u64 cmd[+0x8a0],
+0x10 PM slot, +0x14 counter, +0x18 1, +0x1c units + 8, +0x20 cmd+0x890,
+0x24 cmd+0x860, +0x28 channel, +0x2c cmd, +0x30 cmd[+0xc], +0x34 cmd+0x8c0,
+0x38 flag, +0x3c, +0x40 0, +0x44 offset to End. The A10's Finalize3D less
one word.

**After the 3D wait** the kext's wait method also emits: op 5 RGX 0x10a10 <- 0x10,
then op 0xb poll RGX 0x15030 until (v & 0x800001ff) == 0x800001ff.

So a plain render is StartTA, wait 0x801, FinalizeTA, End on the geometry
queue and Start3D, wait 0x201 (+ write/poll), Finalize3D, End on the fragment
queue. 0x26/0x27 are the kext's other 3D path (TBD: partial render?).

**TA command fill** (kext 0x44704; x1 = command, x2 = kext TA object):
R32 (cmd+0x3b4): [0] 0x20000 and [1] 0x88 constant, [2] flag bits (2, 0x800
conditional, bits from object bytes 0xcd2/0xcd8), [3..6] object +0xd90 (16
bytes), [7] object +0xda0. R64 (cmd+0x30): [0] 0 / 0x100 / 0x200 by object
byte 0x850, [1] constant 0x1e3ce5081e3ce508, [2] object +0xcf0 (region
header), [3] +0xce0 (tail pointers), [4..5] +0xd80, [6..7] +0xc48, [8] 1, [9]
+0xc08, [10] +0xba8 & ~3, then one per GPU unit (cmd+0x88 + 8i): object
+0xc98 + i * [+0xca0] | [+0xca4] << 1 | 1. The unit count comes from the
device (3 on the A11: the firmware's 3D loop selects units 0..2).

PM slot reads in StartTA: +0xa0, +0xa4, +0xa8, +0xac, +0xb0, +0xb4, +0xb8:
the A10 slot layout (mlist, mtile array, vheap table, skip).

## Why the pre-merge writers never worked

`gpu/t8015-g10p-v3`'s `pvr_apple_g10p_write_ta_job()` / `_3d_job()` used the
A10's SKU numbers (5 StartTA, 6 FinalizeTA, 7 Start3D, 8 Finalize3D, 2 End)
and the A10 argument layouts. On G10P op 5 is an RGX write, 7 the unsupported
RegWriteStream (panic), and End is 0x18 with bit 30. The queue builders
(`build_ta` / `build_3d`, as `build_compute_queue`) are still the right shape.

## Register names

Neither the kernel's `pvr_rogue_cr_defs.h` nor Mesa's `csbgen/rogue/cr.xml`
(field layouts only, no offsets) gives the TA/3D register offsets; on Rogue
they are firmware-side. Names come from the A10 slot names where the shift
holds (TE block above). A job interface can pass the values through, as the
A10's Apple extension does; the kext fills give iOS's values (constants
above).

## Next

1. Name the registers: what the kext TA/3D-object fields are (Metal's
   userspace arguments), e.g. which is the VDM control stream base (TA R64
   [10] = object +0xba8 & ~3 is a candidate); the 3D command fill.
2. The free list structure (StartTA +0x0c; read in helper calls).
3. The geometry/fragment queues' setup in the init data (work rings 0/1,
   queue objects), as compute's; the stamps the finalize ops write.
4. Then Phase 2.2: a DEBUG clear-only fragment job, adapting the A10
   writers (pvr_apple_layout.c) to these layouts.

## Phase 2.2 step 1: skip jobs on the device (2026-12-04)

DEBUG branch `debug/t8015-render` (kernel worktree t8015-event-ack, local
only): debugfs `apple_g10p_render` takes `3d`, `ta`, `ts` (StartTA + End),
`tw` (StartTA + wait + End). Script `device/gpu-render-skip.sh`
(`ORDER="3d ts tw ta"`). Logs: gpu-probes/render-skip{1..4}-2026-12-04.

- **Fragment skip job works** (round 3): Start3D 0x24 / wait 0x201 /
  Finalize3D 0x25 / End, PM slot +0xb8 = 1. Both stamps (STAMP0 at
  HEAP_STAMP+0x24, STAMP1 at +0x20) become the seq, the ring consumer
  advances, and 32 compute jobs pass after it.
  Needed beyond the decoded command:
  - PM slot +0xbc → a block; the retire path reads its +0x20 and clears it
    (fw 0x3522; crash with it 0, round 1).
  - Free list +0x60 → a word ≠ free list +0. The firmware keeps the last
    fragment job's free list (state at fw 0x33e60 +0x30) and, at its next
    event, compares `*(fl+0x60)` with `fl+0` (fw 0x3422; crash with it 0,
    round 2). Not equal → plain clear-state path (0x342e).
- **Geometry job faults the GPU even as StartTA + End** (`ts`): RGX 0x17040 =
  0x6000231 → read, VA 0, level 1, requester 0x02, context 0, firmware
  record class 0 (compute USC faults are requester 0x11, class 2). The
  StartTA skip path is taken (fw 0xe15c → 0xfe6e → 0xe3e8 → 0xfea4, next
  op), so the read comes from the geometry dispatch itself, most likely the
  parameter manager loading our all-zero free list (stack base 0). The
  firmware recovers (fault record → restart; compute passes after).
  The G10P free list is 0x88 bytes (dispatch cleans 0x88 at fw 0xc252; A10
  0x74); the dispatch writes cmd+0x18 into fl+8 (fw 0xc28a) and indexes a
  free-list table at fw 0x8dd30 by cmd+0x18 (fw 0xc392).
- Next: decode the G10P free-list layout (kext fill; A10 has stack base
  +0x18, size +0x20, +0x28, PM state +0x3c/+0x50, top +0x40), and give the
  geometry job a GPU-mapped stack. That needs a VM: drive the harness from
  a userspace script that holds a VM (one compute job switches to it) and
  passes the stack's VA to debugfs.

### Update: geometry completes too (rounds 5-9, 2026-12-04 late)

- **The geometry fault was the hardware running our zeroed job.** Tagging
  regs64 with unmapped addresses (0x70000000 + i * 0x1000000) moved the fault
  to 0x7a000000: regs64[10] (cmd+0x80, RGX 0x14c20) is what the VDM reads
  first, so it is the **control-stream base**, and StartTA took its normal
  path (programming + kick RGX 0x14cc8 <- 1, the only writer of that
  register).
- **PM slot +0xb8 is firmware-managed, not a host skip flag.** After a
  geometry job our +0xb8 = 1 reads back 0: the firmware clears it before
  StartTA reads it. It sets it itself when the job is cancelled
  (op+0x2c, fw 0x1014e), and then skips.
- **Cancelled geometry job completes** (`tc`: context cancel word 0):
  StartTA / wait 0x801 / FinalizeTA / End; both stamps = seq, ring consumer
  advances, no fault, compute fine after. So the G10P geometry queue,
  command, descriptor (+0x548), StartTA/FinalizeTA layouts and stamps all
  work. The fragment job completes as well (slot +0xb8 stays 1 there).
- Per-engine table at fw 0x2f870, 16-byte rows {dispatch, retire, ?, 0}:
  TA {0xc207, 0x28fd, 0x73e3}, 3D {0xc623, 0x3021, 0x7a9d}, then 0xc73f,
  0xc743, 0xc83d rows. The 3D dispatch (0xc622) clears the 3D slot's +0xb8
  and +0xc0 unless its job links a type-6 object.
- Free list (fw 0x17be0 loads it into the PM, RGX 0x144a0..0x144c4 for one
  slot, 0x144d0..0x144f4 for the other; reached from command type 5 and the
  event handler, not from the plain TA dispatch): +0x1c u64 stack base
  (low 4 bits cleared) -> 0x144a8/ac, +0x24 size, +0x28 -> 0x144b0, +0x2c
  count, +0x30 grow consumer (== *(+0x40)+4: nothing to grow, early exit),
  +0x38 u64 buffer of +0x2c << 5 bytes, +0x40 PM state pointer, +0x44 ->
  0x144b4, +0x54 grow block size (0x20000), +0x58 u64 -> 0x144c0/c4. The
  A10 layout shifted by 4 bytes.
- Next (step 2): a real geometry job needs GPU memory in a VM: control
  stream (regs64[10]), PM slot buffers (+0xa0 mlist, +0xa8 mtile array,
  +0xb0 vheap), free list stack, tile/region buffers. Drive the harness
  from a userspace script that holds a VM (one compute job switches to it)
  and passes buffer VAs through debugfs; start with a minimal VDM control
  stream that only terminates.

## Phase 2.2 step 2: first real geometry job (2026-12-04 night)

`device/g10p-ta.py` + `device/gpu-ta.sh`, DEBUG kernel `debugfs
apple_g10p_render` binary record "TAJ1" (176 bytes: regs32[8], regs64[11],
units[3], mlist/mtile/vheap). The script holds a VM, runs one checked compute
job (switches the GPU to the VM), maps 1 MiB at general heap +0x100000 and
points the job's buffers into it (stream +0, mlist +0x10000, mtile +0x20000,
vheap +0x30000, units +0x40000 stride 0x8000, regions +0x70000, tails
+0x78000). Control stream = one word 0xc0000000 (VDM stream terminate, block
type 6 << 29). regs32 = 0x20000, 0x88, 2, 0...; regs64 = 0, 0x1e3ce508
1e3ce508, regions, tails, 0, 0, 0, 0, 1, 0, stream. Logs: gpu-probes/ta1,
ta2(-dmesg).

- **The geometry hardware runs on our buffers: no fault, and the PM writes
  the macrotile array** (mtile = {i, 0x08001700} per entry, i = 0..), so
  StartTA's PM commands (0x14470, 0x14430, 0x145e0) work on our memory.
- **The job does not finish**: the firmware consumes it (ring consumer 1),
  no stamps after 2 s, no fault, no crash; compute fine after, clean rmmod.
- Status before/after (registers the firmware itself reads; list in the
  DEBUG driver, from `RGXREADS=1 tools/g10p_regmap.py`): only 0x14c30/34
  (regs64[9]) and 0x14c38 (regs64[8]) took the job's values and **0x14c60
  went 0x1 -> 0x11** (bits 4-7 are copied to 0x14800 by the context-store
  routine at fw 0x10fa8). Event status 0x10bf0/0x10bf4 stays 0, and **all PM
  free-list registers (0x144a8..0x144f8) are 0**: the PM has no free list.
- Likely: even an empty stream makes the TA ask the PM for pages; with no
  free list loaded it stalls (and any grow finds nothing pending).
- **How a free list reaches the PM** (open): only fw 0x17be0 writes the
  free-list registers; the TA dispatch (0xc206) calls it for a *linked*
  object of type 5 (`[obj] = 5`, obj+4 MMU context?, obj+8 -> fl+8, obj+0xc
  free list). The scheduler calls dispatch(r0, cmd = pool entry+8 & ~0x1f,
  linked = pool entry+0xc, entry) at fw 0x12b2c. Pool entries (44 bytes) are
  filled at fw 0x12582 (+0 = 0, +8 = cmd | flags, +0x10, +0x18..+0x28 = 0);
  +0xc is set at fw 0x14fb8 to the scheduling object being processed (r8:
  +4 -> word compared with +8, +0xc slot byte, 0x80 = none, +0x10 token,
  +0x18). The 3D dispatch takes a linked type-6 object (free list at +0x14;
  "release"). The kext's side: AGXParameterManagement::prepareAndRetain
  (kext ~0x4f4a4) retains five buffers per TA command (descriptor
  +0x9f8..+0xa18) and tracks producer/consumer at *(+0xa0)+4/+8, the pair
  the firmware compares at fl+0x40.
- Next: find how the kext submits the type-5 object (probably its own
  entry on the geometry queue that the scheduler links to the next TA
  command), then give the free list a mapped stack of PM pages.

### The geometry stage completes (2026-12-04 night, rounds ta3/ta4)

**First complete G10P geometry job**: stamps = seq, ring consumer advances,
no fault, no firmware crash (gpu-probes/ta4). What it took, on top of step 2:

- **PPP terminate stream** (as the A10): `0x300 | hi(state)`, `lo(state)`,
  `0xc0000000`; state = `0x02000000, 0x00040001 (TERMINATE0: last tile
  column/row), 0`.
- **64x64 TE/PPP values** (A10 self-test, mapped through the StartTA
  layout): regs32 = 0x20000 (0x14c88 TE_PSG), 0x88 (0x10130), 2 (0x10120
  PPP_CTRL), 0x003f003f (0x10128 PPP_SCREEN), 0x1001 (0x14c78 TE_SCREEN),
  0x10100c x2 (0x14c68/70 TE_MTILE1/2), 16 (0x14c80); regs64[4] = 0x88,
  regs64[9] = a zeroed call-stack buffer (0x14c30, = A10 0x418 + 0x14818).
- **A free list bound through a type-5 command**: the command ring is
  scanned by fw 0x14bcc, which branches on the command type (0..9; 0 TA, 1
  3D, 3 compute, 5 free-list bind, 6 free-list release, ...). A type-5
  object `{5, GPU MMU context (0), value for fl+8, free list fw VA, token}`
  placed on the ring **right after the TA command** is linked to its pool
  entry (+0xc) and handed to the TA dispatch, which loads the free list into
  the PM (fw 0x17be0). The work ring gets **one** entry for the job, whose
  head covers both commands (two work entries -> crash at fw 0x2167c on the
  empty second one).
- Free list (A10 layout + 4): +0x1c stack GPU VA, +0x24 pages * 4, +0x28 0,
  +0x2c pages / 32, +0x30 0 (= PM state +4: no grow), +0x38 buffer, +0x40
  PM state, +0x44 pages - 1, +0x50 PM state + 0x40, +0x54 0x20000, +0x58
  buffer. **Stack entries are PM page physical addresses >> 12** (4 KiB PM
  pages; the DEBUG module's 1 MiB dma buffer, debugfs apple_g10p_pb).
- Result: PM free-list registers loaded (0x144ac = stack hi, 0x144b4 = top
  0xff, 0x144b8 = 0xfa: 5 pages taken), MLIST = the 5 pages, MTILE array
  updated, region headers written, 0x14530 = 0xd.
- **Open: the PM writes pages back to the stack later** (GPU write fault at
  stack + 0x3c0, requester 0x1, after the script's VM was gone and compute
  ran in another VM). The free list must stay mapped (a shared/kernel heap
  as Rogue does) or be released (fragment job, type-6) before its VM goes.
- Next: a fragment job that consumes this geometry output (Start3D with
  the region headers / PM state, type-6 release), keeping one VM for both.

### Phase 2.2 step 3: fragment job on the geometry output (2026-12-04 night, frag1..3)

**3D command fill** found in the kext (0x409xx..0x40c34; the variant at
0x40c38.. writes the same fields 0x50 lower, another command layout).
x1 = command, x2 = kext 3D descriptor:

| Slot | RGX | Value |
|---|---|---|
| r64[0] (+0x68) | 0x10008 | tile/samples: 0x1000/0x2000 (desc+0x41c tile w == 32), 0x4000/0x8000 (+0x420 tile h == 32), \| 1/2/3 for 2/4/8 samples (+0x7c0) |
| r64[1..2] | 0x15368, 0x15370 | desc +0x580 (16 bytes) |
| r64[3] | 0x10018 | desc +0x7b0 |
| r64[4..5] | 0x15108, 0x15100 | desc +0x430, +0x428, each & ~3 |
| r64[6] | 0x15110 | 0 |
| r64[7..8] | 0x15020, 0x15048 | desc +0x6c0, +0x6d0 |
| r64[9] | 0x15320 | desc +0x5d8 |
| r64[10] | 0x15310 | desc +0x438 & ~0xf |
| r64[11] | 0x15318 | desc +0x5c0 |
| r64[12..13] | 0x15328, 0x15330 | desc +0x5e0 (16 bytes) |
| r64[14..15] | 0x15338, 0x15340 | desc +0x5f8 (16 bytes) |
| r64[16] | 0x16040 | desc +0x810 |
| r64[17] | 0x16048 | desc +0x7b8 >> 2 (30 bits) |
| r64[18] | 0x10038 | 0x100/0x200 (byte +0x850), \| byte +0x78d << 16, \| 0x40/0x80 (byte +0x851) |
| units (+0x100) | 0x11890 | desc +0x720 + i * [+0x72c] \| [+0x730] << 1 \| 1 |
| r32[0..1] (+0x3b0) | 0x15378, 0x15380 | low words of desc +0x6d8, +0x6e0 |
| r32[2..5] | 0x15120..0x15138 | desc +0x7d0 (16 bytes) |
| r32[6..7] | 0x15140, 0x15148 | desc +0x7e0 |
| r32[8] | 0x16038 | desc +0x7c8 |
| r32[9] | 0x11f70 | desc +0x6b8 |
| r32[10..11] | 0x15300, 0x15308 | desc +0x710 |
| r32[12..13] | 0x15358, 0x14658 | constant 0x1f, 0 (kext __TEXT+0x878; 0x15358 resets to 0x1f, = A10 0x6d0) |
| r32[14] | 0x14610 | 0 |

**3D dispatch** (fw 0xc622): with nothing linked to the fragment command, it
clears the PM slot's +0xb8/+0xc0 and the job runs. A linked type-6 object
`{6, GPU MMU context, value for fl+8, arg, load flag, free list}` (+0x10 != 0:
load the free list into the PM, fw 0x17be0; else fw 0x17890 with +0xc).

**Result**: the fragment command pointed at the geometry job's PM slot and
free list (cmd +0x20/+0x24, Start3D +0x0c, Finalize3D +0x10) **starts**: the
PM's 3D side is loaded consistently (0x14448/4c = the macrotile list,
0x144d8/dc = the stack, 0x144e4/e8 = top 0xfa, 0x144f8 = the +0x58 buffer,
0x14560 = 0xd as 0x14530 for TA), Start3D writes its registers and kicks.
It never signals the end of the render (2 s): stamps stay 0, no MMU fault,
no firmware crash, and compute jobs afterwards are fine. Same with all
registers 0, with tiles/macrotile size/region headers, and with 0x15358 =
0x1f. **The write-back fault of ta4 is gone** (the 3D side holds the pages).

Likely missing: the background and end-of-tile programs (the A10 needed
both, PDS_BGRND / EVENT_PIXEL_PDS); with 0 the USC is pointed at the code
heap's offset 0. Candidates: r64[12..15] (desc +0x5e0..+0x600, the A10's
background/EOT descriptor shape). Next (offline): how AGXMetalA11 fills the
descriptor fields +0x5c0..+0x600 (background / end-of-tile program words)
and a minimal G10P end-of-tile program.

### Step 3, second session: where the fragment job stalls (2026-12-04, frag4..frag11)

- **The stall needs the geometry job's PM slot** (frag5): own slot + own
  free list -> completes (stamps 1); own slot + geometry free list ->
  completes; geometry slot + own free list -> stalls. The 3D side consumes
  the geometry output (macrotile list/array) and never finishes.
- **Background/end-of-tile programs** (AGXMetalA11): the background pair is
  `{variant+0x780 & 0x7fff | pass bits << 15, ESL address & ~0x3f |
  variant+0x788 & 0x3f}` (calculateBackgroundObjectBits 0x209e44e34;
  endRenderPassCommon stores it at render command +0x4e8/+0x4f0, a second
  pair at +0x270/+0x278). The variant ctor (0x209e081a8) uses the compute
  header formula with 2 instead of 3 for few temps: trivial program =
  `{2, esl | 4}`. Apple's own `59__agc.eot` and `89__agc.background`
  (local corpus) are one `0x0108` each: a stop-only shader is a valid G10P
  end-of-tile program. Stop-only ESL, and ESL = LoadShader(stop shader) +
  stop, in r64[12..15]: no change (frag4, frag7).
- **Tag sweep** (frag8..11): unknown fragment regs64 set to unmapped tags
  `0x7i000000`. Only **r64[16] (0x16040, desc+0x810)** is read (read fault
  VA 0x80000000, requester 0x4, before the ring consumer moves). desc+0x810
  is a resource's GPU VA (kext 0x1990, vtable +0x98). With a zeroed buffer
  there, nothing else faults: r64[1..9], [10] (region headers), [11..15]
  (program candidates), [17], [18] are never read; a buffer filled with
  pointer tags is not followed. The per-unit words (cmd+0x100) are not
  touched either.
- So the 3D side stalls **inside the PM/ISP macrotile walk, before any
  per-tile work** (no region header read, no program fetch). Suspects: the
  macrotile/ISP configuration (0x15378 = A10's 0x00040004, 0x10008 tile
  mode, 0x15380, the 32-bit block r32[2..11]), the PM slot's VHEAP table
  (+0xb0, zeroed), or a PM 3D state the geometry side leaves (FinalizeTA).
- Kext render-target copy (0x5f5d0, kext object <- render target RT):
  desc +0x7b0 = RT+0xb0, +0x7b8 = RT+0x20, +0x7c0/+0x7c8 = RT+0xb8/+0xbc,
  +0x7d0..+0x7e4 (r32[2..7], 0x15120..0x15148) = RT+0xc0..+0xd4 (six
  words, the A10's six line-rasterisation floats' spot), geometry side
  +0xd80..+0xda0 = RT+0xf0..+0x110 (TE values). The 3D block +0x428..+0x778
  (0x350 bytes, macrotile size at +0x6d8) is filled elsewhere: open.

## Step 3, third session (2026-12-04): program registers, geometry values, the VA-0 read

**Userspace render command = U + 0x448** (U = the struct the kext copies at
0x1300): background header/data (us+0x4e8/+0x4f0 -> U+0xa0/0xa8) go to
**r64[1]/[2] = 0x15368/0x15370**, end-of-tile header/data (us+0x508/+0x510 ->
U+0xc0/0xc8) to **r32[0]/[1] = 0x15378/0x15380**. A second copy sits at
us+0x270..0x298 (probably the partial-render programs). 0x15378 is therefore
not ISP_MTILE_SIZE. A program pair is {variant+0x780 & 0x7fff | pass bits << 15,
ESL & ~0x3f | variant+0x788 & 0x3f}; the trivial one is {2, ESL | 4}.

**Kext geometry (0x43f60 TA side, 0x43c88 3D side, out = RT+0xb0):**

- TA RT+0xf0 = tile mode (0x1000/0x2000 for width 16/32, 0x4000/0x8000 for
  height) | log2(samples) -> TA r64[4]; RT+0xf8 = sample positions -> r64[5]
  (0x88 for one sample).
- 3D: RT+0xb0 = sample positions (r64[3] 0x10018), RT+0xb8 = samples,
  RT+0xbc = macrotiles (w | h << 16, r32[8] 0x16038), RT+0xc0..0xd4 =
  tan(15°)/W, tan(15°)/H, tan(60°)/W, tan(60°)/H, 16·W, 16·H as floats
  (r32[2..7] 0x15120..0x15148; zero size gives 1.6e-5 / 1.06e-4 / 262144).
  RT+0x20 = 0x50 per macrotile, i.e. region-header bytes (8 × 40-bit headers)
  -> r64[17] 0x16048 as >> 2.

**Results (frag14..26, no hangs):** with the geometry values the fragment job
on the TA's PM slot still stalls until **0x16048 is non-zero**; then it faults
reading **VA 0 (RGX 0x17040 = 0xc043a1d, requester 0x3a)**. The address does not
move when every register is tagged (r64, r32, units), when the VHEAP table,
the PM slot state words (+0, +0x30, +0x38, +0x70, +0x78, +0x90, +0x98) or the
r64[16] table are tagged. The same registers on the fragment engine's own,
empty PM slot complete. So the read comes from the geometry output.

**Region headers are 40-bit entries** with flags only: 0x20 on tiles 0, 1, 16
(non-empty), 0xb0 on tile 17, 0x60/0x70 elsewhere (empty; 0x10 marks
macrotile ends). No pointer bits: control streams start at **PM-virtual
offset 0** (mlist[0] = physical page 0xc3fb). The ISP therefore needs the
PM's translation for 3D, and something about it is not set up. Tagging
cannot find a page-table base (a bad table base still reports the
translated VA 0). The mtile array is {i << 24 | region offset (0x28·k), 0x08001700 + k}.
Type 6 objects only manage the free list after the 3D pass
(fw 0xc622 -> 0x17890 / 0x17be0).

### PM MMU contexts and the control stream (frag27..32)

- The firmware's PM context IDs come from the literal pool at fw 0x85d0:
  **TA {2, 1, 3}, 3D {5, 4, 6}** (globals 0x8dbc0..0x8dbd4). The PM load
  (fw 0x15fa4, r1 = 0 TA / 1 3D) invalidates them through 0x17020
  (ctx << 3 | 4) and writes the PM slot's state words into the MMU block:
  slot +0x10/+0x18 -> 0x17200 (TA) / 0x17240 (3D), +0x30/+0x38 -> 0x17280 /
  0x172c0, +0x50/+0x58 -> 0x17310 / 0x17350, +0x70/+0x78 -> 0x17390 / 0x173d0,
  +0x90 -> 0x17300 / 0x17308, +0x98 -> 0x17410 / 0x17418, +0x08 -> 0x14450 /
  0x14458, +0x00 -> 0x14480 / 0x14488, +0xa0 (& ~0xf) -> 0x14440 / 0x14448.
- After the geometry job the slot holds one PM space: +0x10 = PB page 0xfb
  | 1 (the page catalogue the PM built: +0 -> dir 0xc3fa -> PT 0xc3f9 -> 20
  pages ff..e9; +0x20 -> dir 0xc3e4 -> PT 0xc3e3 -> 20 pages e8..d3),
  +0x18 = 0x2_00000001, +0x50 = 0x10000, +0x58 = 0x2_00010000. +0x30/+0x38,
  +0x70/+0x78 stay zero.
- The fault "VA 0, ctx 4" was the 3D's PM context 4 reading the control
  stream through the empty second set. **Copying +0x10/+0x18 -> +0x30/+0x38 and
  +0x50/+0x58 -> +0x70/+0x78 before the fragment job fixes it** (TAJ1 flag 16).
- The control stream (PM-virtual 0 = PB page 0xff) was never written by the
  geometry job (terminate-only VDM stream). Filling it shows the word types:
  type 0 = primitive-block pointer, VA = word << 2 in PM context 5 (fill
  0x00010000 -> fault VA 0x40000); 0x40000000 -> read 0x1fc1bfc40; zero ->
  read 0x1fc180000 (after a mapped read at 0); **0x80000000 / 0xc0000000 =
  terminate**: no fault, command consumed.
- With a terminated control stream the 3D pipeline goes busy:
  **0x15030 = 0x1fb** (the firmware waits for 0x800001ff; bits 31 and 2 busy)
  and **0x16058 = 2**. The background/EOT programs are never fetched (data
  words tagged to unmapped VAs: no fault), and no register tag faults. The
  stall sits after the ISP, around the 0x16040 unit (r64[16] = desc+0x810 =
  GPU VA of the object passed to kext 0x18f8: vtable +0x98/+0xa0/+0xa8 give
  VA/size/CPU pointer, +0x80 a submission counter, +0xc0[+0x2c] -> desc+0x808).

### FIRST COMPLETE RENDER PASS (frag40..42, 2026-12-04 late)

**r64[16] (0x16040) = the geometry job's macrotile array** (PM slot +0xa8
buffer, {i << 24 | region offset, 0x08001700 + k}, last entry flagged 0x80)
with r64[17] (0x16048) = 0x14 (0x20 works too): the fragment job on the TA's
PM slot **completes** (stamps 1/1, 0x16058 = 3, 0x15030 back to 0x800001ff).
The 3D PM load never programs the mtile array itself; the 3D command
passes it.

Working set (g10p-ta.py): `--frag-regs --frag-bufs 16 --bg-eot --progs
--geom --pm-copy 1 --pb-fill 0xc0000000 --r16-mtile --post-compute`:

- geometry: as ta4 plus TA r64[4] = 0xa000, r64[5] = 0x88;
- before the fragment job: PM catalogue set copied to the second space
  (slot +0x30/+0x38, +0x70/+0x78), empty PB pages filled with terminate
  words 0xc0000000 (the terminate-only VDM stream leaves the control stream
  unwritten);
- fragment: bg r64[1]/[2] and EOT r32[0]/[1] = {2, ESL | 4} (stop-only ESL),
  r64[0] 0xa000, r64[3] 0x88, r32[2..7] line floats, r32[8] 0x40004,
  r32[12] 0x1f, r64[10] = region headers, r64[16] = mtile array,
  r64[17] = 0x14.

The firmware returns the pages to the free list at its **next event**, not at
completion: a compute job in the same VM after the render makes the PM write
all 45 pages (40 data + the five page-table pages fb, fa, f9, e4, e3) back to
the stack (+0x34c..+0x3fc). Without it the write lands after the VM is gone
(the old "PM write-back fault" at stack + 0x3c0, requester 0x1) and the next
job times out; the driver resets and recovers.

No program was fetched in this pass (empty tiles; terminate-only control
streams), so the background/EOT words are still unverified.

### Minimal render pass and the first fragment-side shader (frag43..45)

- **Only r64[16] = macrotile array was missing.** Without the PM catalogue
  copy and without the terminate fill the pass still completes (frag43a/b,
  frag44m). The earlier ctx-4 VA-0 read and the unwritten control stream
  were symptoms of the wrong 0x16040 value, not separate problems.
- Minimal args: `--frag-regs --frag-bufs 16 --bg-eot --progs --geom
  --r16-mtile --post-compute`.
- With every program data word tagged (frag43c) the fault is at
  **0x2c7f000000 = USC code base + r32[1] & ~0x3f**: the end-of-tile program
  (r32[0]/[1] = 0x15378/0x15380) is launched from the USC code heap like a
  compute program.
- **The end-of-tile program runs a USC shader** (frag45): EOT pair
  {2, (usc + 0x3000) | 8}, ESL = LoadShader(usc + 0x3040, 2 chunks) + stop,
  kernel = compute-style addr/mov/store32/wait/end writing 0x33333333 to the
  test buffer. The word appears after the next job's cache flush (the DEBUG
  render path does not flush after the fragment job; compute's cache command
  0x40 should follow it).
- Next: background program effect, a real tile write-out (pixel back end
  emit from the EOT shader), geometry with real primitives.

### The background program runs (frag46..48, 2026-12-05)

- With only the EOT pair set, a background store shader (bg pair r64[1]/[2]
  = {2, (usc + 0x3400) | 8}) does not run.
- **r32[11] = 0x15308 bit 9 (0x200) enables it** (bit 8 alone does not) --
  Rogue's ISP_BGOBJVALS.enablebgtag. r32[10]/[11] come from one u64 (desc
  +0x710 = U+0x2c8), so 0x15300 is probably ISP_BGOBJDEPTH. 0x11f70,
  0x15300, 0x15020, 0x15048 = 0x300 change nothing visible.
- Both shaders run in one pass: background 0x44444444, end of tile
  0x33333333, job completes, PM pages return, later jobs pass.

### How the fragment programs run (frag49..54)

Probe shaders launched by the background and end-of-tile ESLs
(LoadShader + stop, 2 chunks) on the 64x64 render (2x2 tiles of 32 px):

- sr48 (compute: thread_position_in_threadgroup.x) = 0, sr80 = 32,
  sr0 = 1, sr1 = 1 in both programs; indexing stores by sr48/sr80/sr0/sr1
  writes exactly one word.
- A load/add/store counter in each program ends at **1** (end of tile 1,
  background 1).
- So each program runs as **one thread, apparently once per render** (or the
  four tiles' runs see identical special registers). It is not yet a
  per-pixel launch: the ESL format for fanning out over a tile (Apple's
  BackgroundObjectProgramVariant / EndOfTileEmitter ESLs) is the next
  thing to decode, together with the pixel back end.

### Only the last tile runs the fragment programs (frag55..62)

- Special registers (names from the AGX2 sreg table) in the EOT/bg shaders:
  tg_x = tg_y = 1, tg_x/y_size = 32, tp_in_grid = (32, 32), local_x/y = 0,
  simd_elem = simd_grp = pvquad = pvsimd = 0, cvgmsk 9, smpmskin 0xc,
  pass 2, ptype 6, libdepth 16, cluster 2. One lane, thread (0,0) of tile
  (1,1): the programs run once, for the last tile only.
- The TA (no primitives) writes region headers 0x20 for tiles 0, 1, 16 and
  0xb0 for tile 17 (0x80 = last?, 0x10 = ?); empty tiles outside the render
  are 0x60/0x70. Hypothesis: empty tiles are skipped as on Rogue without
  ISP_CTL.PROCESS_EMPTY_TILES, the last tile is always processed.
- No effect on this: bit 17 (Rogue PROCESS_EMPTY_TILES) on 0x15308, 0x11f70,
  0x15300, 0x14658, 0x14610; Apple's LdShdrTransformFragment bits
  (0x100040100) in the LoadShader word; Start3D +0x54/+0x50 (0x15028 3 vs 6);
  sr probes in the other program pairs r64[4]/[5], [12]/[13], [14]/[15]
  (never launched).
- Apple's fragment LoadShader transform (AGXA11FamilyRenderContext init,
  stored at ctx+0x568): bit 8 = imageblock non-empty, bits 17..21 =
  ceil(imageblock bytes / 0x800) (32 -> 0), bits 22..23 = log2 samples,
  bits 32..35 = pixel bytes / 8 (16 -> 0); imageblock bytes =
  (bpp & ~3) * tileW * tileH * samples + extra.
- Kernel DEBUG flag 2048 + g10p-ta.py --split: TA alone, userspace edits
  the region headers, fragment-only submit. Unedited = same result;
  setting 0x10 or 0x80 on tiles 0/1/16 makes the fragment job time out
  (no fault, recovered).
- Next: real primitives so tiles are non-empty (VDM stream + vertex shader).

## Toward real primitives: the G10 VDM stream is Rogue's (2026-12-05)

Mesa's public Rogue csbgen XML (rogue_vdm.xml / rogue_ppp.xml, MIT) matches
AGXMetalA11's VDMEncoderGen2 exactly in the block layout:

- Header bits 31:29 = block type: 0 PPP_STATE_UPDATE, 1 PDS_STATE_UPDATE,
  2 VDM_STATE_UPDATE, 3 INDEX_LIST, 4 STREAM_LINK, 5 STREAM_RETURN,
  6 STREAM_TERMINATE (0xc0000000, already used).
- **Draw** (SampledRenderContext::drawPrimitives 0x209e60be4): 5 words
  `{0x6e44xx00 | topology << 8, count, instances - 1, first vertex, split}`
  = INDEX_LIST0 with count/instance/offset/split present, index_size 2;
  topology per PrimitiveTypeToVDMCTRLTypeNonIndexedDraw (0x209ec50a0):
  point 0, line 1, line strip 3, **triangle 6**, triangle strip 9; split
  table 0x209ec50c8: point 0x200, line 0x100, strip 0x1ff, **triangle 0xaa**,
  tri strip 0x1fe. Indexed: 0x7e42xxxx (+ index address words).
- **VDM state** (VsStateToken ctor 0x209d616f8): header 0x48000000 |
  cam_size << 7 (cam size from the VS output count: <9 -> 0x80, <0x19 ->
  0x30/0x40, ...) | (0x8040 unless arg3) | flatshade << 1, i.e.
  VDM_STATE0 with vs_data_addr_present. The PDS data/code words are replaced
  by ESL config words; tokens precomputed in VertexProgramVariantESLState
  +0x56c (16 bytes each; six precomputed variants). Not yet traced: how
  the ESL address lands.
- **PPP state** (encodeAndEmitRenderState 0x209d453fc, cursor ctx+0x28):
  each state block is copied to a data buffer and referenced by a 2-word
  PPP_STATE_UPDATE `{word_count << 8 | addr >> 32, addr}`; block sizes seen
  5, 2, 6, 9, 3, 2 words. One 3-word block defaults to
  `{flags | 0x10000, 0x1e3ce508, 0x4a0 bits}` (pipeline +0x1c8..0x1d0;
  0x1e3ce508 is already TA regs64[1]).
- Plan: VDM stream = PPP state blocks (header + ISP ctl/A/B, viewport,
  output selects, varyings, fragment program), VDM state (vertex ESL),
  INDEX_LIST draw of 3 vertices, terminate.

### First vertex shader runs (draw01..03, 2026-12-05)

- VDM stream `PPP(terminate state), INDEX_LIST {0x6e440600, 3, 0, 0, 0xaa},
  terminate` with **no VDM state**: the TA fetches a vertex ESL from
  **USC code base + 0** (draw01: our zero words read as no-ops up to the
  unmapped page at +0x4000 -> fault 0x2c00004000, requester 0x11,
  recovered).
- ESL at code+0 = bare stop: TA times out (no fault). ESL = LoadShader of a
  store probe: **the TA completes, the fragment job completes, and 32
  vertex threads run** (sr80 = 0..31, one SIMD group for 3 vertices).
- Apple's passthrough_vertex/clearvertex (ds-g10p corpus): inputs loaded
  with opcode 0x05 (base byte 0xc0, immediate offsets), outputs written by a
  4-byte op `{0x0101 | (2 * reg) << 10 [| 0x80 last], 0x8040 | slot}`;
  passthrough emits slot 3 = r3 (w = 1.0), slot 0..2 = r2, r1, r0, then stop.
- With those output ops and per-vertex x/y from tables (draw03 a/b, pixel
  and NDC coordinates) the TA still bins **nothing** (region headers and PB
  unchanged). Missing: PPP state (output selects / vertex size, ISP
  object type, viewport), the VDM_STATE token (VS output size, cam size).
- Note: the USC caches code across jobs. The post-render compute (its ESL
  also at code+0) ran the stale vertex kernel -> word 0xeeeeeeee.
- draw04a/b: one full Rogue-order PPP block (header 0x023f0807: ispctl,
  ISPA/B front, viewport 32/32/32/32/0/1, wclamp 0x1e3ce508, outsel
  vtxsize 4, varyings 0, ppp_ctrl 0x4a0, terminate) with NDC positions,
  with and without the viewport: TA + fragment complete, VS runs, still
  nothing binned. Next suspect: VDM_STATE (VS output size) / output op.
- draw05..07 (2026-12-05): **VDM_STATE honoured**: 4 words `{0x4800c040,
  2, (ESL VA & ~0x3f) | low6, VS output count}` moves the vertex ESL to the
  given address (code+0 = stop is no longer used). **Vertex ID is preloaded
  in r5** (r5-indexed probe: exactly 3 invocations 0, 1, 2; sr80 = 0 in all).
- Apple's render-context PPP defaults (initWithCommandBuffer 0x209d4ebd0):
  region clip + viewport block hdr 0xc00 {clip (w-1)>>5, (h-1)>>5; a0 w/2,
  m0 w/2, a1 h/2, m1 -h/2, a2 0, m2 1.0}; ISP block hdr 0x1f {ISPCTL
  0x40000, ISPA 0x2e0f00, ISPB 0x0e000000, back = front}; DBSC hdr 0x20 {0};
  hdr 0x210000 {WCLAMP 0x1e3ce508, PPP_CTRL 0x4a0}; OUTSEL hdr 0x20000
  with word 0 (OUTSEL = 0; superseded by the 2026-12-05 section below:
  the pipeline's 0x210000 at +0x1c8 is NOT an OUTSEL value).
- With all of that in one Rogue-order block, z 0.5, PPP_CTRL 0x4a0 or 0,
  VS output count 4/8/16: VS runs, TA + fragment complete, **still nothing
  binned**.
- draw07g: PPP address unmapped -> fault VA 0x808000000 requester 0x02, TA
  times out (recovered): **the PPP block is fetched**.
- Open (mostly answered in the 2026-12-05 section below): vertex output
  op semantics / position slot layout, VsStateToken word1/word2 fields,
  OUTSEL vtxsize units, whether G10 PPP words after the ISP block still
  follow Rogue's order.

## Vertex output and binning (offline RE, 2026-12-05)

Offline analysis of AGXMetalA11 (`~/a11-fw/dsc/agx/all.dis`; VA→file
`va - 0x209d3e000` for `__TEXT`) plus Apple's precompiled driver shaders
(`ds-g10p/*.g10p-o`, corpus, not redistributable). No Apple bytes were
executed or committed. Evidence tags:

- **[device]** ran on the A11 (this tree's logs under `gpu-probes/`);
- **[static]** read out of the disassembly (addresses cited);
- **[corpus]** read from Apple's shader objects, never executed;
- **[hypothesis]** inference, unverified.

Rogue field names refer to `rogue_vdm.xml` / `rogue_ppp.xml` (MIT,
Imagination; fetched, not committed; same format as Mesa's).

### 1a. The vertex output instruction (`st_var`)

One 4-byte instruction per output slot; there is no "position" opcode.
Apple's shaders (A11 USC):

```
0x32 0119 4380   st_var r3, slot 3      ; passthrough_vertex
0x36 0111 4080   st_var r2, slot 0
0x3a 0109 4180   st_var r1, slot 1
0x3e 0181 8042   st_var r0, slot 2, last-output flag
```

Byte layout (little-endian halfwords), and the 4-byte op the USC decodes:

| bits | meaning |
|---|---|
| 0 | 1 (all output ops) |
| 1–4 | 0 |
| 5 | 0 (all corpus samples) |
| 6 | 0x40 — set only on `clearvertex`'s single output op (0x0141) |
| 7 | 0x80 — set on the shader's last output op (0x0181): passthrough's 4th, tile_dispatch's 5th |
| 8 | 1 (opcode bit) |
| 9 | 0 |
| 10–15 | 2×reg (dreg16 dest, same as `iadd`) |
| 16–20 | slot (0–4 observed; slot index, not mask) |
| 21 | 0 |
| 22 | 0x40 — set on every passthrough/tile_dispatch output, **clear** on clearvertex's |
| 23–30 | 0 |
| 31 | 1 |

[corpus] Layout; the flag meanings are **[hypothesis]**: bit 7 = "last
output in program", bit 6 = "only/last output of a single-output shader",
bit 22 (second halfword) = "position-bearing output". AGX2 opcode ids in
the local encoding table are 8172 (plain), 8168 (bit 7), 8166 (bit 6);
no libLLVM names exist, so the instruction was named `st_var` locally.
Added to `tools/g10p_isa/G10P.xml` 2026-12-05 with these tags.

Apple's position convention [corpus + device]: position = slots 0–3 =
x, y, z, w, emitted from `r0..r3` with **w = 1.0f** moved in via the
`mov32` (`52 … 80 3f` = 1.0f). `passthrough_vertex` emits slot 3 = w
first, then slots 0,1,2; `tile_dispatch_vertex_point` emits 4,2,3,0,1.
Slot index — not emission order — selects the output slot (passthrough emits
3,0,1,2; tile_dispatch emits 4,2,3,0,1; both run). That the hardware does not
care about order is [hypothesis] from the two orders coexisting in the corpus.
Our `--vs0 3` test shader does the same and the vertex stage runs
[device] (draw05/06: VS executes, vertex id preloaded in r5).

Relation to the compute terminator: our compute kernels end with
`{0x0141, 0x8000}` + `stop`. That is exactly `st_var` with the bit-6 flag
(single output), slot 0, source r0 — i.e. the same instruction, not a
special "shader end" encoding. For a real vertex shader that wants its
outputs consumed by the TA, each output must be an `st_var`; a lone
`0141 8000` writes slot 0 only.

### 1b. VsStateToken, fully decoded

Ctor `VDMEncoderGen2<ESLEncoder, VsStateConfig>::VsStateToken::VsStateToken`
`0x209d616f8` (args: `ESLEncoder* x1, const VsStateConfig* x2`, then
`w3` = arg_a (bool), `w4` = arg_b (uint; bits 0:1 = Rogue `flatshade_control`:
0 = VERTEX_0, 1 = VERTEX_1, 2 = VERTEX_2 — the only values the ESL state
precomputes); the trailing `bool` in the mangled name is unused by the body).

Output token = 4 × u32 (16 bytes):

**word0** `0x48000000 | cam_size | (arg_a ? 0 : 0x8040) | (arg_b & 3) << 1`

- `cam_size` = f(cfg+0xc = VS output count, a byte), in the Rogue
  `VDM_STATE0.cam_size` field (bits 7:14): `<9 → 0x80`, `<0x19 → 0x40`,
  `<0x21 → 0x30`, `<0x41 → 0x20`, `<0x81 → 0x10`, else `0x08`.
  [static] (0x209d616f8..0x209d61768)
- `0x8040` = bit 15 (0x8000, G10-specific, meaning unknown) + bit 6
  (0x40 = Rogue `uvs_scratch_size_select = ONE`). Emitted unless `arg_a`.
- `(arg_b & 3) << 1` = Rogue `flatshade_control` (bits 1:2): 0 =
  VERTEX_0 [Rogue `FLATSHADE` enum].
- bits 29:31 = 010 → VDM_STATE_UPDATE block type. `vs_data_addr_present`
  (bit 27) is set.

**word1** `t = max(cfg+0x0, enc+0x54) + 0x1f`:

```
v  = (t >> 5) == 8 ? 0 : (t >> 4) & 0xe
w  = (t < 0x20) ? 2 : v
w |= ((enc+0x58 as byte << 1) + 0xe) & 0x1f0   // == ((b+7) << 4) & 0x1f0
w |= ((enc+0x00 as byte << 7) + 0x180) & 0xe00 // == ((b+3) << 9) & 0xe00
```

No Rogue equivalent; a size/count word for the USC vertex data
([hypothesis]: bytes of varying/register state). For the corpus shaders
(t < 0x20, zeroed encoder bytes) word1 = **2** — this matches what the
device accepted [device, draw05+].
[static: ctor 0x209d6176c..0x209d617d0]

**word2** upper 26 bits = `ESL VA >> 6` (patched at emit time, see below);
low 6 bits = varying/config bits computed here:

```
diff = (enc+0x10) - (enc+0x08)                  (u32)
v = (diff & 0x1fffff00) == 0 ? (diff >> 6) & 3 : 0   // bits 0:1
n = max(byte enc+0x50, byte enc+0x24); n = n ? 2*n - 1 : 0
q = (n + const1) / const1                        // const1 = [0x2138ba1c8] = 0x10
w2 |= (q == const2) ? 0 : (q << 2) & 0xf         // const2 = [0x2138ba1cc] = 0x10
```

[static: 0x209d617d4..0x209d6183c; constant loads at 0x209d61804/0x209d61820]

**word3** = `byte(cfg+0xc)` — the VS output count (Rogue `VDM_STATE4`-ish).
[static: 0x209d6183c]

**arg_a** (w3): if non-zero, 0x8040 is cleared. Meaning unknown.
**arg_b** (w4): 2-bit `flatshade_control` (0/1/2 are the Rogue
VERTEX_0/1/2 values; the ESL state precomputes all three).

**Where each input comes from.** `cfg` = `VsStateConfig` built by
`VsStateConfigGen1` (`0x209d61410`) from the two flatbuffers in the
compiled shader object's `__GPU_METADATA,__vertex` /
`__GPU_LD_MD,__vertex` sections:

- cfg+0x0  = root field 1 (`vtable +0x06`) — a register/count field used
  for word1's `t`;
- cfg+0x4  = root field 14 (`+0x20`) — unused by the token;
- cfg+0x8  = root field 16 (`+0x24`, bool; else field 17 `+0x26`) — byte;
- cfg+0xc  = second-root field 1 → field 3 (`+0x0a`) — **output count**;
- cfg+0x10 = second-root field 1 → field 5 (`+0x0e`) — upper varying bound
  (byte offset); cfg+0x8 = lower bound
- cfg+0x14 = second-root field 1 → field 2 (`+0x08`, bool), ORed into bit 0;
  unused by the token.

`enc` = `G1010::ESLEncoder` fields (enc+0x00/0x08/0x10/0x24/0x50/0x54/
0x58): per-vertex-program encoder counters; the individual field meanings
are not recoverable from the binary alone [static, semantics = hypothesis].

**Emit path** (`emitVertexProgramVariantAndArguments`, `0x209d51dec`):
the ESL state precomputes **6 tokens** (arg_a × arg_b, index
`2*flatshade + arg_a`) into `VertexProgramVariantESLState+0x56c..0x5cb`
(ctor `0x209e3e640`; six calls at `0x209e3edc0`–`0x209e3eee0` with
(w3,w4) = (0,0),(1,0),(0,1),(1,1),(0,2),(1,2), stored at +0x56c, +0x57c,
+0x58c, +0x59c, +0x5ac, +0x5bc). At draw time the emitter reads 16 bytes
from the argument table (`x2`, at `+0x784 + 16*idx`; the copy from the
ESL state happens somewhere upstream, not traced) and writes them to the
command buffer; `idx = (h << 1) | (j & 1)` (j/h = the `unsigned`/
`unsigned char` trailing args; `bfi w8, w24, #1, #31`). It then rewrites
**word2's upper 26 bits** with `ESL_va & ~0x3f`, keeping word2's low 6
bits:

```
x10 = ESL_va & ~0x3f ; bfxil x10, token_word2, #0, #6 ; word2' = x10
```

(`0x209d51e24`–`0x209d51e30`). The source address is read from the
variant at `[variant + 0x28]`, or `[variant + 0x68]` when bit 2 of the
caller's argument word is set while bit 1 is clear (`x10 = argword;
x10 = (argword>>1)&2 if !(argword&2) else 0; [variant + x10 + 0x28]`),
and that slot is bumped by 16 afterwards. If the 5th arg (w5) is set, one extra word —
`[variant+0x888]` — is appended after the 4 token words (`0x209d51e38`).
[static]

**Position-only VS (4 outputs), the case we care about**
[static formulas; values device-consistent]:

| shader | w0 | w1 | w3 |
|---|---|---|---|
| passthrough_vertex (4 outputs) | `0x4800c040` | 2 | 4 |
| clearvertex (1 output) | `0x4800c040` | 2 | 1 |
| tile_dispatch (5 outputs) | `0x4800c040` | 2 | 5 |

All three corpus shaders have cam_size field 0x80 (outputs < 9) and, if
the encoder bytes are zero (typical for these tiny shaders), word1 = 2.
word2 = `(ESL & ~0x3f) | low6` where `low6` is Apple's varying/count
packing — on device, `low6 = 0` works (VS runs, draw completes)
[device, draws 05–07]; the exact meaning of low6 is unverified. The
4 token words for the device stream are emitted with words
`{w0, w1, (ESL & ~0x3f) | low6, out_count}`.

### 1c. The OUTSEL / varying PPP words Apple emits

`encodeAndEmitRenderState` (`0x209d453fc`) fills a staging struct at
`ctx+0x50d8`; each staging group maps to one emitted block. Relevant
fields and their origins:

| staging | bytes | init value (initWithCommandBuffer `0x209d4ec30`‑`0x209d4eca8`) | emitted by |
|---|---|---|---|
| ctx+0x50ec | 36 | `{0xc00, clip, clip, a0, m0, a1, m1, a2, m2}` (9 words) | dirty bit 0x2f |
| ctx+0x5110 | 8 | `{0x20, 0}` | dirty bit 0x31 |
| ctx+0x5118 | 4 | `0x210000` (presence bitmap) | dirty bit 0x30, word0 |
| ctx+0x511c | 4 | `0x1e3ce508` (WCLAMP) | read from pipeline (+0x1cc) at emit |
| ctx+0x5120 | 4 | `0x4a0` (PPP_CTRL) | dirty bit 0x30, word2 |
| ctx+0x5154 | 8 | `{0x20000, 0x0}` | dirty bit 0x2 |

Findings:

- **OUTSEL is always 0.** The staging pair at `ctx+0x5154` holds
  `{presence 0x20000, OUTSEL=0x00000000}`; nothing ever writes it after
  context init (grep over the whole binary for `#0x5154]` / `#0x5158]`
  shows only the init and the block copy). The 2-word block
  `{0x20000, 0}` is emitted under dirty bit 0x2 (`0x209d46aa4`). The
  `pipeline+0x1c8 = 0x210000` constant (written by
  `[AGXA11FamilyRenderPipeline .cxx_construct]` at `0x209d5380c`) is
  **not** OUTSEL: only its bit 16 is read, to set/clear bit 16 of the
  bitmap staged at `ctx+0x5118` (see below). No code anywhere computes a
  `vtxsize` from the vertex variant, so **the TA cannot be getting the
  vertex size from OUTSEL** — it must come from the VDM token (word3,
  output count) or not at all. [static]
- **WCLAMP + PPP_CTRL block** (dirty bit 0x30, `0x209d46c88`): emits
  `{presence = ctx+0x5118 patched by pipeline+0x1c8 bit 16, WCLAMP =
  pipeline+0x1cc, PPP_CTRL = staging ctx+0x5120 patched by pipeline+0x1d0
  bits 5 and 17}`. Staging default `0x210000` = `wclamp | ppp_ctrl`
  presence; the pipeline bit only toggles `pres_wclamp`. WCLAMP default
  `0x1e3ce508`, PPP_CTRL default `0x4a0` (wclampen + flatshade_vtx
  bits 7:8 = 01b + clip_mode bit10) are both from `.cxx_construct`
  (`0x209d537f4`..`0x209d5380c`). [static]
- **No varying words are emitted.** Nowhere is a block emitted with
  presence bits 18/19/20 (`0x40000`/`0x80000`/`0x100000`); the only
  2-word blocks are `{0x20000, 0}` (OUTSEL) and `{0x20, 0}` (DBSC).
  For a position-only pipeline that is presumably intentional; where the
  varying table enters for pipelines *with* varyings is a separate path
  (`ProgramVaryingTable::updateVaryingTable`, `0x209e43e3c`) that we did
  not trace. [static; the "no varying words today" part is device-consistent]
- Our test stream instead sends
  `outsel=0x04000000` (vtxsize=4) plus varying presence bits 18–20 with
  zero words — i.e. it declares 32 bytes of varyings that don't exist and
  sets a nonzero vtxsize the TA never sees from Apple. Both are candidate
  causes of "runs but never bins" (see NEXT-TESTS.md).
- The block our test sends is a **single combined** Rogue-order block;
  Apple never combines presence groups — it emits one block per group
  (see 1d). Whether G10's parser accepts combined presence is untested.

Render-state +0x80 (i.e. staging word staging+0x80 = ctx+0x5158, the
OUTSEL word itself): always 0. If the question meant render-state struct
offset 0x80 from its base — there is no such field; the staging base is
`ctx+0x50d8` and the OUTSEL staging lives at +0x7c.

### 1d. Every PPP_STATE_UPDATE the G10 emits (in emission order)

All blocks are copied to the command buffer via the `ctx+0x28` cursor;
framing = `{(count << 8) | (addr >> 32), addr & 0xffffffff}` (`ror` +
`bfi #8, #26` at each site). The payload of every block **starts with a
Rogue STATE_HEADER presence bitmap**; each presence bit selects the
following state word(s), in Rogue order. Apple splits state into six
blocks; `encodeAndEmitRenderState` emits them in this order:

| # | dirty bit | site | words | payload |
|---|-----------|------|-------|---------|
| 1 | (uncond.) | `0x209d46984` | 5 | Fragment program block (1e) |
| 2 | `0x2` | `0x209d46aa4` | 2 | `{0x20000, OUTSEL=0x0}` |
| 3 | `0x2c` | `0x209d46ae0` | 6 | `{0x1f, ISPCTL, ISPA_f, ISPB_f, ISPA_b, ISPB_b}` — staged at ctx+0x5124; ISPCTL=0x40000 (`bpres`), ISPA=0x2e0f00, ISPB=0x0e000000 (`ISPA 0x209ebd7c8/d70`), back face = front face; ISPA/ISPB get `w9 = (w10|w15)&…` field merges from pipeline bytes [ctx+0x5188+0x1c8..] — see note |
| 4 | `0x2f` | `0x209d46c3c` | 9 | `{0xc00, clip0, clip1, a0, m0, a1, m1, a2, m2}` (region clip + viewport; floats) |
| 5 | `0x30` | `0x209d46c88` | 3 | `{presence=0x210000*, WCLAMP, PPP_CTRL}` |

Staging word `ctx+0x5120` is not constant after init:
`-[AGXA11FamilyRenderContext setFrontFacingWinding:]` (`0x209e51880`)
rewrites it (clears PPP_CTRL bits 0:1 and bit 17, sets bit 16 from the
argument bit, keeps `ctx+0x51e0`'s low 2 bits as cullmode) and copies the
`ctx+0x515c/0x5164` words (OR'd with `0x0e000000` at init) into
`ctx+0x5130/0x5138` (the second ISP ISPA/ISPB slot). So the ISP state is
two front/back variants and the winding setter picks which pair is
active. This does not affect the presence bitmap, which stays 0x210000.
| 6 | `0x31` | `0x209d46d1c` | 2 | `{0x20, 0}` (DBSC) |

\* presence bit 16 (`pres_wclamp`) is OR'd/cleared from `pipeline+0x1c8`.

The same 5-word fragment block (0x209d9be04 in `BlitDispatchContext::
encodeTACommonDrawState`; 0x209e6b7c0 in `RenderTileDispatchContext::
dispatchThreads`) and the same 9-word clip+viewport block
(`0x209e6b914`) appear in the blit and tile-dispatch paths — this is the
common G10 PPP block format, not render-specific.

Framing proof points: block header values `0x200` (2w), `0x300` (3w),
`0x500` (5w), `0x600` (6w), `0x900` (9w) — all `count << 8`; address
upper bits OR'd in at bits 0:7. [static: each `ror x8, xN, #0x20` /
`bfi x8, xN, #8, #26` pair at the sites above]

**Framing block format vs. our test.** Our test stream instead sends ONE
Rogue-order block with a merged presence bitmap (`0x023f0c3f`: ispctl|fa|
fb|ba|bb|fclip|fvp|wclamp|outsel|varying0-2|ppp_ctrl|terminate) and all
state words inline, plus OUTSEL = `0x04000000`. Apple's format would send:
block 2 `{0x20000, 0}`, block 3 `{0x1f, 0x40000, 0x2e0f00, 0x0e000000,
0x2e0f00, 0x0e000000}`, block 4 `{0xc00, 1, 1, 32.0, 32.0, 32.0, -32.0,
0.0, 1.0}`, block 5 `{0x210000, 0x1e3ce508, 0x4a0}`, block 6 `{0x20, 0}`,
plus the fragment block. `tools/g10p_vdm.py apple` prints exactly this.

**The `terminate` block** is emitted separately (not part of the above):
`{0x02000000, 0x00040001, 0}` — presence bit 25 (`pres_terminate`) +
`STATE_TERMINATE0` (0x00040001) + `STATE_TERMINATE1` (0) — followed by
STREAM_TERMINATE (`0xc0000000`). Our test stream already does this
correctly (as does the A10 bring-up).

### 1e. The fragment program block (5 words)

Built at `0x209d46984` (and the two sibling sites). Payload from
`FragmentProgramVariant`:

- word0 = `[variant+0x79c]` — a **presence bitmap** (unknown value; lives
  in the variant, set from the compiled fragment program) [static]
- words1–2 = `[variant+0x7a0]` (64-bit) — d0; the **second** 64-bit half
  (words 2,3) is patched at emit time: a 64-bit little-endian VA whose
  bits 0–5 and 32–33 come from the template and whose remaining 56 bits
  are spliced from a runtime pointer:
  `va = (argtbl[0] & 2) ? [variant+0x68] : [variant+0x28]` advanced by 16;
  mask `0x000000030000003f` (`0x209ebd990`) [static: 0x209d469e4-0x209d469fc]
- word4 = `[variant+0x7ac]` — unpatched template word.

The mask (`0x000000030000003f`) and the 16-byte bump both match the VDM
token's ESL-VA patch exactly, so this is a code/state pointer — almost
certainly the G10 replacement for Rogue's `pres_pds_state_ptr0..3`
(presence bits 6–9; i.e. 0x3c0) or, given the mask, a single 56-bit
USC/PDS code address plus context. **Hypothesis:** presence = 0x3c0 and
words1/2/4 are {pds_code_va_lo?, va_hi?, ...} — but the value of word0 is
not recoverable without the fragment variant object, and inventing it
would be fabrication. Treat the fragment block as:
`{presence?, w1, addr_lo, addr_hi, w4}` with `addr = mask(template)`.
[static; semantic interpretation hypothesis]

What matters for the VS/binning question: the fragment block's presence
word cannot be bypassed by omitting it — Apple emits it unconditionally.
If our test stream lacks it, the fragment side of the draw is unconfigured;
that may be why binning (which feeds the fragment stage) produces nothing.
Adding a plausible fragment block is test G in NEXT-TESTS.md.

## Device round draw08–draw10 (2026-12-05, second session): handback tests, still no binning

16 runs on one boot (`gpu-probes/draw08a..e`, `draw09a..h`, `draw10a..c`),
no hang, no reboot, 30.8–33.3 °C. Baseline = `--frag-regs --frag-bufs 16
--bg-eot --progs --geom --r16-mtile --post-compute --vs0 3 --vdm-state
0x4800c040,2,4 --draw 3`. New g10p-ta.py options: `--ppp apple` (Apple's
split blocks, one PPP_STATE_UPDATE each, terminate block after the draw),
`--ppp …,vary=0`, `--topo`, `--split-cnt`, `--r32 i=v`, `--frag-prog 1|2`
(+ `--frag-pres`, `--frag-hdr`), `--frag-blk`.

| run | change | result |
|---|---|---|
| 08a/b | T1 Apple split blocks, NDC and pixel positions | VS runs (0 1 2), no binning |
| 08c | T2 combined block, OUTSEL=0 | no binning |
| 08d/e | T4 OUTSEL=0, no varying words, NDC/pixel | no binning |
| 09a | `--draw 0` | VS not run; **PM still maps 2×20 pages** |
| 09b | `--draw 1` (tri list) | VS not run: the VDM shades only complete primitives |
| 09c | line list (topology 1, split 0x100) | VS runs (0 1), no binning |
| 09d | point list (topology 0, split 0x200) | no binning |
| 09e | full-screen triangle (-1,-1)(3,-1)(-1,3) | no binning |
| 09f | PPP_CTRL state word 0 (no clip, no wclamp) | no binning |
| 09g | TE_MTILE1/2 = 1,2,3 (one tile per macrotile) | region headers gain **0x10** on every tile (0x30/0x70/0xb0); fragment job -110, recovered |
| 09h | regs32[2] (0x10120) = 0x2f6 (all Rogue cull-disable bits) | no binning |
| 10a | fragment block `{0xc0, 2, ESL\|8, ESL>>32, 0}`, stop ESL | no binning |
| 10b/c | same with a store-probe ESL, presence 0xc0 / 0x3c0 | no binning, probe never runs |
| 11a–d | R32 slots 1–3 (0x10130/0x10120/0x10128) permuted, and 0x3f003f in all three | no binning: PPP_SCREEN is not simply misplaced among them |

Findings:

- **The parameter-buffer pages hold only PM page tables.** After a draw the
  PM catalogue page (0xfb) points at two directories (0xfa, 0xe4), each
  pointing at a table of 20 data pages; every data page stays zero.
  09a shows the same allocation with no vertices, so it is eager setup at
  TA start, not evidence of vertex or control-stream writes. Nothing
  reaches the VCE/TE output: primitives are culled or arrive degenerate
  before the tiler.
- **Region header bit 0x10 is a macrotile flag**, not "tile has
  primitives": with one tile per macrotile it appears on every tile. The
  A10 TE_MTILE values (4,8,12) put the whole 2×2 render in macrotile 0,
  which is self-consistent. Keep them.
- **The vertex LoadShader word is the compute one** (static): the
  render-stage `ProgramVariantESLState<…ArgumentTable,6>` ctor builds it at
  `0x209e137b8..0x209e13804` with the same formula as compute
  (`0x1000f | chunks<<4 | (state+0x348>>6)<<36 | addr>>6<<38`).
  `emitUscStateLoad<LdShdrTransformNone>` (`0x209debe64`) only copies the
  compiler's ESL template and patches addresses. The optional `0x58` ESL
  word (`finish()` `0x209deb618`) comes from a generic reply field, not
  from vertex outputs. Our `0x1002f` launch matches.
- **The fragment program block**, decoded from the emit at `0x209d46984`
  and `BlitFragmentProgramVariant` (`0x209e0ac68..0x209e0ac80`, which stores
  `0xc0`, a header, `chunks<<2|x` and a zero quad): most likely
  `{0xc0 (= Rogue pds_state_ptr0|ptr1), hdr (low 15 bits 2, as bg/EOT),
  (ESL & ~0x3f) | chunks<<2, ESL>>32 (bits 32–33 template), 0}`, the same
  `{2, ESL|4·chunks}` pair as the background/EOT programs. Emitting it
  changes nothing while no primitive reaches the tiler. [static + device]
- Apple's `passthrough_vertex` (corpus 02) is load, load, load, mov 1.0,
  wait, four `st_var` (r3→3, r2→0, r1→1, r0→2 last), stop. Our `--vs0 3`
  matches it instruction for instruction except the loads' address source.

Still open (ranked):

1. Whether the VS outputs reach the PPP at all. The positions could arrive
   as zeros (degenerate → culled) if the output store targets the wrong
   buffer, needs a register or flag we do not set, or the TA reads them
   from a UVS region the VDM/TA registers do not configure. Next: RE the
   kext's real geometry-job register values (regs32/regs64 from a Metal
   draw, not the A10 terminate-only self-test), especially 0x10120/0x10130
   and anything sized by the VS output count.
2. 0x10120..0x10130 are only *assumed* to be PPP_CTRL/PPP_SCREEN/
   MULTISAMPLECTL (A10 0xc78..0xc98 moved). If PPP_SCREEN is elsewhere and
   zero, everything is off-screen culled.
3. `drawPrimitives` also calls `encodeISPPrimitiveType` and
   `encodeDirectDrawParameters` (not yet decoded).

## Binning differential: A10 triangle vs A11 (offline, 2026-12-05)

The A11 TA accepts the geometry job and the vertex shader runs once per
vertex, but nothing reaches the tiler (region headers stay empty; draw08–
draw11). This section puts the A10's hardware-proven triangle beside the
A11 kext's own StartTA fill (kext `0x44704`) and the A11 firmware's register
writes (`fw.dis` `0xe10e`), one register at a time. It is the offline half of
the handback; the device half is `device/NEXT-TESTS.md`.

Labels: **proven** = the value and its RGX address are read from Apple's code
and agree with ours; **static** = address/derivation only; **hypothesis** =
inference; **unknown** = not recoverable offline.

Sources (addresses only, no Apple bytes):
- A10: `~/gpu/tools/a10/kernel/bringup-driver-with-selftests.patch`
  1476–1497 (`pvr_apple_geom_job_init`), 1904–1960 (`ta_job_init` /
  `ta_job_triangle`), 2637–2665 (structs).
- A11 kext: `g10p_exec.asm` `0x44704` (TA fill), `0x43f60` (render-target
  math), `0x5f5d0` (TA object ← render target), `0x3f4c0` (TA object reset),
  `0x23dc0..0x23e60` (render-target vtable fields).
- A11 firmware: `fw.dis` `0xe10e` (StartTA writes, base `[0x8e128]`).

### (a) R32: eight words, all Apple-exact

The A11 StartTA array is **not** in the A10 struct's order: the firmware
writes `R32[0..7]` to `0x14c88, 0x10130, 0x10120, 0x10128, 0x14c78,
0x14c68, 0x14c70, 0x14c80`. Our eight values are the A10 self-test's eight
values, placed so each lands on the register the A11 firmware writes; the
A11 kext computes the same values for a 64×64/1-sample target at `0x43f60`
(`screen_pixel_max` = `0x3f003f`, `te_screen` = `0x1001`, `te_mtile1/2` =
`0x10100c`, `mtile_stride` = 16), and its two constants (`0x20000`, `0x88`)
come from the rodata qword at `0xfffffffffe9f0330` (kext `0x44770`).

| A10 field (RGX) | A10 self-test | A11 R32 → RGX | ours | Apple's A11 source | verdict |
|---|---|---|---|---|---|
| te_psg (0xc28) | 0x20000 | R32[0] → 0x14c88 | 0x20000 | rodata `0xfffffffffe9f0330` | proven |
| r_c78 (0xc78) | 0x88 | R32[1] → 0x10130 | 0x88 | rodata `0xfffffffffe9f0330` | proven |
| ppp_ctrl (0xc88) | 2 | R32[2] → 0x10120 | 2 | `2 \| byte[+0xcd2]<<3 \| byte[+0xcd8] \| (0x800 if +0x770/4 set)` (kext `0x4477c..0x447bc`) | proven for this descriptor: both bytes and both words are 0 |
| screen_pixel_max (0xc98) | 0x3f003f | R32[3] → 0x10128 | 0x3f003f | RT+0x100, computed at `0x43f60` | proven |
| te_screen (0xc18) | 0x1001 | R32[4] → 0x14c78 | 0x1001 | RT+0x104, `0x43f60` | proven |
| te_mtile1 (0xc08) | 0x10100c | R32[5] → 0x14c68 | 0x10100c | RT+0x108, `0x43f60` | proven |
| te_mtile2 (0xc10) | 0x10100c | R32[6] → 0x14c70 | 0x10100c | RT+0x10c, `0x43f60` | proven |
| mtile_stride (0xc20) | 16 | R32[7] → 0x14c80 | 16 | RT+0x110, `0x43f60` | proven |

`0x43f60` derives TE_MTILE from `(n<<18)|(n<<10)|(3n)` with n = tile count
(4 for 64×64/32×32) using the shift pair at rodata `0xfffffffffe9f0310`
(`(10,18)`) and `0xfffffffffe9f0318` (`(18,10)`). For this target it is
exactly `0x10100c`, so R32[3..7] are not merely copied from the A10: they are
what Apple's own A11 code computes. **The whole R32 side is ruled out as the
reason primitives do not bin.**

### (b) R64: eleven slots, six settled, five open

A10 has 28 `regs64` words; A11 has 11 plus the per-unit entries. Four slots
are proven, two are zero by construction, and five still have open
provenance. The kext TA fill (`0x44704`) reads them from the TA object (x2),
which is itself filled from the render target by `0x5f5d0` and reset by
`0x3f4c0`.

| A10 field (RGX) | A10 init / triangle | A11 R64 → RGX | ours (baseline) | Apple's A11 source | verdict |
|---|---|---|---|---|---|
| pds_ctrl (0xc90) | 0x640 / 0x1e3ce508 | R64[1] → 0x14820 | 0x1e3ce5081e3ce508 | constant `0x1e3ce5081e3ce508` (kext `0x44720..0x44730`) | proven |
| rgn_header (0xc38) | rt+RGN | R64[2] → 0x14c98 | base+RGN | object+0xcf0 = RT region-header dev addr (kext `0x5f604`) | proven |
| tail_ptrs (0xc40) | rt+TPC | R64[3] → 0x14ca0 | base+TAIL | object+0xce0 (kext `0x5f634`) | proven |
| teaa (0xc00) | 0 | R64[0] → 0x10140 | 0 | 0 / 0x100 / 0x200 by object byte 0x850 (kext `0x44704..0x4471c`); 2 → 0 | proven **if** the descriptor halfword at `[x1+0x11]` is 2 (kext `0x5f598`); otherwise ours is wrong |
| multi_sample_ctl (0xc80) | 0x88 | R64[4] → 0x10148, R64[5] → 0x10138 | 0xa000 / 0x88 (`--geom`) | RT+0xf0..+0xff: +0xf0/+0xf4 from vtable calls at `0x23e0c`/`0x23e2c`, +0xf8 from `0x23e4c` **but zeroed by `0x43f60` at `0x44068`** | **unknown**: which writer wins at draw time, and which u32 is tile mode vs sample positions, is not established |
| ctx_state_base[0] (0x428) | 0x0003000524001002 / 0x10014e240 | none | — | absent | n/a |
| ctx_state_base[1] (0xcc0) | 0x900 / 0x10014e040 | none | — | absent | n/a |
| store task (0x438/0x440/0x448) | 3 words | none | — | absent | n/a |
| resume task (0x450/0x458/0x460) | 3 words | none | — | absent | n/a |
| vdm_ctx_state (0x470) | 0x640 | none | — | absent | n/a |
| vdm_call_stack (0x418) | 0 / 0 | R64[9] → 0x14c30 | base+CSTACK | object+0xc08; the TA-object reset writes 0 at `0x3f4c0`, and no writer of +0xc08 in the TA object was found | **mismatch candidate**: Apple's field is 0, ours is a 0x8c000-offset pointer |
| vdm_ctrl_stream_base (0x408) | rt+STREAM | R64[10] → 0x14c20 | base+STREAM | object+0xba8 & ~3 (kext `0x44760`) | likely proven (the source field is a dev addr) |
| pds_state (0xf058..) | 4 words | none | — | absent | n/a |
| cluster (0x11030) | 6 words | none | — | absent | n/a |
| (new) | — | R64[6] → 0x10110 | 0 (or ctx ptr with `--ctx-bufs`) | object+0xc48 qword (kext `0x44748`); reset leaves +0xc48..+0xc57 zero | likely proven at 0; `--ctx-bufs` puts a pointer where Apple has 0 |
| (new) | — | R64[7] → 0x10118 | 0 | object+0xc50 qword | likely proven at 0 |
| (new) | — | R64[8] → 0x14c38 | 1 | constant 1 (kext `0x44754`) | proven |

Why the reset argument holds: `0x3f4c0` stores `0` to +0xc08, `d1` (= 0,
`movi v1.16b,#0` at `0x3f378`) to +0xc4c, and 0 to +0xc70; the object is
allocated zeroed (`0x61aa0`, `0x12c8` bytes). So for a fresh TA object,
`R64[6]=0`, `R64[7]=0`, `R64[9]=0`. Our baseline already has 0 for [6]/[7]
but `base+CSTACK` for [9].

**What the A10 needed that the A11 StartTA does not have.** The store/resume
context tasks, 0x470, 0x428/0xcc0, the PDS state words and the cluster words
have no A11 slot at all. They are therefore not the blocker: the A11 firmware
either derives them or does not use them. That is a real simplification of
the differential, not an omission.

### (c) The per-unit entries (R64[11..13])

The kext fills one entry per GPU unit (3 on the A11, from `[device+0x374]`,
kext `0x447d0`): `entry = base + i*stride | size<<1 | 1`, where
`base = object+0xc98` (a qword from x2[0]), `stride = object+0xca0`
(x2[0x18]) and `size = object+0xca4` (x2[0x1c]) (kext `0x5fac8..0x5fad8`).
The firmware writes `R64[11+i]` to RGX `0x11850` after `0x11000 = i`.

Our script uses `base + 0x40000 + i*0x8000 | 1<<1 | 1` — i.e. it fixes the
stride at 0x8000 and the size field at 1 (2 bytes). **The A10 self-test left
its unit array zero**, so the size/stride have never been validated on
hardware. The kext's `base/stride/size` come from a structure we have not
traced to a store (x2 is the third argument of `0x5f5d0`, called
indirectly), so the real values are **unknown** offline. If the TA uses
`0x11850` as a per-unit buffer whose size bounds the primitive output, a
2-byte size is a strong candidate for "the vertex runs but nothing is
stored".

### (d) The stream and vertex-output path (recap, not re-derived)

The A10 stream (pvr-tri.c) is Rogue's: VDM_STATE `0x44002f80`, PDS_VS_CODE,
four outputs/sizes, PPP varying, PDS_STATE `0x20020001`, PDS_DMA_DATA/CODE,
VDM_STATE `0x48002f80`, PDS_VS_DATA, then PPP pds(6)/outsel(2)/isp(6)/
viewport(9)/ctrl(3)/dbsc(2)/stream_out(4), INDEX_LIST, terminate,
`0xc0000000`. The A11 replaces the PDS half with the ESL/`st_var` path: the
VDM token is `{0x4800c040, 2, ESL|low6, outcount}` and the VS ends in
`st_var` (`0x1901/0x8043`, `0x1101/0x8040`, `0x0901/0x8041`,
`0x0181/0x8042`). The full decode is in the section "Vertex output and
binning (offline RE, 2026-12-05)" above and in
`HANDBACK-2026-12-05-vertex.md`; it stands.

Two facts from that work matter here: Apple's `passthrough_vertex` (corpus
02) is our `--vs0 3` kernel instruction for instruction except the loads'
address source; and Apple's OUTSEL is 0 with no varying words for a
position-only draw, which `--ppp apple` already emits. The device round
draw08–draw11 tested that side (split blocks, OUTSEL 0, no varyings, point/
line topologies, full-screen triangle, PPP_CTRL 0, TE_MTILE 1–3, R32
permutations) with no binning, so the remaining differential is the register
side above, not the stream shape.

### (e) Ranked differential → the tests that can still change the outcome

1. **R64[9] = 0** (Apple: object+0xc08, reset to 0; ours: `base+CSTACK`).
   The VDM call-stack register is the only R64 slot where we knowingly pass
   a non-Apple value. Test `--r64 9=0`.
2. **R64[4]/[5] packing** (tile mode / sample positions). The A10 packs both
   into one 0x88; the A11 splits them and the kext's own RT setup zeroes
   +0xf8. Test the four plausible packings: `4=0xa000,5=0x88` (current),
   `4=0x2000,5=0` (32×32, no sample word), `4=0x88,5=0xa000` (swapped), and
   `4=0x2000,5=0x88`.
3. **Per-unit size** (R64[11..13]). Test `--unit-size 0x4000` (a 0x8000-byte
   unit) and `--unit-size 0x1000`, with `--unit-stride 0x8000` unchanged.
4. **R64[0]** (teaa / sample mode). Test `--r64 0=0x100` and `0=0x200`; if
   the descriptor byte 0x850 is not 2, Apple's value is one of these.
5. **R64[6]/[7]**: already 0 in the baseline; do not use `--ctx-bufs` in a
   binning run. No new test needed, but a `--r64 6=1,7=0` negative control
   shows the slot is live.
6. **R64[10]**: only if 1–5 fail; test `--r64 10=0` to see whether a zero
   stream base changes the TA's behaviour (it should fault or stop, which is
   itself informative).

What is *not* on this list, because it is already proven: all eight R32
words; R64[1], [2], [3], [8]; the region/tail/stream addresses; and the
stream/VS shape. If the ranked tests above all leave the region headers
empty, the next place to look is not a StartTA value but the VDM's
primitive-list pointer and the UVS/output-store address the `st_var`s write
to — i.e. the A11 equivalent of A10 PDS_VS_DATA/DOUTU — which is still open.

## Device round draw12 (2026-12-05, third session): the register differential, still no binning

All nine non-hanging tests from the differential ran on one boot. There were
no hangs and no faults, and the temperature held at 31.4 °C. Every run
completed the TA, the fragment job, and the post-render compute (0x22222222).
The VS ran for ids 0 1 2. The free-list stack changed by the usual 44 words,
which is the PM's eager mapping, not primitives. The baseline was
`... --ppp apple` (the command in NEXT-TESTS) plus:

| run | change | TA dump vs 12a | binned? |
|---|---|---|---|
| 12a | `--r64 9=0` (VDM call stack 0, Apple's value) | (reference) | no |
| 12b | `--r64 4=0x2000,5=0` | **mtile array layout changes** (entry step 0x28 → 0x50) | no |
| 12c | `--r64 4=0x88,5=0xa000` | same change as 12b | no |
| 12d | `--r64 4=0x2000,5=0x88` | same change as 12b | no |
| 12e | `--unit-size 0x4000` | identical | no |
| 12f | `--unit-size 0x1000` | identical | no |
| 12g | `--r64 0=0x100` | **region header layout changes** (some 0x60/0x6000 entries become 0x20/0xb000) | no |
| 12h | `--r64 0=0x200` | same kind of change as 12g | no |
| 12i | `--r64 6=1,7=0` | identical | no |

What this shows:

- **R64[4] (0x10148) and R64[0] (0x10140) are live TA inputs.** The tiler
  rewrites the macrotile array and the region headers according to them,
  so the TA's region and macrotile initialisation runs and reads our
  registers. The baseline values (0xa000, which matches fragment 0x10008,
  and 0) give the layout that the fragment job already consumes correctly.
- R64[9] = 0 (Apple's value), the per-unit size and R64[6]/[7] make no
  visible difference.
- **T6 (`--r64 10=0`) was skipped deliberately.** The stream base is
  already proven, because the VDM fetches the VS state and the six PPP
  blocks from it. A zero base would only add a fault and a hang risk.

Conclusion: the StartTA register side is now as close to Apple's as the
offline work can get it, and it is not the blocker. The tiler initialises
its outputs but never inserts a primitive. That moves the search to the
path between the VS and the TE: the vertex output store and the VCE (the
vertex heap stays zero), the TA job-record fields that are not registers
(flags that could disable rasterisation or binning), and a way to read
where the primitives die (counters). See the offline handover of the same
date.

## StartTA command, every field (offline, 2026-12-05)

The register side is proven (draw12); what we have never matched is the rest
of the firmware StartTA command (opcode 0x22, the 0x60-byte entry our kernel
writes at useq +0x00) and the two command-buffer blocks it points at
(cmd+0x474, cmd+0x56c), which our kernel leaves zero. This section decodes
every word of that entry, both blocks, and every RGX write the handler makes
outside the R32/R64 arrays.

Labels: **proven** = both sides read from Apple's code with addresses;
**static** = address/derivation only; **hypothesis** = inference;
**unknown** = not recoverable offline.

Sources (addresses only, no Apple bytes):
- firmware: `fw.dis` — the opcode dispatcher at `0xda40` (opcode = command
  word & 0x3f; table at `0xda62`, 44 entries), the StartTA handler at
  `0xe10e`, the block handler at `0x10db8`, FinalizeTA at `0xe468`, the
  generic event-wait at `0xdaba` (opcode 1), the scheduler wait at `0xdfb4`
  (opcode 0x1f).
- kext: `g10p_exec.asm` — the geometry submit at `0x443c8..0x446f4` (writes
  the useq entries; reached through a vtable, not a direct call), the
  register-array fill at `0x44704`, the command-object constructor at
  `~0x5dfe0..0x5e350`, the TA-object reset at `0x3f4c0`.
- rodata: `0xfffffffffe9f0320` = {0x3b4, 0x30, 0x474, 0x56c} — the four
  command offsets the useq entries point at.

### (a) The 0x60-byte StartTA entry (useq +0x00..+0x5f)

One row per 32-bit word. "Apple's value" is for a plain one-triangle draw
into a 64×64 1-sample target. `TA` = the kext TA object (our debugfs record
has no counterpart for most of these), `cmd` = the firmware command page.

| off | kext writes (kext addr) | firmware does (fw addr) | Apple plain draw | ours | verdict |
|---|---|---|---|---|---|
| +0x00 | `0x22` (0x44560) | dispatch on word & 0x3f (0xda52, table 0xda62) | 0x22 | 0x22 | same |
| +0x04 | `cmd+0x3b4` (0x44568; rodata 0x…0320[0]) | R32[0..7] → RGX (e112, e1a6..e228) | cmd+0x3b4 | cmd+0x3b4 | same (proven) |
| +0x08 | `cmd+0x30` (0x44568; rodata 0x…0320[1]) | R64[0..10] + units → RGX (e11e, e1c0..e2f6) | cmd+0x30 | cmd+0x30 | same (proven) |
| +0x0c | submit arg 4 (0x4456c) | saved (e160), then `*(u32*)word` → unit-state record +0x10 (e402..e404) | free list | free list | same value, source unproven (A10 w3 was the free list) |
| +0x10 | alloc(`TA+0xdb8`) (0x44454) | PM slot: +0xb8 skip check (e15c), +0xa0..+0xb4 → RGX 0x14440/0x14600/0x145f8 (e32a..e372), +0xc0 = 0 (e3d8) | PM slot | PM slot | same (proven by the RGX offsets) |
| +0x14 | alloc(`[ctx+0x10]+0x440` …) + 4 (0x44420, 0x444ec) | 20-byte record at `base + unit*20` (e140, e3ec..e404) | unit state + 4 | unit state + 4 | same |
| +0x18 | alloc(`ctx+0x90`) (0x44438) | record +0xc = channel (e3ee, e3fc) | channel | channel | same |
| +0x1c | `cmd+0xc` = `[x20+0xdf4]` (0x44574; ctor 0x5e1fc) | RGX 0x10208 = `(word << 8) \| (useq[+0x24] & 0x3f)` (e188..e194) | `[x20+0xdf4]`, unknown | 0 | **differs — candidate** |
| +0x20 | vtable `[TA+0x58]`+0x118 (0x44500) | not read by the 0x22 handler | unknown | 0 | unknown (inert?) |
| +0x24 | `[[TA+0x248]+4]` (0x44504) | `& 0x3f` → RGX 0x10208 low 6 bits (e17a, e18a) | unknown | 0 | **differs — candidate** |
| +0x28 | `TA+0xda8` (0x4450c) | arg to helper `0x177b4` with r0 = 1 (e198..e19c) | unknown | 0 | unknown |
| +0x2c | `byte[TA+0xcd0]` (0x44510) | if nonzero → early-out: PM slot +0xb8 = 1, r11 = 1, jump to the record write (e168..e16c, 0x1014e) | unknown (ctor leaves it 0) | 0 | same if 0 (skip flag) |
| +0x30 | `TA+0xdf0` (0x44514) | not read by the 0x22 handler | unknown | 0 | unknown (inert?) |
| +0x34 | `cmd[+0x558]` (0x44518) | not read by the 0x22 handler | `cmd[+0x558]` | 0 | same (both 0) |
| +0x38 | `([TA+0xe50] != 0)` (0x44544) | not read by the 0x22 handler | unknown | 0 | unknown (inert?) |
| +0x3c | `cmd+0x474` (0x44590; rodata 0x…0328[0]) | `*(u32*)ptr`; if != 0 → block path (e12c, e2f8..e300) | cmd+0x474 | cmd+0x474 | same |
| +0x40 | `cmd+0x56c` (0x44590; rodata 0x…0328[1]) | **never read** by the 0x22 handler | cmd+0x56c | cmd+0x56c | same, and likely inert |
| +0x44 | `byte[TA+0xcd3]` (0x44528) | not read by the 0x22 handler | unknown | 0 | unknown (inert?) |
| +0x48 | `(byte[TA+0x850] == 2)` (0x4452c) | not read by the 0x22 handler | 1 for a 1-sample target | 0 | **differs** (inert for StartTA) |
| +0x4c | `cmd[+0x560]` (0x44598) | not read by 0x22; reaches FinalizeTA (+0x24) | `cmd[+0x560]` | 0 | differs (unknown) |
| +0x50 | `cmd[+0x4]` u64 (0x4459c) | compared with `*(u64*)useq[+0x58]`; if seq ≥ cancel → useq[+0x2c] = 1 (e146..e15a) | seq | seq | same (proven) |
| +0x54 | (high half of the u64) | (same compare) | seq hi | seq hi | same |
| +0x58 | alloc5 result + 0x6c (0x4453c) | `*(u64*)ptr` = the cancel threshold (e146, e14c..e14e) | ctx+0x6c | ctx+0x6c (CTX_CANCEL) | same (proven; our CTX_CANCEL is 0x6c) |
| +0x5c | `byte[TA+0xcd9]` (0x44540) | not read by the 0x22 handler | unknown | 0 | unknown (inert?) |

The five words the handler never reads (+0x20, +0x30, +0x38, +0x44, +0x5c)
are carried into the wait/FinalizeTA entries or dropped; the kext fills them
from TA-object fields we have not traced. They cannot gate the TA through
the 0x22 handler itself.

### (b) The two blocks at cmd+0x474 and cmd+0x56c

**cmd+0x474 (StartTA +0x3c).** The handler branches only on its first word
(fw e2f8): non-zero → `0x101c6`, which calls `0x10db8(block, PM slot,
useq[+0x18], useq[+0x4c])`. Apple's command constructor writes **0** there
(kext 0x5e32c `str wzr, [x21, #0x474]`), so **Apple's plain geometry command
takes the same fall-through path we do** — the block path is real but
dormant for this draw. The constructor fills the rest of the region as:
+0x478 = `[x20+0xbb8]`, +0x488..+0x497 = `[x20+0xbc8]` (16 B), +0x498 =
`[x20+0xc48]`, +0x4a0..+0x4b0 = 0, +0x520 = `byte[x20+0x768]`, +0x564 =
`[x20+0xdf0]`, +0x568 = `(byte[x20+0x850] == 2)` (kext 0x5e2f0..0x5e334).

If the block path ever runs (fw 0x10db8), the firmware masks RGX 0x10150
`&= 0xfefefffe` and 0x10154 `&= ~0x100`, calls `0x15fa4(PM slot)`, rewrites
the PM registers, sets RGX 0x145e8 |= 1 and polls RGX 0x5d574, then copies
the block into RGX:

| block off | RGX | note |
|---|---|---|
| +0x24 (& ~3) | 0x14c20 | overwrites the R64[10] slot |
| +0x28 | 0x14c24 | |
| +0x2c | 0x14c38 | |
| +0x30 | 0x14c3c | |
| +0x34 | 0x14c30 | overwrites the R64[9] slot |
| +0x38 | 0x14c34 | |
| +0x44 | 0x17420 | |
| +0x48 | 0x17424 | |
| +0x4c | 0x17428 | |
| +0x50 | 0x1742c | |
| +0x64 | 0x174a0 | |
| +0x68 | 0x174a4 | |
| +0x6c | 0x174a8 | |
| +0x70 | 0x174ac | |
| +0x84 | 0x17520 | |
| +0x88 | 0x17524 | |

and may call `0x12050(0x12, useq[+0x4c], 1, channel)` (fw 0x10ec8..0x10ed8)
— an event/trace submit gated on the byte at `0x00032110`. The block is at
least 0x8c bytes (cmd+0x474..cmd+0x500).

**cmd+0x56c (StartTA +0x40).** Filled by a vtable call (kext 0x5e27c:
`x1 = cmd+0x56c`, method `[dev]+0x168`, args `(dev, cmd+0x56c, x20,
sp+0x18)`); its contents are not resolved offline. **No firmware read of it
exists in the StartTA handler** (no `[r4,#0x40]`-relative load in
e10e..e466) or in FinalizeTA, so for the geometry path it is dead weight as
far as the disassembly shows. The `VertexProgramVariantESLState+0x56c` of
the earlier sections is a different object at the same offset; the
constructor's call receives the *command's* +0x56c, and no copy from the ESL
state into it was found.

### (c) The RGX writes during StartTA outside the R32/R64 arrays

1. **RGX 0x10208 = `(useq[+0x1c] << 8) | (useq[+0x24] & 0x3f)`** (fw
   e188..e194). We send 0x1c = 0 and 0x24 = 0, so we write 0. Apple sends
   `[cmd+0xc]` (= `[x20+0xdf4]`, a draw-derived value) and
   `[[TA+0x248]+4] & 0x3f`. This register sits in the same 0x101xx block as
   the PPP registers (0x10120..0x10130) — the strongest candidate on this
   page.
2. RGX 0x10150 `&= 0xfefefffe`, RGX 0x10154 `&= ~0x100` (fw e304..e322, and
   again in 0x10db8). A constant mask op, value-independent.
3. PM-slot loads (fw e32a..e372): RGX 0x14440 = slot[+0xa0] & ~0xf
   (+0x14444 = slot[+0xa4]), RGX 0x14600 = slot[+0xa8] & ~0xf (+0x14604 =
   slot[+0xac]), RGX 0x145f8 = slot[+0xb0] & ~0xf (+0x145fc = slot[+0xb4]);
   then kicks RGX 0x14470 = 1, 0x14430 = 1, 0x145e0 = 1 (each followed by a
   poll of RGX 0x5d574 bit 31) and 0x14cc8 = 1; PM slot +0xc0 = 0. The
   0x145f8 pair is the vertex-heap table pointer (our PM slot +0xb0): the
   StartTA writes the *pointer* to the register and the TA reads the table
   through it. Nothing in the StartTA path writes the table's contents, and
   no rasteriser-discard / TE-disable / PPP-bypass / VCE-base-or-size write
   exists anywhere in e10e..e466 — the only PM outputs the handler names are
   the three slot pointers above.
4. **The per-unit state record** (fw e3e8..e404), one 20-byte record at
   `useq[+0x14] + unit*20` for the unit the scheduler picked
   (`sp+0xbc`, computed in the dispatcher at 0xd8c0..0xd980):
   +0x0 = 0, +0x4 = 1, +0xc = useq[+0x18] (channel), +0x10 =
   **`*(u32*)useq[+0x0c]`** — the first word of the object the entry's +0x0c
   points at. Our free list +0x0 is never written, so we hand the TA 0 here;
   Apple's value is whatever its PM code keeps at free-list +0x0 (unknown
   offline; the word is also the one fw 0x3422 compares with list+0x60 at
   the next event, which our kernel already games).
5. In the block path only: the 16 block registers of (b) plus RGX
   0x145e8 |= 1 + poll. Not reached for a plain draw on either side.
6. **The wait entry is different.** Apple appends a 0x10-byte wait after the
   StartTA entry: `{0x1f or 0x8000001f, [TA+0x76c], [cmd+0x560], alloc4}`
   (kext 0x445f4/0x44618; opcode 0x1f with bit 31 as a mode flag), whose
   handler at fw 0xdfb4 does scheduler work (it re-reads useq+0x04/0x08/0x0c
   and the unit masks). Our kernel appends a single `0x801`, whose handler
   at fw 0xdaba is the generic event wait: it spins until
   `RGX 0x8e294 & (word >> 6)` is non-zero (for 0x801 that is bit 0x20) and
   then clears the bits. Different opcode, different handler; our jobs do
   complete, so the wait is not hanging — but it is a real difference in the
   command stream.

### (d) Other TA command fields the firmware reads

FinalizeTA (fw 0xe468) reads its own entry at +0x04 (PM slot),
+0x08 (free list), +0x0c (unit state), +0x10 (channel), +0x18 (flag),
+0x1c, +0x24, +0x28 (u64), and updates the per-unit records with them.
Apple's entry (kext 0x44660..0x446c0): +0x14 = `cmd[+0xc]`, +0x18 = 0/1,
+0x1c = low 32 of the u64 at `cmd+0x54c`, +0x20 = `byte[TA+0xcd3]`,
+0x24 = `cmd[+0x560]`, +0x28 = the u64 at `cmd+0x54c`, +0x30 = a computed
end pointer. Ours: +0x14 = 0, +0x1c = `cmd+0x474` (a pointer where Apple
puts a stamp value), +0x24 = 0, +0x28 = only `st1` (32-bit of the u64),
+0x2c = seq, +0x30 = the end pointer. The job completes either way, so
these are not the blocker, but they are not Apple-exact.

The command page itself: everything the dispatcher/scheduler reads
(+0x000 type, +0x004 seq, +0x014 ctx, +0x020/+0x024 free list/PM slot,
+0x030..+0x087 R64+units, +0x3b4..+0x3d3 R32, +0x464/+0x468 useq, +0x548/
+0x54c stamps, +0x550 token, +0x554 slot byte) we already set; `cmd+0x0c`
we leave 0 and the kext sets it from `[x20+0xdf4]` — it reaches RGX 0x10208
through useq+0x1c (candidate 1 above).

### (e) Ranked conclusion — what can still gate primitive insertion

1. **RGX 0x10208** via useq+0x1c/+0x24 (static: fw e188..e194; kext
   0x44574/0x44578). The only StartTA-driven register where we knowingly
   write 0 and Apple writes draw-derived values; it neighbours the PPP
   block. Test: sweep useq+0x24 (low 6 bits) and useq+0x1c (high byte).
2. **The per-unit record's +0x10 = `*(u32*)free-list`** (static: fw
   e402..e404). Ours is 0 because our free list +0x0 is never written;
   Apple's is unknown. Test: repoint useq+0x0c at a tagged word inside the
   cmd page and see whether the TA behaves differently.
3. **useq+0x48** — Apple sets it to 1 for a 1-sample target (static: kext
   0x4452c; `byte[TA+0x850] == 2`). Not read by the 0x22 handler, so it
   should be inert — a cheap control test.
4. **The wait opcode** (static: kext 0x445f4/0x44618; fw 0xdfb4 vs 0xdaba).
   A correctness difference, not a plausible binning blocker; test last of
   the cheap ones.
5. **The cmd+0x474 block path** — Apple zeroes its first word too, so it is
   not the blocker for a plain draw (proven: kext 0x5e32c). Only worth a
   liveness probe.
6. **cmd+0x56c** — no firmware read exists; not a blocker (proven negative:
   fw e10e..e466).

Not on the list, because the handler never reads them: useq+0x20, +0x30,
+0x38, +0x44, +0x5c (inert for StartTA), and the A10-only registers already
ruled out in the differential section. If the sweep of 1–2 leaves the
region headers empty, the remaining suspects are outside the StartTA
command entirely: the vertex-output store address (the A11 equivalent of
PDS_VS_DATA/DOUTU) and the VCE/vertex-heap table contents.

## Device round draw13 (2026-12-05, fourth session): the StartTA fields, still no binning

The run used the new DEBUG kernel module `debug/t8015-ta-fields` (TAJ2
overrides plus a unit-state dump). I loaded it as a module on the running
kernel, with matching vermagic and no reboot. There were 11 runs, no hangs,
and the temperature stayed at 31.9 °C. All runs used the `--ppp apple`
baseline.

| run | change | result |
|---|---|---|
| 13-1 | none (TAJ1 through the new module) | as before: TA completes, VS 0 1 2, empty headers (regression OK) |
| 13-2..4 | `--sta 0x24=0x3f / 1 / 2` (RGX 0x10208 low 6 bits) | identical to 13-1 |
| 13-5..8 | `--sta 0x1c=1 / 2 / 0xff`, and `0x1c=1,0x24=0x3f` (RGX 0x10208 bits 15:8) | **TA times out (-110) with fault record 1.** RGX 0x17040 = `0x80017000b0N170d`, where N is the value written (01, 02). The VS never runs and the PM maps nothing. The GPU recovers and the post-render compute passes. |
| 13-9 | `--sta 0x48=1` (1-sample flag) | identical to 13-1 |
| 13-10 | `--sta 0x2c=1` (skip flag) | the TA is skipped (the headers are left as they were), exactly as decoded |
| 13-11 | `--sta 0x0c=0xb0071600 --cmd 0x600=0x5a5a5a5a` (the unit-record word) | the tag lands in the unit-state record (`+14: 5a5a5a5a`). The TA completes and nothing bins. |

What this shows:

- **RGX 0x10208 bits 15:8 select the GPU MMU context for the TA.** The
  value appears in the fault status word. Our page tables live in context
  0, so our 0 is correct, and Apple's `[x20+0xdf4]` is its context id.
  This rules the field out as the blocker.
- Bits 5:0 of 0x10208, useq+0x48 and the unit-record word are inert. The
  skip flag works as decoded.
- T6 (the cmd+0x474 block path) was not run. Apple doesn't take that path
  for a plain draw, and it would overwrite the VDM stream base (0x14c20).
- The VS output slots were rechecked against Apple's `passthrough_vertex`.
  Its loads put x in r2, y in r1 and z in r0, so slot 0/1/2/3 = x/y/z/w,
  exactly as our `--vs0 3` does. (The wording in §1a, "from r0..r3", is
  loose, but the slot mapping is right.)

So every StartTA word and every TA register is now either Apple-exact or
proven inert. The blocker is outside the StartTA command. These were never
compared with Apple:

- the rest of Apple's geometry microsequence (any entries before the 0x22,
  and the 0x1f wait);
- the context-level setup the firmware does outside the command (the A10 had
  `TA_RTC_ADDR` and the context-state base, which have no A11 StartTA slot);
- the tail-pointer cache (the A10 gave it 256 KiB with stride 1; ours is
  0x8000 bytes, with no size or stride register found);
- the contents Apple puts in the PM buffers (mlist, vheap table, free list).

## FIRST BINNING (2026-12-05, draw14–16): the VS token had rasterizer discard set

**Source.** The A12 (G11) Mesa port in OrchardLinux/mesa#44 (kieroid's
badapple, which passes 44523 dEQP-GLES3 tests on an iPhone XS Max) encodes
the G11 vertex-state token header as:

    agx_g11_vs_header(discard, provoking, outputs) =
        0x48000000 | (discard ? 0x8040 : 0) | (provoking << 1) | class
    class: <=8 outputs 0x4000, <=24 0x2000, <=32 0x1800, <=64 0x1000, <=128 0x800, else 0x400

**Our header `0x4800c040` = class 0x4000 | 0x8040.** That is rasterizer
discard. The VS ran and every primitive was discarded by design, which
explains draw01–draw13. The value came from the static decode in §1b
("VsStateToken"), which did not recognise 0x8040 as discard.

**Device results:**

| run | change | result |
|---|---|---|
| 14-1..4 | `--ctx-bufs` (R64[6]/[7] → zeroed pages, as the G11's heapmeta/pre), ± `--r64 0=0x200`, ± R32[0] region stride | no binning (discard was still on); the buffers stay untouched |
| **15-1** | `--vdm-state 0x48004000,2,4` | **binning.** The PM pops 57 pages, not 44. The mlist gains 8 entries (`0080c3db 0080c3dc 0080c3dd 0080c3e8 0080c3d2 0080c3c9 0080c3c8 0080c3c7`). Region header 0 goes from flag 0x20 to 0x00, and the headers at +0x50 go from `20 / b0` to `00 20 00 00 | 00 90 00 00 | 00 80 60 …` (pointer bits). The fragment job completes. No hang. |
| 15-2 | `0x48004004` (provoking 2, as G11 GL) | same as 15-1 |
| 16-1/2 | 15-1 + `--frag-prog 2` (FS store probe), also with a full-screen triangle | FS probe: 0 hits. The fragment side does not yet run a shader for the binned primitive. |

**What the G11 port tells us about the G10** (all matching what we see):

- The USC shader word is tag 0xf with the code address >> 6 at bit 38 (our
  LoadShader). The stop instruction is the same (0x0801).
- The PPP state is split into one block per state group, with header bits:
  fragment control/face/stencil 0–4, depth bias/scissor 5, fragment shader
  7–8, region clip 10, viewport 11, W clamp 16, output select 17, varying
  counts 18–19, cull 21. This matches Apple's G10 split blocks, except the
  fragment shader group: G11 uses 0x180, ours is 0xc0.
- Output select always has bit 16 set on the G11 (ours is 0).
- The varying-counts block {bits 18|19, counts_32, counts_16} is emitted
  with the VS state.
- The fragment-shader block is {0x180, counts | tib-writes << 15,
  pipeline | regs << 2, varying table pointer, binding count}. The
  "G11 reads the binding header even without bindings (USC 0 faults)".
- The W clamp + cull block is {bits 16|21, 1e-20, cull | bit 5}. Ours
  matches.
- The G11 kernel TA job (OrchardLinux/linux `drivers/gpu/drm/agx/agx_fw.c`
  `rn_ta()`):
  - R64 = {0x200, 0x1e3ce508…, tilemap, tpc, utile (= our 0xa000),
    ppp_multisamplectl, heapmeta, pre, pre+4K, 1, pre+8K, vdm stream, 0};
  - R32 = {rgn_pages | 0x20000, 0x88, ppp_ctrl | 2, screen, te_screen,
    mtile1, mtile2, tpm, tpc_pages, 0x100, 0x8000};
  - TPC = 0x80 bytes and the region array 0x50 bytes per macrotile utile;
  - an InitBuffer ring entry {6, ctx, slot, …} before every TA job.

Next: the fragment side for real primitives. This means the fragment
program block (G11 0x180 layout vs our 0xc0), the varying/binding table
pointer, ISP/fragment control (scissor enable plus the scissor array), and
how the fragment job walks the new control streams.

### Fragment side after binning (draw17–23, 2026-12-05): cheap G11-guided tests

All runs use the baseline `--ppp apple --vdm-state 0x48004000,2,4
--frag-prog 2`, mostly with a full-screen triangle. There were 23 runs, no
hangs (every timeout recovered and the post-render compute passed), at
32.0 °C. New script options (additive; the dry run is identical): `--f64` /
`--f32` (fragment register overrides), `--frag-w3` (fragment block word 3;
-1 = a zeroed table at code+0x2f00) and `--frag-ls-layout` (G11-style
fragment shader word).

| change | result |
|---|---|
| OUTSEL bit 16 (G11 always sets it) | FS 0 hits, no other change |
| fragment block presence **0x180** (G11) | **the TA times out** (recovers). The G10 uses 0xc0, as the kext decode said |
| `--frag-w3 -1` (zeroed varying table), alone and with OUTSEL 16 | FS 0 hits |
| ISP control 0 / 0x200 / 0x10000 (ours 0x40000 = stencil test enable in the G13 layout) | FS 0 hits |
| `--r18` (0x10038) **0x100 or 0x200** | **the fragment job times out** (-110, recovers). 0x40/0x80 are inert |
| `--r64 0=0x200 --r18 0x280` (G11 pair), `0x100/0x100`, `0x200/0x200` | completes. **TA 0x10140 and fragment 0x10038 must match** (the region-header layout); 0/0 (ours) is consistent |
| `--f32 9=2` (G11 tilebuffer size), `--f64 17=0x100000014` (rgn \| rgn_pages << 32) | no change |
| `--frag-ls-layout 47 / 54` (G11 fragment shader word), `--frag-hdr 0` | FS 0 hits |
| `--count` | **bg/EOT run on 2 tiles with binning (1 tile without)**. The fragment job visits a binned tile, but the FS never launches |

**The parameter buffer has real TA output.** The debug kernel's
`pb page` dmesg lines (not shown by gpu-ta.sh's filter) after a binned
run:

    pb 0xff:  00000002 00002808 0000002c 00040000 00040000 002e0f00 0e000000 00000000
       +020:  00180080 00004400 01c24100 43018300 00000084 0f001000 00000000 e0014050
       +040:  82850001 000f0308
    pb 0xd7:  2c170000 00000000 c0000000            (tile control stream)
       +080:  2c110000 00000000 ffffff80 c0000000
    pb 0xe2:  2c170000 00000000 c0000000            (second tile)
    pb 0xcd:  00000001 80000000 00000001 84000008 00000001 84000000
    pb 0xd2/0xdd/0xe3/0xf9:  0c3eN001 00000008 … (PM page tables), 0xdb/0xfb: 080c3dc1 / 080c3fa1 (directory)

Page 0xff is the state/primitive block the ISP reads:
- word 0 = the fragment block's word 1 (`--frag-hdr`; it reads 0 with
  `--frag-hdr 0`);
- then the FS ESL low word (0x2808) and word 3 (0x2c);
- then the ISP control/face/stencil words;
- then what looks like packed vertex data.

Next: decode the control-stream entry (`2c170000`, `2c110000 … ffffff80`)
and the primitive block, and find why the ISP doesn't launch the FS. The
candidates are the fragment block words as stored (word 1 = counts, word
3), the depth/visibility path (no depth buffer is bound), and
pass-type/tag-write handling.

## Fragment side for real primitives, plus the useq/region-header decode (offline, 2026-12-05, fifth session)

Written after ADDENDUM-2026-12-05-binning.md re-aimed handover #5: binning
works (draw15), the FS probe records 0 hits, so the fragment side for a
binned primitive is the new blocker. Labels as before: **proven** (Apple
code, both sides with addresses), **static** (address/derivation only),
**hypothesis**, **unknown**.

Sources this round: `AGXG10P` kext `g10p_exec.asm` (submit `0x443c8..0x446f4`,
3D submit `0x40308..0x4065c`, rodata at kext `__TEXT+0x5c0+off`), the A11
userspace driver (`encrs.asm` `RenderContext<G10>::encodeAndEmitRenderState`
`0x209d453fc`, fragment-block emit `0x209d46984..0x209d46a00`), the G11
Mesa port (mesa#44: `agx_g11_encode_ppp`, `agx_g11_osel/regs/vs_header`,
`cmdbuf.xml` PPP structs) and the G11 kernel (`agx_fw.c` `rn_frag`). Note:
`fw.dis` in the scratchpad is a *different* firmware build — the KB's
firmware addresses belong to `gfx-t8015.bin` (it has the "Unknown SKU
command" string and the tbh table at `0xda62`; `fw.bin` has neither).

### (a) Apple's full geometry microsequence (cut down per the addendum — no new deep dives)

Decoded from the kext submit `0x443c8..0x446f4` before the re-aim; kept
because it is finished and corrects one KB row.

**Entry order for a plain draw** (cursor = `[writer+0x68]`, writer =
`[chan+0xb8]`; every entry advance is a `add x?, #size; str` pair at the
site):

| # | entry | size | when | words |
|---|---|---|---|---|
| 1 | op 0x1f, bit 31 (`0x8000001f`) | 0x10 | only when the trace flag `w23` is set (kext `0x445f4`) | `{0x8000001f, [TA+0x76c], [cmd+0x560], cmd_page}` |
| 2 | StartTA 0x22 | 0x60 | always (`0x44554`) | the 24 words of KB §"StartTA command, every field" (a), confirmed store-for-store |
| 3 | op 0x19 timestamp before | 0x20 | unless `byte[TA+0xcd0]` (skip) (`0x58c10(w5=1)`) | stamps at cmd+0x57c..0x5a4 (KB op table) |
| 4 | op 0x1f (no bit 31) | 0x10 | only when `w23` (`0x44618`) | `{0x1f, [TA+0x76c], [cmd+0x560], cmd_page}` — the wait the last round flagged |
| 5 | op 0x19 timestamp after | 0x20 | unless skip (`0x58c10(w5=0)`) | |
| 6 | FinalizeTA 0x23 | 0x34 | always (`0x44660`) | see below |
| 7 | End 0x18 | 4 | always (encoder close `0x58b34`, returns the address → cmd+0x464, size → +0x468) | `0x40000018` |

The trace flag: `w23 = ([TA+0x768] != 0) || ([[dev+0x10]+0x1960]+0x28 != 1)`
(kext `0x4447c..0x444a4`) — with no tracing, entries 1 and 4 vanish and the
sequence is StartTA, [timestamps], FinalizeTA, End: **our 0x801 wait is an
extra entry Apple does not have on the no-trace path, and Apple has no
entry before StartTA** either way. The 3D submit (`0x40308`) is the same
shape; its trace entry is `0x8800001f` (bits 27+28+31, kext `0x40680`).

**FinalizeTA entry correction (proven, kext `0x44660..0x446c0`).** Word
+0x1c is `cmd+0x474` — the same pointer we write — not "low 32 of
cmd+0x54c" as the previous round's §(d) claimed: the value comes from
`ldr q1, [sp]`, the `{cmd+0x474, cmd+0x56c}` pair saved at `0x4458c`
(`str s1, [x13, #0x1c]` at `0x446b0`). Full Apple layout: +0x04 PM slot,
+0x08 `cmd+0x20` (free list), +0x0c units+4, +0x10 channel, +0x14
`cmd+0xc`, +0x18 `byte[TA+0xcd0]`, +0x1c `cmd+0x474`, +0x20
`byte[TA+0xcd3]`, +0x24 `cmd+0x560`, +0x28 u64 `cmd+0x54c`, +0x30
computed end pointer (`[writer+0x5c] + [writer+0x28] − cursor + 0x34`).
So the remaining FinalizeTA deltas vs us are only +0x14/+0x18/+0x24/+0x28.

**Helpers** (all `writer` = `[chan+0xb8]`): `0x58930(writer, stamp, w24)`
stores the stamp at `writer+0x78` and writes no useq entry (no
`[writer+0x68]` store in `0x58930..0x58b0c`); `0x58b34` = the close/End
op + address return; `0x58c10` = the 0x19 timestamp op (before/after by
w5).

**Dispatcher opcode table, 44 entries (proven, gfx-t8015.bin `0xda62`,
`tbh` at `0xda5e`, entry i → opcode i+1, handler = `0xda62 + 2·hw[i]`,
Thumb base `0xda62`):**

| op | handler | op | handler | op | handler | op | handler |
|---|---|---|---|---|---|---|---|
| 01 wait | 0xdaba | 0b poll | 0xdc42 | 15 | 0xdd26 | 1f sched-wait | 0xdfb4 |
| 02 | 0x10c1a | 0c | 0xdc74 | 16 | 0xdd4c | 20 | 0xe09c |
| 03 | 0xdae8 | 0d Jump | 0x10c0e | 17 | 0xdd64 | 21 | 0xe0d4 |
| 04 | 0xdb7c | 0e | 0xdcba | 18 End | 0x10820 | 22 StartTA | 0xe10e |
| 05 RGX wr | 0xdba2 | 0f | 0xdcd4 | 19 timestamp | 0xdd8e | 23 FinalizeTA | 0xe468 |
| 06 | 0xdbc8 | 10 | 0xdcf6 | 1a | 0xdea0 | 24 Start3D | 0xe756 |
| 07 RegWrStr | 0x10bea | 11 | 0xdd0e | 1b | 0xdede | 25 Finalize3D | 0xeabe |
| 08 | 0xdbe0 | 12/13/14 | 0x10c1a | 1c Call | 0x10bf6 | 26 | 0xebba |
| 09 | 0xdbfa | | | 1d Return | 0x10c02 | 27 | 0xec62 |
| 0a | 0xdc1c | | | 1e | 0xdf98 | 28 | 0x10c1a |
| | | | | | | 29/2a compute | 0xed3a/0xee48 |
| | | | | | | 2b/2c | 0x109a0/0x108fe |

`0x10c1a` (ops 02, 12, 13, 14, 28) and `0x10bea/0x10bf6/0x10c02/0x10c0e`
are the panic/unsupported paths (`b 0x10c2c` with a code in r2: 0x103,
0x107, 0x112). The KB's old "0x1f → 0xe09c" row was off by one table
entry: 0x1f → 0xdfb4, 0xe09c is op 0x20.

### (b) The fragment side, G11 vs our G10 — the delta table

What the ISP needs to shade a binned primitive, from mesa#44 (which passes
44k dEQP tests on A12) against what our stream sends. G10/G11 share the
PPP block grammar: every block = `{(count<<8)|(addr>>32), addr}` frame +
payload starting with a presence word, and our observed G10 headers match
G11's for four of five state groups (outsel 0x20000, control 0x1f,
wclamp+cull 0x210000, dsc 0x20, clip+vp 0xc00) — **only the fragment
block's presence differs** (below).

| # | G11 block (mesa#44, order per draw) | ours (g10p-ta.py `--ppp apple`) | delta | verdict |
|---|---|---|---|---|
| 1 | fragment shader `{0x180, counts\|tib<<15, pipeline\|regs<<2, varyings_table, binding_count}` | `{0xc0, 2, ESL\|4·chunks, ESL>>32, 0}` | presence 0xc0 vs 0x180; word 3 = ESL high half vs the CF-binding-header (varyings) table; word 4 = 0 = binding count (same) | **presence 0xc0 is right for G10 — device-proven (draw18): 0x180 hangs the TA.** The G11 0x180 is an A12 change. Word 3 as `ESL>>32` matches Apple's emit (the render emit patches words 2–3 with one 56-bit USC VA, mask `0x000000030000003f`, rodata `0x209ebd990`, plus template bits 0–5/32–33); a zeroed table (`--frag-w3 -1`) changes nothing (draw19), so the G10 does not stall on a zero table the way G11 would |
| 2 | output select `{0x20000, osel}`, `osel = vs_osel \| fs_osel \| BIT(16)` (+ psiz word 31:24 when clip distances) | `{0x20000, 0}` | bit 16 | **device-proven inert (draw17): bit 16 → FS 0 hits, no other change.** G10 does not force bit 16 |
| 3 | fragment state `{0x1f, control, face\|ref, stencil_f, face\|ref_b, stencil_b}`, `scissor_enable = true` always | `{0x1f, 0x40000, 0x2e0f00, 0x0e000000, 0x2e0f00, 0x0e000000}` (Apple's own staged constants, ctx+0x5124/0x515c/0x5164) | our control word is Apple's G10 constant (0x40000); G11's control has scissor-enable bit 16 set in *its* layout — the G10 bit layout is **unknown** (0x40000 = bit 18) | leave Apple's values; do not hand-edit |
| 4 | region clip + viewport `{0xc00, clip0, clip1, vp…}` — G11 leaves region-clip **disabled** | `{0xc00, 1, 1, 32.0, 32.0, 32.0, -32.0, 0.0, 1.0}` | none (our clip words 1/2 have bit 31 clear = disabled) | matches |
| 5 | W clamp + cull `{0x210000, 1e-20, cull\|bit5}` | `{0x210000, 0x1e3ce508, 0x4a0}` | our wclamp = Apple's 0x1e3ce508 constant (not 1e-20); cull word 0x4a0 = Apple's PPP_CTRL staging | matches Apple; note G11's cull bit 5 = clamp W |
| 6 | depth bias/scissor `{0x20, index}`, index = `{scissor 15:0 \| depth_bias 31:16}` into arrays at 3D R64[4]/[5] | `{0x20, 0}` and 3D f64[4]/f64[5] = **0** | **scissor/depth-bias array bases are 0** | G11 uploads 8-byte scissor entries `{max_x, min_x, max_y, min_y}` u16s and 12-byte bias entries; if the G10 shares the G11 semantics (R64[4] → 0x15108, R64[5] → 0x15100), the ISP reads entry 0 from address 0 — **untested on the device** |
| 7 | varying counts `{0xC0000, counts_32, counts_16}` emitted with every VS state | **absent** | missing block | G11 always emits it, even when counts are 0 — **untested on the device** (`--vcounts` now exists) |

The G11 fragment-shader `counts` word (our word 1 = 2) = `{unk0 b0,
uniform_regs 3b@1 (64B groups), texture 5b@4, sampler 3b@9, preshader
4b@12, tib-words-written 17b@15}` (`cmdbuf.xml` "Counts"). Apple's
background/EOT programs also use 2, so our 2 is plausible for a shader
with one uniform group; the tib bits (15+, all-ones when the shader
writes the last tilebuffer word) are 0 in ours — `--frag-hdr 0` was
device-tested inert (draw22), so the word reaches the ISP (the state
page's word 0 follows it) but its value is not the blocker so far.

3D job registers (G11 `rn_frag` vs our f32/f64; aligned at R32[8] →
0x16038 where the G11 kernel itself names the register):

| G11 rn_frag | ours | note |
|---|---|---|
| R32[8] = `tpm_y·32/uh \| tpm_x·32/uw<<16` | f32[8] = 0x00040004 → 0x16038 | same formula, 4×4 (macrotiles per …) |
| R32[9] = `tib` = `⌈utile_w·utile_h·samples·sample_size_B/2048⌉` | f32[9] = 0 → 0x11f70 | **device-tested (draw21, =2): no change** |
| R32[10]/[11] = `isp_bgobjdepth`/`isp_bgobjvals` | f32[10]/[11] = 0 → 0x15300/0x15308 | A10 used fui(1.0)/0x300; our bg still ran, so not obviously gating |
| R32[12..16] = `{0x1f, 0, 0, 1, 0}` (kext constants) | f32[12] = 0x1f → 0x15358 ✓, f32[13]/[14] = 0 → 0x14658/0x14610 | if G10's extra two R32 slots are G11's [15]/[16], f32[13] should be **1** — untested |
| R64[4]/[5] = `isp_scissor_base`/`isp_dbias_base` | f64[4]/[5] = 0 → 0x15108/0x15100 | **ours 0** (row 6 above) |
| R64[7] = `0xc000 \| dbias_is_int` | f64[7] = 0 → 0x15020 | **ours 0** |
| R64[8] = `height<<32 \| width` | f64[8] = 0 → 0x15048 | **ours 0** (the target size!) |
| R64[18] (our numbering) region layout | f64[18] = 0 → 0x10038 | **device-proven (draw20): must match the TA's R64[0] (0x10140)** — 0x100/0x200 alone time the fragment job out, 0/0 is consistent, matching pairs complete |
| R64[1]/[2] bg program, [3] multisample 0x88, [0] utile 0xa000 | f64[0..3] match | proven earlier |

### (c1) The binned control stream and the ISP state page, decoded (draw17–23 dumps)

The device session dumped the parameter buffer after a binned run; this
decodes it against Rogue's SIPF2 (`rogue_ipf.xml`). All words little-endian
u32 as printed.

**The per-tile control stream** (pb 0xd7, pb 0xe2) is Rogue IPF:

| word | pb 0xd7 +0 | pb 0xd7 +0x80 | pb 0xe2 | SIPF2 meaning |
|---|---|---|---|---|
| 0 | `2c170000` | `2c110000` | `2c170000` | `PRIMITIVE_FORMAT`: cs_type=0 (PRIM), **isp_state_read=1, isp_state_size=3**, prim_total=2 / mask_fmt=3 vs prim_total=2 / mask_fmt=0, prim_base_pres=1 |
| 1 | `00000000` | `00000000` | `00000000` | `PRIMITIVE_BASE` (base_pres=1): the primitive data offset — 0 = the page start (pb 0xcd begins with the primitive records) |
| 2 | — | `ffffff80` | — | the coverage mask (mask_fmt 3 vs 0 selects the mask presence: 0xd7 block 2 carries `ffffff80`, 0xe2 has none) |
| last | `c0000000` | `c0000000` | `c0000000` | `CONTROL_STREAM_TERMINATE_SIPF2` (cs_type=3) |

The A10's triangle stream was `{2c070000, 00000009, c0000000}` — the same
shape (`isp_state_size` 3, base_pres 1, base = 9 vs our 0, no mask word).
So the tiler output format is the Rogue one on both chips, and the ISP
is told to read 3 units of ISP state per primitive block.

**The ISP state page** (pb 0xff, what `isp_state_read` consumes):

| off | word | reading |
|---|---|---|
| +00 | `00000002` | our fragment block word 1 (counts; follows `--frag-hdr`) |
| +04 | `00002808` | the FS ESL low 32 (our `fe & ~0x3f \| 4·chunks`) |
| +08 | `0000002c` | the FS ESL high 32 (our word 3) |
| +0c | `00040000` | our fragment-control word (ISPCTL) |
| +10 | `00040000` | again — two control-shaped words where our block has one |
| +14 | `002e0f00` | ISPA (face) front |
| +18 | `0e000000` | ISPB (stencil) front |
| +1c | `00000000` | |
| +20 | `00180080` | |
| +24 | `00004400` | |
| +28 | `01c24100` | |
| +2c | `43018300` | float ≈ 128.09 |
| +30 | `00000084` | |
| +34 | `0f001000` | |
| +38 | `00000000` | |
| +3c | `e0014050` | |
| +40 | `82850001` | |
| +44 | `000f0308` | |

The ESL pointer is ours and correct — the ISP has everything needed to
launch the FS and does not. The A11 `+10` word (`00040000`, a second
control-shaped word) has no counterpart in our single-control block; on
the A10 the corresponding slot is unknown. That word and the `+20…`
run are the next decode targets.

**The primitive data page** (pb 0xcd) is byte-identical to the A10
triangle's: `{00000001, 80000000, 00000001, 84000008, 00000001,
84000000}` — three 8-byte records `{1, 0x80000000/0x84000008/0x84000000}`
(cs_type 2 = LINK in the CS_TYPE enum on the even words; 0x84 = bit 31\|
bit 26). Whatever it is, it is not G10-specific.

### (c2) Region headers, decoded (D1(d))

The tiler's region-header array at base+0x70000 is a **packed array of
5-byte entries, little-endian: byte 0 = flags, bytes 1–4 = a 32-bit
field** (proven: in the 24-word dump the non-zero bytes sit at offsets
0, 5, 10, …, 95 — strict 5-byte periodicity; 96 bytes = 19 entries + the
first byte of the 20th, so the array continues past the dump). This is
the SIPF2 family (Rogue `rogue_ipf.xml` `CONTROL_STREAM_LINK_SIPF2` has
`cs_ctrl_type` in bits 0–1 and a `cs_link` address, but shifted for the
40-bit entry — the exact G10 field split is below).

Empty (not binned) flags, 64×64 / 32×32 tiles / 16×16 utiles:

| entry | flag | note |
|---|---|---|
| 0, 1 | 0x20 | |
| 2–15 | 0x60 | fourteen entries |
| 16 | 0x20 | |
| 17 | 0xb0 | |
| 18 | 0x60 | |
| 19… | 0x70… | truncated by the dump |

After binning (draw15): entry 0's flag 0x20 → 0x00; at +0x50 (entry 16)
`20 00 00 00 00 → 00 20 00 00 00` = flag 0x00, field 0x00000020; entry
17 `b0 … → 90 00 00 00 80` = flag 0x90, field 0x08000000; entry 18
unchanged (0x60) in the first byte.

Flag bits, from the rounds so far: **0x10 = macrotile-related** (draw09g:
with one tile per macrotile every tile gains 0x10 → 0x30/0x70/0xb0);
0x20/0x40/0x80 = empty/header/per-macrotile variants (static
interpretation: 0x80 appears only with the binned pointer fields, 0x20
on the first two entries and entry 16, 0x60 on the long middle run).
**Hypothesis (to verify with a bigger dump):** the entry is
`{type/flags: 8, addr_or_size: 32}` in the SIPF2 style — empty entries
carry no pointer (field 0), a binned entry's field is the tile's
control-stream descriptor (0x20 = 0x20·(unit) or a PM-relative
offset/size; 0x08000000 in entry 17 has the 0x80 flag bit set). The A10's
binned headers (`00608000 60000000 00002000 00209000`, driver21) show the
same 0x60/0x20/0x80/0x90 flag family in the same byte positions, which
supports the shared format.

What the pointers should resolve to: the tile control streams the PM
allocated in the parameter buffer (draw15's mlist gained 8 entries,
`0080c3db 0080c3dc 0080c3dd 0080c3e8 0080c3d2 0080c3c9 0080c3c8
0080c3c7` — PM page numbers `0xc3c7..0xc3e8` with 0x00800000 set). The
A10's tile control stream was `{2c070000, 00000009, c0000000}` — a
Rogue `PRIMITIVE_FORMAT` block (cs_type bits 30–31, isp_state_size
26–28, prim_total 19–25, mask_fmt 17–18, prim_base_pres 16, base_offset
0–15) followed by the SIPF2 terminate (`0xc0000000`, cs_ctrl_type = 3).
**Test for the device:** dump ≥0x80 bytes of region headers and the
pages at those mlist entries after a binned run; entry 16's field 0x20
and entry 17's 0x08000000 should both resolve into those pages (try
byte-granular, 4-, and 64-byte units; SIPF2 uses >>6 units for links).

### (d) Ranked conclusion — why the FS probe records 0 hits

Updated after the device session's draw17–23 (§ above): the G11-guided
cheap tests are done — fragment presence 0xc0 confirmed (0x180 hangs),
OUTSEL bit 16 inert, a zeroed varyings table inert, `--frag-hdr 0` inert,
tib/f64[18] answers in — and the ISP state page carries our ESL pointer
and control words but the FS never launches. What is left, ranked:

1. **The second control-shaped word in the ISP state page (+10,
   `00040000`)** — our stream sends one control word where the state page
   shows two; the A10 slot is unknown. If the second word gates the FS
   (visibility/occlusion or a second control plane), it is 0 or wrong in
   ours. Decode target, not yet a knob. [static: pb 0xff dump]
2. **3D R64[4]/[5] (scissor/depth-bias array bases) are 0** while the
   dsc block indexes entry 0 — with G11 semantics the ISP reads entry 0
   from address 0. Still untested on the device (`--frag-bufs 4,5
   --scissor`). [static, G11 mapping]
3. **The varying-counts block is absent** — G11 emits it with every VS
   state; untested (`--vcounts 0,0`). [static]
4. 3D f64[7] (0xc000 flags) / f64[8] (h<<32|w) / f32[13] (=1?) are 0
   where the G11 job sets them; f32[9] (tib) tested inert at 2 (draw21).
   [static]
5. **The tib-words-written bits** (frag block word 1 bits 15+) — 0 in
   ours, all-ones on G11 when the shader writes the tilebuffer;
   `--frag-hdr 0xffff8002` untested (only `--frag-hdr 0` was). [static]
6. **The depth/visibility path** — no depth buffer is bound; the G11 job
   writes zls_ctrl/depth words we leave 0. Cross-check the G11 kernel's
   no-depth configuration against ours before changing anything.
   [hypothesis, from the device session]

Not suspects (device-proven or matching Apple): the fragment block
presence (0xc0) and word layout, OUTSEL bit 16, the varyings table at 0,
`--frag-ls-layout` 47/54, the six PPP block headers Apple shares with
G11, the control/face/stencil constants, the terminate block, the VS
token, the region-header/control-stream *format* (Rogue SIPF2 on both
chips), and the 3D registers already proven live (f64[0..3], [10], [16],
[17], f32[8], f64[18]↔TA R64[0]).

### Handback-5 tests T1–T5, M1 and follow-ups (draw24–27, device, 2026-12-05)

Base: `--frag-regs --bg-eot --progs --geom --r16-mtile --post-compute
--vs0 3 --vs-pos -1.0,-1.0;3.0,-1.0;-1.0,3.0 --draw 3 --vdm-state
0x48004000,2,4 --frag-prog 2 --count`. 14 runs, none hung, 32.1–32.2 °C.
**The FS probe stays at 0 hits in every run.** bg/EOT run on 2 tiles
whenever the fragment job completes.

| run | change | result |
|---|---|---|
| T1 | `--frag-bufs 4,5 --scissor` | no change |
| T2 | `--vcounts 0,0` | no change (the PB is unchanged too) |
| T3 | `--f64 7=0xc000,8=0x400000000040 --f32 13=1` | **fragment job -110** (recovers) |
| 25-1/2 | `--f64 7=0xc000` / `--f64 8=0x400000000040` alone | inert |
| 25-3 | `--f32 13=1` (0x14658) alone | **fragment job -110**: this is the culprit in T3 |
| 26-3 | `--f32 14=1` (0x14610) | **fragment job -110** too |
| T4 | `--frag-hdr 0xffff8002` | no change. PB word 0 follows it (`ffff8002`) |
| T5 | T1+T2+T3 | -110 (from f32[13]) |
| 27-1..3 | `--scissor` + ispctl 0x10000 (G11: scissor enable always) / 0x50000 / + vcounts | no change |

**M1 (the ISP state page's "second control word") is resolved:**

| ispctl sent | PB +0c | PB +10 | PB +14 | PB +18 | PB +1c |
|---|---|---|---|---|---|
| 0x40000 | 00040000 | 00040000 | 002e0f00 | 0e000000 | 0 |
| 0x10000 | 00040000 | **00010000** | 002e0f00 | **0** | 0 |
| 0x50000 | 00040000 | 00050000 | 002e0f00 | 0e000000 | 0 |
| 0 | 00040000 | **0** | 002e0f00 | 0 | 00180080 (the run moves up one word) |

- +10 is **our** control word.
- **+0c is a fixed `0x40000` that the tiler writes itself.** We send no
  such word; its source is open, possibly a TA register or a
  state-header flag.
- The stencil word is stored only when control bit 18 is set (G13: stencil
  test enable), so the ISP state record has variable length.

**Face word decoded:** G11 (mesa#44 `hk_g11_flush_ppp_state`) packs the
face as stencil ref 7:0, line width 15:8, **depth compare 19:17**, shader
writes depth 20, depth write off 21, pass type 26:24, object type 31:28.
That is the Rogue ISPA layout, not G13's (depth function 26:24). Our
`0x002e0f00` = line width 0x0f, compare 7 = **ALWAYS**, depth write off,
opaque, triangle: exactly what G11 emits with no depth buffer. The face
and stencil words are therefore not the blocker.

**Live 3D registers found:** 0x14658 (f32[13]) and 0x14610 (f32[14]) are
read by the fragment path. Nonzero values make it wait forever, like
0x10038 did until it matched the TA's 0x10140. They may be a sync pair
with a TA-side or firmware counterpart.

## Fragment shader launch (offline, 2026-12-05, sixth session)

Apple-exact Start3D: every fragment register, the whole Start3D command and
useq, the PB +0x0c writer, and the A10 cross-check. Labels as before:
**proven** = read out of Apple's code on both sides with addresses;
**static** = derivation/address only; **hypothesis**; **unknown**.

Sources: the kext `__TEXT_EXEC` disassembly (`g10p_exec.asm`, AArch64) —
the 3D submit `0x40308..0x4065c`, the 3D register fill `0x409bc..0x40c34`
(reached through a vtable, no `bl` in the linear stream), the 0x26/0x27
fill `0x406b8..0x40b8` + `0x40c38..`, the object init/reset `0x1200..`,
`0x7d0..`, `0x8d0..` (cmd+0x748 = 0 at `0x8f8`), the render-command
intake `0x1200..0x1a00` (per-field setters), the context buffer carve
`0x167c0..0x168a0`; the firmware `gfx-t8015.bin` — Start3D handler
`0xe756` (opcode table entry 0x24), the cmd+0x748 restore helper
`0x10c26`, the firmware ISP-control-word builder `0x5650..0x56d6`.
Tooling: the linear `gfx.raw.dis` desyncs on literal pools and on
`pld`/`movw`/`movt` (llvm prints them without `.w`); new
`tools/thumbsweep.py` is a recursive-descent Thumb sweep that derives
instruction width from the encoding itself (bits 15:13 all set and 12:11
not both clear = 32-bit) and follows branch targets, so handler decodes
are exact. Thumb PC reads as insn+4 for every branch/cbz target.

### (a) Apple-exact Start3D — every fragment register

**The firmware write map (proven, fw 0xe756).** Start3D's R32 array
(useq +0x04 → cmd+0x3b0, 15 words) and R64 array (useq +0x08 → cmd+0x68)
are written **as 64-bit register pairs**: every R64 slot i stores two
words, `RGX+lo` and `RGX+lo+4`. The full map (low words = the KB's old
line, now with the high halves):

- R32[0..14] → 0x15378, 0x15380, 0x15120, 0x15128, 0x15130, 0x15138,
  0x15140, 0x15148, 0x16038, 0x11f70, 0x15300, 0x15308, 0x15358,
  0x14658, 0x14610 (32-bit registers, one word each; fw `0xe834..0xe89c`).
- R64[0..18] → pairs {0x10008/0x1000c}, {0x15368/0x1536c},
  {0x15370/0x15374}, {0x10018/0x1001c}, {0x15108/0x1510c},
  {0x15100/0x15104}, {0x15110/0x15114}, {0x15020/0x15024},
  {0x15048/0x1504c}, {0x15320/0x15324}, {0x15310/0x15314},
  {0x15318/0x1531c}, {0x15328/0x1532c}, {0x15330/0x15334},
  {0x15338/0x1533c}, {0x15340/0x15344}, {0x16040/0x16044},
  {0x16048/0x1604c}, {0x10038/0x1003c} (fw `0xe8a0..0xe982`).
- Per unit i (count from global `0x8dbd8`): RGX 0x11000 = i, then the
  pair {0x11890/0x11894} ← R64[19+i] (fw `0xe994..0xe9ae`).

**The kext fill (proven, kext `0x409bc..0x40c34`; x1 = the firmware
command, x2 = the kext 3D descriptor).** One row per register: the
descriptor (or command) offset the value comes from, the store site, and
our current value from `g10p-ta.py --frag-regs…`. "ours" = the baseline
of the handover's base command (`--geom --progs --frag-prog 2`).

| reg (our idx) | RGX | Apple's source (kext site) | Apple plain draw | ours | verdict |
|---|---|---|---|---|---|
| r32[13] → **0x14658** | 0x14658 | rodata pair `0xfffffffffe9f02b8` = kext `__TEXT+0x878` = `{0x1f, 0}`, stored to cmd+0x3e0 at `0x40c2c` | **0** | 0 | **Apple-exact.** The pair also feeds the 0x26/0x27 path (`0x40e70`); no other kext writer exists |
| r32[14] → **0x14610** | 0x14610 | `str wzr, [x1, #0x3e8]` at `0x40c30` — written 0 unconditionally | **0** | 0 | **Apple-exact.** See (b) for the context-restore path that can write them |
| r32[12] | 0x15358 | second half of the same rodata pair | 0x1f | 0x1f | matches (= A10 0x6d0) |
| r32[0..1] | 0x15378/0x15380 | low words of desc+0x6d8/0x6e0 (`0x40a18`, from the userspace EOT pair us+0x508/0x510) | the EOT program pair | prog pair | matches in shape (device: EOT runs) |
| r32[2..7] | 0x15120..0x15148 | desc+0x7d0..0x7e4 = RT+0xc0..0xd4, the six line-rasterisation floats (`0x40a30`) | tan15/W, tan15/H, tan60/W, tan60/H, 16W, 16H | the six floats | matches (G11 leaves [2]/[3] and [6]/[7] 0 — G10 keeps the A10's six) |
| r32[8] | 0x16038 | desc+0x7c8 = RT+0xbc, macrotiles w\|h<<16 (`0x40b70`) | 0x00040004 (4×4) | 0x00040004 | matches (= A10 0xf18 ISP_MTILE_SIZE) |
| r32[9] | 0x11f70 | low word of desc+0x6b8 (`0x40ba0`) | **unknown** (desc+0x6b8 is a userspace-fed field) | 0 | G11's R32[9] = tib; A10 0xfd8 = 4. Ours 0; device-tested =2 inert (draw21) |
| r32[10..11] | 0x15300/0x15308 | desc+0x710 = U+0x2c8 (`0x40bb0`) | bgobjdepth, bgobjvals with enablebgtag | 0 (bit 9 set in --bg-sr/--count runs) | A10 = 1.0f / 0x300. Bit 9 device-proven = the bg-program enable; not an FS gate |
| r64[0] | 0x10008(/0c) | tile w/h (desc+0x41c/0x420 == 0x20 → 0x2000/0x8000 else 0x1000/0x4000) \| samples enum desc+0x7c0 (2→1, 4→2, 8→3) (`0x409bc..0x40a14`) | 0xa000 (32×32, 1 sample) | 0xa000 | matches |
| r64[1..2] | 0x15368/0x15370 | desc+0x580 (16 B) = the background pair us+0x4e8/0x4f0 (`0x40a24`) | bg program pair | prog pair | matches (device: bg runs) |
| r64[3] | 0x10018(/1c) | desc+0x7b0 = RT+0xb0 sample positions (`0x40b60`) | 0x88 | 0x88 | matches |
| r64[4] | 0x15108(/0c) | desc+0x430 & ~3 (`0x40b88`, ext-swap of the q0 = desc+0x428..0x438 pair, each & ~3) | **a kext-allocated buffer pointer (nonzero)** — the context carve `0x167c0..0x168a0` writes pointer pairs into desc+0x420..0x440 from one allocated block | 0 (T1 gave real buffers + scissor entry: no change) | [static] Apple nonzero, ours 0 — but the **A10 leaves its ISP_SCISSOR/DBIAS_BASE (0xfb0/0xfb8) 0 and renders** (RENDER.md first-triangle table), so base 0 is not fatal on this family |
| r64[5] | 0x15100(/04) | desc+0x428 & ~3 (same store) | **a kext buffer pointer (nonzero)** | 0 | as r64[4] |
| r64[6] | 0x15110(/14) | `stp xzr, x9, [x1, #0x98]` at `0x40b94` — **Apple writes 0** | 0 | 0 | matches (proven) |
| r64[7] | 0x15020(/24) | desc+0x6c0 (`0x40b90`) | **unknown** (userspace-fed) | 0 | G11 (rn_frag) = `0xc000 \| dbias_is_int` (G13 "AuxFBInfo: isp_ctl"); device-tested 0xc000 inert (25-1) |
| r64[8] | 0x15048(/4c) | desc+0x6d0 (`0x40b98`) | **unknown** | 0 | G11 = height<<32\|width (the target size); device-tested inert (25-2) |
| r64[9] | 0x15320(/24) | desc+0x6b8 (`0x40ba4`) | **unknown** | 0 | G11[9] = 0 — matches ours |
| r64[10] | 0x15310(/14) | desc+0x438 & ~0xf = region headers (`0x40bb4`) | the region-header base | base+RGN | matches |
| r64[11] | 0x15318(/1c) | desc+0x5c0 (`0x40bbc`) | **unknown** (userspace-fed) | 0 | tag sweep: never read by the hardware when 0 (frag8..11) |
| r64[12..13] | 0x15328/0x15330 | desc+0x5e0 (16 B) (`0x40bc4`) | **unknown** — the second program-pair copy (us+0x270..0x298, "partial-render programs") | 0 | tag sweep: never read |
| r64[14..15] | 0x15338/0x15340 | desc+0x5f8 (16 B) (`0x40bcc`) | **unknown** — as above | 0 | tag sweep: never read |
| r64[16] | 0x16040(/44) | desc+0x810 = the geometry job's macrotile array (`0x40b68`) | the mtile array | base+MTILE | matches (proven live) |
| r64[17] | 0x16048(/4c) | desc+0x7b8 >> 2, 30 bits = region-header bytes (`0x40bd4`) | (4·4·5)>>2 = 20 | 20 | matches (= A10 0xf28 ISP_RGN 0x14) |
| r64[18] | 0x10038(/3c) | flags (`0x40bdc..0x40c20`): samples enum desc+0x850 (2→0, 3→0x100, else 0x200) \| byte desc+0x78d << 16 \| desc+0x851 (2→0, 3→0x40, else 0x80) | **0 for 1 sample** (enum 2) with desc+0x78d/0x851 = 0/2 | 0 | matches — device-proven (must equal the TA's R64[0] = 0x10140; 0/0 consistent) |

Units (cmd+0x100 + 8i → 0x11890/0x11894): desc+0x720 + i·desc+0x72c \|
desc+0x730 << 1 \| 1; **if desc+0x72c == 0 the kext writes 0s** (`0x40a4c`,
the two loops at `0x40a80`/`0x40b20`). Ours: base+0x40000+i·0x8000 \| 2 \|
1 — Apple's stride/size values are descriptor-fed; **unknown** for a real
draw.

**Bottom line of (a):** every register where we knowingly differ from
Apple is either device-proven inert or Apple-unknown-but-0-also-on-A10.
There is **no** "Apple nonzero, we 0" register left that the device has
not tested in some form, and **0x14658/0x14610 are 0 on Apple's side —
the -110 hangs came from values Apple never writes.**

### (b) The Start3D command and useq, every word the firmware reads

**The 0x24 handler (proven, fw 0xe756; r4 = entry+4 after the first
`ldr [r4,#4]!` writeback).** Words the handler touches, beyond the two
register arrays:

| useq off | field | what the firmware does | Apple's value (kext `0x404e0..0x40548`) | ours |
|---|---|---|---|---|
| +0x14 / +0x18 | *(cmd+0x860) / *(cmd+0x864) | partial-render words; either nonzero → helper `0x2760(cmd, …)` at `0x1018e` | 0 (kext init zeroes cmd+0x860 at `0x900`) | 0 ✓ |
| +0x1c | cmd+0x890 skip ptr | seq ≥ cancel (u64 at +0x68 vs the pointer at +0x70) → **\*skip = 1**; \*skip re-read at the end | cmd+0x890 | ✓ |
| +0x0c | PM slot | `[slot+0xb8] != 0` → the skip path (no kick); passed to the PM-load helper with r1 = 1 (call `0xe810`) | PM slot | ✓ |
| +0x28 | cmd[+0xc] context id | **RGX 0x10210 = ((useq+0x28) << 8) \| (useq+0x30 & 63)** (`0xe7d8`) | cmd[+0xc] | 0 ✓ (our context id is 0) |
| +0x30 | kext field `[[obj+0x248]+4]` | 0x10210 bits 5:0 | `[[obj+0x248]+4]` — value **unknown** | 0 — the TA analogue (useq+0x24 → 0x10208 bits 5:0) is device-proven inert (draw13), so [static: inert] |
| +0x34 | kext obj+0x7f8 | helper `0x177b4(0, value)` (`0xe7e4`): a **PPP/ISP state version tag** — if the value equals the saved one the helper returns; else RGX **0x4610 = 1** (kind 0; the TA path writes 2) and it polls RGX **0x4618 & 1** for the handshake | **-1** (kext init `0x1228` writes -1) | 0 — benign: the helper only compares against its saved value, so a constant is as good as -1 after the first job |
| +0x38 | kext byte obj+0x794 | if != 0 **and** the partial words are nonzero → the defer path | byte obj+0x794 | 0 ✓ (unread when the partial words are 0) |
| +0x40 | cmd[+0x8ac] token | trace/skip-path helper arg only (orred << 12) | cmd[+0x8ac] | 0 — unread on the normal path |
| +0x48 | cmd+0x748 | **first word of an inline register-restore block**: != 0 → helper `0x10c26(cmd+0x748, cmd[+0x8b4], channel)` | **0** (kext init `0x8f8` zeroes cmd+0x748) | 0 ✓ |
| +0x54 | kext byte obj+0x791 | **RGX 0x15028 = (useq+0x54 == 0) ? 6 : 3**, written twice around RGX 0x15000 = 0, 1, 2 (0x1502c = 0) (`0xe9c6..0xe9ee`) | byte obj+0x791 — an **accumulated event bitmask** (`0x1aad8`, `0x1afa4`: `orr` of `1 << [x+0xe0]` bits), so **Apple can submit with it nonzero** | 0 → 0x15028 = 6. **Untested: `--s3d-flags 1` (+0x54 = 1 → 0x15028 = 3) exists in the kernel already** |
| +0x64 | cmd[+0x8b4] | trace helper arg; second arg of the `0x10c26` block call | cmd[+0x8b4] = seq | seq ✓ |
| +0x20 / +0x24 | channel / cmd | channel → the per-unit record +0x20; cmd → the `0x2760` partial helper | channel / cmd | ✓ |
| +0x10 | units+8 | the per-unit record base: `unit_state[unit] +0x00 = 0, +0x10 = 0, +0x18 = 1 (3 if *(cmd+0x860) != 0), +0x20 = channel` (`0xea92..0xeab8`) | units+8 | ✓ |
| +0x2c, +0x3c, +0x44, +0x4c, +0x50, +0x58..+0x60 | kext fields | **never read by the 0x24 handler** | vtable `[obj+0x58]+0x118()` return / obj+0x854 / (obj+0x8a8 != 0) / cmd+0x8c0 / byte obj+0x792 / obj+0x8c0-flag, 0, (byte obj+0x850 == 2) | 0 — inert for Start3D [static] |

**The cmd+0x748 block = the fragment context-restore block (proven, fw
`0x10c26`, called from the handler at `0x1017c` and from `0x1010a`).**
The block is inline in the command page: word 0 gates it (Apple writes 0
there), +0x04..+0x10 → RGX **0x16100..0x1610c**, **+0x108/+0x10c → RGX
0x14658/0x1465c**, **+0x110/+0x114 → RGX 0x14610/0x14614**, then RGX
**0x1038 \|= 0x10**. So:

- **0x14658 and 0x14610 are per-context saved/restored fragment
  registers** (u64 pairs with 0x1465c/0x14614), restored from the
  command page — not draw configuration. The -110 on nonzero via the
  R32 array is a real hardware sensitivity, but Apple's only writer of
  nonzero values would be this block, which Apple zeroes (`0x8f8`).
  That answers "what else Apple sets when they are nonzero": **nothing,
  on any path we can see** — the counterpart the M1 hang hinted at is
  the restore block, and Apple leaves it dormant.
- The A11 cross-check: the G11 kernel's R32 tail is `{0x1f, 0, 0, 1, 0}`
  (5 constants, `rn_frag`) where the G10's array ends at `{0x1f, 0, 0}`;
  the G11's extra `1` sits at index 15, beyond the G10's 15-word array —
  consistent with Apple's G10 writing 0 to both registers.

**The microsequence around Start3D (proven, kext).** Apple's fragment
queue stream is Start3D 0x24 (0x74), wait 0x201, **op 0x05 RGX 0x10a10 ←
0x10** (kext `0x40ea8`), **op 0x0b poll RGX 0x15030 until (v &
0x800001ff) == 0x800001ff** (`0x40ec4`), Finalize3D 0x25, End — the two
extra entries run *after* the wait, so they cannot gate the FS launch
(our kernel already omits them, noted in its comment). Finalize3D (kext
`0x405b0..0x40634`) matches the KB's layout; the 0x26/0x27 path fills the
same register fields 0x50 lower (r32 array at cmd+0x360, rodata
`{0x360, 0x18}`).

### (c) Who writes ISP state record +0x0c (`0x40000`)

**The firmware builds it (proven as a firmware-internal word; static as
the record source).** At fw `0x5650..0x56d6` the firmware assembles a
control word and stores it at device-state +0xBC20 (`r8 = [global
0x8E424] + 0xBC1C`, store `[r8+4]`):

    bit 8  = job-state +60  bit 0
    bit 9  = job-state +64  bit 0
    bit 10 = job-state +184 != 0
    bit 16 = job-state +284 bit 0
    bit 17 = job-state +288 bit 0
    bit 18 = job-state +296 (0x128) != 0

(the job state is the firmware global at `0x5D520`). For our plain draw
every source bit is 0 except bit 18, giving **exactly 0x40000** — the
constant M1 measured. So:

- The +0x0c word is **not** any host-programmed register or PPP word: it
  does not follow our ISPCTL (M1: invariant across 0/0x10000/0x40000/
  0x50000), and no `#0x40000` immediate store exists anywhere else in
  the firmware (only `0x28b2`/`0x56d2` OR-in bit 18, both in
  control-word builders).
- **Apple's value is the same 0x40000** — the record is written by
  Apple's own firmware, which is the binary we disassembled. There is no
  host knob behind it (the job-state bits come from the dispatch path,
  not from a Start3D/TA field we can set — the copy at fw `0x393c`
  (`state+0x128 ← source+0x1c`) is the nearest producer found; its exact
  driver is **unknown**).
- Reading: bits 16/17/8/9/10 are the *live* part of the G10's fragment
  control (cf. G11's ISPCTL bit 16 = scissor enable — device-tested
  inert through *our* +0x10 word at 0x10000/0x50000, but the firmware's
  own +0x0c word is a second control plane we cannot reach).

### (d) The A10 cross-check

The A10 renders a full triangle with the fragment stage (RENDER.md
"First rendered triangle", `pvr-tri.c frag_stream`). Its 3D registers,
mapped to the G10 slots (by function; the A10 block order differs):

| A10 register | A10 value | G10 counterpart | ours | verdict |
|---|---|---|---|---|
| 0xf18 ISP_MTILE_SIZE (32[0]) | 0x00040004 | r32[8] 0x16038 | 0x00040004 | match |
| 0xf80/0xf88 ISP_BGOBJDEPTH/BGOBJVALS (32[1]/[2]) | 1.0f / 0x300 | r32[10]/[11] 0x15300/0x15308 | 0 / 0 (bit 9 set in bg runs) | A10 needs 0x300 for its background object; ours proven = the bg enable, not an FS gate |
| 0x6d0 (32[4]) | 0x1f | r32[12] 0x15358 | 0x1f | match |
| 0x618/0x620/0x628 EVENT_PIXEL_PDS_CODE/DATA/INFO (32[5..7]) | EOT PDS | r32[0..1] 0x15378/0x15380 (2 words — the ESL pair replaces PDS code/data) | EOT pair | shape matches; the A10's third word (INFO 0x402) has no G10 slot |
| 0xf38 ISP_CTL (32[8]) | 0x21000f (4-byte pixels) | **no G10 3D-register counterpart identified** — the G10's ISP config lives in the PPP fragment-control word (+0x10) and the firmware's own record word (+0x0c) | — | [unknown] if the G10 kept an ISP_CTL register we leave it 0 |
| 0x3e00/0xfd8/0x4070 (32[9..11]) | 0x408 / 4 / 0xf9 | r32[9] 0x11f70 (tib) = the only positional match | 0 (A10 4; device-tested 2 inert) | weak mapping |
| 32[12..17] line rasterisation | tan15/W, tan60/W, 16W | r32[2..7] | the six floats | match |
| 0xfa8 (64[0]) | 0x88 sample positions | r64[3] 0x10018 | 0x88 | match |
| 0xfb0/0xfb8 ISP_SCISSOR/DBIAS_BASE (64[1]/[2]) | **0** | r64[4]/[5] 0x15108/0x15100 | 0 | **the A10 renders with these 0** — base 0 is not fatal on this family |
| 0xfc0 + pipes (64[3]/[4]) | 0 | no G10 slot identified | — | n/a |
| 0xf48 ZLSCTL, 0xf50..0xf68 load/store (64[5..9]) | 0 | no G10 slot identified (the G10 array has no ZLS/depth words; r64[7]/[8] are G13's AuxFBInfo/size) | 0 | the G10's ZLS config must come from elsewhere (the record's +0x20.. run is the candidate — undecoded) |
| 0xf28 ISP_RGN (64[10]) | 0x14 | r64[17] 0x16048 | 20 (= 0x14) | match |
| 0x6a0..0x6b8 PDS_BGRND0..3 (64[11..14]) | bg pair | r64[1]/[2] 0x15368/0x15370 (moved) + r64[12..15] (desc+0x5e0/0x5f8, the second copy) | bg pair set | the bg program runs [device] |
| 0xf30 ISP_AA (64[15]) | 0 | no G10 slot identified | — | n/a |
| 64[16..27] per-cluster | 0 / 0x1d3 | per-unit R64[19+i] → 0x11890 | base\|2\|1 | both nonzero |
| 0xfd0 (64[28]) | 0 | r64[18] 0x10038 (flags, = 0 for 1 sample) | 0 | match |

**What the A10 proves:** a Rogue-family ISP launches the fragment path
with scissor/dbias bases 0, ZLSCTL 0, no depth/stencil, ISP_AA 0 — every
"we leave it 0" above is also 0 on a working chip, except the A10's
bgobj pair (which is the background object, not the FS) and its
ISP_CTL/0x3e00/0xfd8/0x4070 constants whose G10 counterparts we have not
found. **The A10's working draw therefore does not flag any G10 register
we program as the blocker.**

### (e) Ranked conclusion — what can still gate the FS launch

Everything in (a)–(d) is now either Apple-exact, device-proven inert, or
0-also-on-the-working-A10. The remaining suspects, best first:

1. **The per-tile primitive walk never reaches a primitive.** [hypothesis,
   from the device picture] The bg/EOT programs are per-tile and run; the
   FS is per-primitive and never does. The ISP reads the tile's control
   stream through the region headers, whose binned entries carry 32-bit
   pointer fields we have not resolved (entry 16 = 0x20, entry 17 =
   0x08000000, fifth session §(c2)). If those fields do not resolve into
   the PM pages, the ISP finds no primitives and launches nothing — with
   no fault, exactly what we see. *Test (read-only): dump ≥0x100 bytes of
   region headers and the pages at the mlist entries after a binned run;
   check whether entry 16's 0x20 / entry 17's 0x08000000 resolve into the
   SIPF2 pages at pb 0xd7/0xe2 (byte-, 4- and 64-byte units).*
2. **The ISP state record's +0x1c..+0x44 run is undecoded.** [static] It
   follows the control/face/stencil words, shifts with the stencil
   presence, and looks like tiler-computed per-tile/per-primitive state
   (possibly the ZLS/visibility config, since the G10 3D array has no
   ZLS slots at all — see (d)). *Test (read-only): dump the record for
   `--draw 6` and with two binned tiles vs one; the words that move are
   per-primitive, the rest is config.*
3. **RGX 0x15028 = 6 vs 3 (useq+0x54, the kext's obj+0x791 bitmask).**
   [static, proven firmware effect] The one Start3D entry word with a
   proven register effect that we have never exercised: Apple's bitmask
   can be nonzero at submit time, and the firmware then writes 0x15028 =
   3 instead of 6 around the 0x15000 = 0,1,2 sequence. *Test:
   `--s3d-flags 1` (kernel flag 512, already merged) — non-hanging by
   construction.*
4. **f32[9] (0x11f70, tib) at the A10's value 4.** [static] Device-tested
   only at 2 (draw21, inert); the A10's working draw uses 4 and the G11
   computes it from the utile/sample size. *Test: `--f32 9=4 --count`.*
5. **The G11-exact combination, minus the hanging f32[13].** [static]
   f64[7] = 0xc000, f64[8] = h<<32\|w, r32[11] = 0x300, real scissor/dbias
   buffers, `--vcounts 0,0` — each piece tested inert alone (25-1/25-2,
   T1, T2, bg runs), never together. *Test: one combined run, `--count`.*
6. **0x14658/0x14610 via the context-restore block — do not re-test by
   the R32 array.** [proven not the blocker] Apple writes 0 through every
   path we decoded; the -110 is the hardware reacting to a value Apple
   never sends. If it is ever probed again, it must go through the
   cmd+0x748 restore block (fw `0x10c26`: block +0x108/+0x10c →
   0x14658/0x1465c, +0x110/+0x114 → 0x14610/0x14614, then RGX 0x1038 \|=
  0x10) — which needs the new S3D2 fragment-command overrides (D2) — and
   ranks last per the safety rules.

Not suspects (new proofs this round): the fragment block and its ESL
pointer (in the record, correct), the face/stencil words (G11 no-depth
encoding), the whole R32 array and r64[0..3], [6], [10], [16], [17], [18]
(Apple-exact), r64[4]/[5] = 0 (A10 parity + device-tested), the varying
counts (device-tested), OUTSEL bit 16, the fragment presence 0xc0, the
tib bits, the missing op-5/op-0xb tail entries (post-wait), and the
Start3D useq words the handler never reads (+0x2c/+0x3c/+0x44/+0x4c/
+0x50/+0x58..+0x60).

## FIRST FRAGMENT SHADER LAUNCH (2026-12-05, draw28–29)

**The FS runs for a binned triangle.** The fix is **0x15308 (f32[11],
Rogue `ISP_BGOBJVALS`) bit 8 = `mask`**: the background object's mask
value. With mask = 0, no pixel ever reaches fragment shading. Bit 9
(`enablebgtag`) was already known as the bg-program enable. The A10 uses
0x300 (both bits), and handback 6's T5 carried `--f32 11=0x300`.

Base: `--frag-regs --frag-bufs 16 --bg-eot --progs --geom --r16-mtile
--post-compute --vs0 3 --vdm-state 0x48004000,2,4 --frag-prog 2 --count
--ppp apple` + `--f32 11=0x300` (or `0x100`). 10 runs, no hangs, 32.5 °C.

| run | change | FS lin_id hits | bg / EOT |
|---|---|---|---|
| 28-1..5 | handback 6 T1–T4 (dump, `--draw 6`, small tri, `--s3d-flags 1`, `--f32 9=4`) | 0 | 2/2 (1/1 small tri) |
| 28-6 | T5: scissor + vcounts + f64[7]/[8] + **f32[11]=0x300** | **1024** | bg 0, EOT 2 |
| 29-1 | full-screen tri, `--f32 11=0x300` only | **1024** | bg 0, EOT 2 |
| 29-2 | same, with rasterizer discard on (`0x4800c040`) | 0 | 1/1 |
| 29-3 | tri (0,0),(1,0),(0,1), `--f32 11=0x300` | **496** = 0+1+…+31, a triangle: row y has y pixels (indices 32, 64–65, 96–98, …) | 1/1 |
| 29-4 | full-screen, `--f32 11=0x100` (mask only) | **1024** | bg 0, EOT 2 |

Reading:
- The FS shades exactly the covered pixels of a 32×32 tile. sr51 (the
  `lin_id` probe) is the pixel index in the tile.
- **Hidden-surface removal works:** the background program is skipped on
  tiles the opaque full-screen triangle covers completely, and still runs
  on the partly covered tile of the small triangle.
- The handback-6 decode (0x14658/0x14610 = 0 on Apple's side,
  `--s3d-flags`, tib) was right that those were not the gate. T6 (S3D2)
  is unneeded and was not run.

**The G10 fragment recipe so far:** the PPP blocks of `--ppp apple`
(fragment block presence 0xc0), VS token 0x48004000 (discard off), and
3D register **0x15308 = 0x300** (mask + bg tag). TA 0x10140 and 3D
0x10038 must match (0/0).

Next: the FS writes colour to the tilebuffer, and the EOT program stores
the tile to a render target (the A10's "3584 clear + 512 triangle
pixels" check). Then varyings, then Mesa.

## FIRST VISIBLE TRIANGLE (2026-12-05, draw30–35): level 1

A 64×64 GPU-rendered triangle shown on the phone's desktop. The A11 GPU
does the vertex shading, binning, rasterisation and per-pixel fragment
shading. Two shortcuts remain:
- the FS stores its colour straight to a linear image in memory, without
  the tilebuffer or an EOT store;
- the CPU turns the image into a PNG, and Firefox shows it on the labwc
  desktop.

**Fragment special registers** (draw30, `--frag-prog 3 --fs-sr …`, small
and full-screen triangles):

| sr | value in the FS |
|---|---|
| 0 | tile column (0/1 at 64×64) |
| 1, 2 | 0 here (tile row is 0 in these runs; sr1 = tile row is a hypothesis) |
| 48 / 49 | pixel x / y **within the 32×32 tile** |
| 51 | pixel index within the tile (y·32 + x) |
| 52, 58 | 2-bit sample/quad lane pattern (0–3) |
| 53 | pixel index / 4 (quad index) |
| 59 | constant 4 |
| **80 / 81** | **pixel x / y in the render target** (G13 thread_position_in_grid) |
| 50, 56, 57, 82 | 0 |

**The image path** (`--frag-prog 4 --img W,80,81`):
- the FS computes `index = (y << log2 W) + x` with doubling `iadd`s;
- it stores `0xff000000 | y << 8 | x` to a 1 MiB image BO at general
  heap + 0x400000;
- `--img-out` saves it.

New assembler form: `iadd d, s1, s2` (register + register; encoding
identical to `tools/g10p_isa/asm.py`). The 64×64 run wrote 1352 pixels
over all four tiles, about the area of the (-0.8,-0.8)/(0.8,-0.8)/(0,0.8)
triangle.

**Display:** under the labwc desktop, `/dev/fb0` writes are invisible (the
compositor owns KMS). `tools/g10p_img2png.py` makes a PNG, and opening it
in a window works: `sudo -u tablet env WAYLAND_DISPLAY=wayland-0
XDG_RUNTIME_DIR=/run/user/1000 firefox --new-window file:///tmp/gpu-show/index.html`.
`device/g10p-blit.py` (fb0) works only on the text console.

**Larger targets are not solved yet** (`--rt W` scales PPP_SCREEN,
TE_SCREEN = tiles−1 per axis, the region clip, the viewport and the
line-rasterisation floats):

| run | W, change | shaded area |
|---|---|---|
| 32-128 | 128, nothing else | only x 0–63, y 0–63 (tiles (1,0)/(1,1) parts) |
| 32-256 | 256 | nothing (fragment job completes) |
| 33-3 / 34-2/3 | 128 + TE_MTILE1/2 = 0x202018 (n = W/16), ± f64[17]=80, ± R32[7]=32 | x 32–63, y 16–31 and 64–95: more, still partial |
| 33-1 / 34-1 | 128 + TE_MTILE + f32[8]=0x80008 (± f64[17]=80) | back to the 64×64 pattern |
| 33-2 | 128 + f32[8]=0x80008 alone | **fragment job -110** (recovers) |
| 34-4 | R32[7]=32 alone | no change |
| 35-1 | + f64[8]=0x8000000080 | no change |

The dump at 128 shows the TA binning correctly. Non-empty region headers
appear in several tile rows (the region row stride is 0xa0 = 32 five-byte
entries), and the 16-entry mtile array is
`{k << 24 | 0x28·m, 0x08001700 + row}`. The fragment side walks only some
tiles, so the 3D-side tile walk (macrotile size, region layout, mtile
array) needs Apple's exact size formulas. This is handover #7, item A.

## Render targets, tilebuffer output and varyings (offline, 2026-12-05, seventh session)

Offline only (no device access). Sources: the G10P kext `__TEXT_EXEC`
disassembly (`/home/doug/Known Good State/firmware/GPU/g10p_exec.asm`,
cited as kext `0x…`), the kext `__TEXT` rodata (`AGXG10P__TEXT.bin`,
kext `__TEXT+0x…`), Apple's driver shaders (`ds-g10p/*.g10p-o`, 94 objects,
decoded with `tools/g10p_isa/disasm.py` + the local Apple-encoding table),
Mesa 4.4 G11 diffs (local scratch, not committed), and this tree's own
tools. Labels: **[proven]** = read out of code/corpus bytes; **[static]** =
from the disassembly, arithmetic verified; **[corpus]** = read from Apple's
shader objects, never executed; **[device]** = this tree's earlier logs;
**[hypothesis]** = inference, unverified. No Apple bytes were committed.

### 1. Render-target geometry, derived (kext 0x43f60 TA side, 0x43c88 3D side)

Both functions take the TA object in x0 and fill RT+0xb0..RT+0x110 (the
"RT" region of the TA object; the handover's per-draw fields). D =
`[x0+0x40]` = packed {W, H}. With 32×32 tiles, 1 sample, fx = fy = 1
(fx/fy = 2 iff the object's tile-size word `[x0+0x90]/[+0x94]` == 16, i.e.
16-px tiles) **[static, kext 0x44064..0x4407c]**:

| field | formula (W, H pixels) | 64×64 value | device reg |
|---|---|---|---|
| tx, ty | ceil(W/32), ceil(H/32) | 2, 2 | — |
| n_x, n_y | **3 + ceil(tx/4)**, **3 + ceil(ty/4)** | 4, 4 | — |
| PPP_SCREEN `[ta+0x100]` | ((H−1) << 16) \| (W−1) | 0x3f003f | r32[3] |
| TE_SCREEN `[ta+0x104]` | ((ty−1) << 12) \| (tx−1) | 0x1001 | r32[4] |
| TE_MTILE1 `[ta+0x108]` | (n_x << 18) \| (n_x << 10) \| (3·n_x) | 0x10100c | r32[5] |
| TE_MTILE2 `[ta+0x10c]` | (n_y << 18) \| (n_y << 10) \| (3·n_y) | 0x10100c | r32[6] |
| mtile stride `[ta+0x110]` | n_x·n_y | 16 | r32[7] (0x14c80) |
| tile count `[ta+0x118]` | tx·ty | 4 | — |
| `[ta+0x10]` | 80·M, M = (fx·n_x)·(fy·n_y) | 1280 | — |
| `[ta+0x20]` | 5·M | 80 | f64[17] = 0x16048 **= ta+0x20 >> 2 = 20** [device] |
| f32[8] `[ta+0xbc]` | (fx·n_x << 16) \| (fy·n_y) | 0x40004 | 0x16038 |

Derivation of n: `v3 = 3 + ((D+31) >> 5)` (per axis), then
`n = 3 + (v3 >> 2)`; since floor((t+3)/4) = ceil(t/4), **n = 3 +
ceil(tiles/4)** per axis **[static, kext 0x44020..0x44040]**. The handover
#7 guess "(n<<18)|(n<<10)|(3n) with n = W/16" is **wrong**: n counts
macrotiles + 3, not pixels/16, and TE_MTILE1/2 use *separate* X and Y
values (identical only for square targets). The shift pairs come from
kext `__TEXT+0x8d0` = {10, 18} / `+0x8d8` = {18, 10} (X uses {18,10},
Y {10,18}; both orders appear, per lane) — this corrects HANDBACK's
"(10,14)/(18,22)" **[static]**.

All the device-known 64×64 values match: 0x3f003f, 0x1001, 0x10100c,
16, 0x40004, f64[17] = 20 **[device]**.

**Sample positions and tile mode** (`--geom` already models these):
`[ta+0xf0]` = tile mode: width bit (0x1000/0x2000 by `cmp #0x20`), height
bit (0x4000/0x8000), | log2(samples) via `clz` + rodata table at kext
`__TEXT+0xbb0` **[static, 0x44178..0x44198]**; 32×32 + 1 sample = 0xa000
[device]. `[ta+0xf8]` packs up to 16 nibbles: nibble k = low 4 bits of the
u32 at `ta+0x4c + 4k` (k = 0..15, with packed shift pairs up to +0x98)
**[static, 0x4407c..0x44150]**; 1 sample gives 0x88 **[device + A10]** —
consistent with sample 0 at (8, 8)/16 = (0.5, 0.5) (X and Y nibbles)
**[hypothesis]**.

**The six line-rasterisation floats** (`[ta+0xc0..0xd4]`, device
r32[2..7] spot / f32[2:8]) — computed with **f32 arithmetic** from the
constants 0x3e89309c = tan 15° and 0x3fddb3d9 = tan 60° **[static, kext
0x43db4..0x43e28]**:

| word | formula |
|---|---|
| [ta+0xc0] | f32(0x3e89309c) / f32(W) |
| [ta+0xc4] | f32(0x3e89309c) / f32(H) |
| [ta+0xc8] | f32(0x3fddb3d9) / f32(W) |
| [ta+0xcc] | f32(0x3fddb3d9) / f32(H) |
| [ta+0xd0] | f32(W) · 16.0 |
| [ta+0xd4] | f32(H) · 16.0 |

If W == 0 the W-column constants are 0x378930a3 / 0x38ddb3d7 / 0x48800000
(and the same for H == 0, each axis independently, kext 0x43e2c..0x43e60).
0x48800000 = 16·16384, so the fallback equals W = H = 16384 to within
1–3 ULP **[static]** (the constants are not bit-exact f32(16384) results,
so they were precomputed another way — **[hypothesis]**: f64 then
rounded). Note the division is f32, so `math.tan(15°)/W` in Python (f64)
can differ in the last bits from the kext value (e.g. 0x…0a3 vs 0x…09c
at W = 64).

**Worked table** (32×32 tiles, 1 sample; all values **[static]** from the
formulas above; f32 division done IEEE-exact):

| | 128×128 | 256×256 | 512×512 | 1080×1920 |
|---|---|---|---|---|
| tx, ty | 4, 4 | 8, 8 | 16, 16 | 34, 60 |
| n_x, n_y | 4, 4 | 5, 5 | 7, 7 | 12, 18 |
| PPP_SCREEN | 0x7f007f | 0xff00ff | 0x1ff01ff | 0x77f0437 |
| TE_SCREEN | 0x3003 | 0x7007 | 0xf00f | 0x3b021 |
| TE_MTILE1/2 | 0x10100c | 0x14140f | 0x1c1c15 | 0x303024 / 0x484836 |
| mtile stride | 16 | 25 | 49 | 216 |
| ta+0x20 = 5M (f64[17]·4) | 80 | 125 | 245 | 1080 |
| f32[8] | 0x40004 | 0x50005 | 0x70007 | 0xc0012 |
| tan15/W, /H | 0x3b09309c | 0x3a89309c | 0x3a09309c | 0x3982138a, 0x391255fc |
| tan60/W, /H | 0x3c5db3d9 | 0x3bddb3d9 | 0x3b5db3d9 | 0x3ad234f4, 0x3a6c7b92 |
| 16W, 16H | 0x45000000 | 0x45800000 | 0x46000000 | 0x46870000, 0x46f00000 |

Key consequence for the 128 experiments: **at 128×128 every one of
TE_MTILE1/2, the stride, f32[8] and ta+0x20 keeps its 64×64 value** (only
PPP_SCREEN, TE_SCREEN and the six floats change). The device runs that
changed f32[8] to 0x80008 (8×8 macrotiles) were therefore *wrong* values,
not a missing piece — n stays 4 up to tx = 4 (W ≤ 128), and only grows at
256/512 **[static]**. The
device's 16-entry mtile array at 128 matches stride = 16 ✓ **[device]**.
The remaining unknowns of the size-dependent set: the region-header array
size as a formula (the device saw a region row stride of 0xa0 = 32
five-byte entries at 128 **[device]**; candidate `f(region columns,
macrotile count)` — **unknown**), and `[ta+0x10]`/`[ta+0x138]` (80·M,
128·M — consumers not traced) **[unknown]**.

### 2. What the 3D side reads: the mtile array pointer (r64[16])

- The useq/geometry register page is filled by kext 0x44704 (x1 = useq
  page, x2 = the StartTA descriptor, itself filled from the TA object by
  0x5f5d0). The R64 half: useq+0x30 = 0/0x100/0x200 by byte desc+0x850;
  +0x38 = 0x1e3ce5081e3ce508; +0x40/+0x48 = desc+0xcf0/0xce0; +0x50 (q0)
  = desc+0xd80 (tile mode \| log2 samples pair); +0x60 (q0) = desc+0xc48;
  +0x70 = 1; +0x78 = desc+0xc08; **+0x80 = [desc+0xba8] & ~0x3**
  **[static, kext 0x44704..0x44768]**.
- useq+0x80 = R64[16] = device 0x16040. The device tag sweep showed
  r64[16] is the only unknown-read register (read fault before the ring
  consumer moves; r64[1..15], [17], [18] and the region headers never
  read before the stall) **[device, frag8..11]**.
- So: **yes — the TA-written mtile array (base+MTILE, written by the TA at
  EOT) is all the 3D side reads of the size-dependent structures**; it is
  handed over as a pointer through R64[16], sourced from TA-object field
  +0xba8 (via the descriptor at +0xba8) **[static + device]**. The device
  script sets it with `--r16-mtile` / `--sta 0x40=base+MTILE` **[device]**.
- Corroborating copies: kext 0x1894 stores `[ta+0xb0]` → desc+0x7b0 and
  `[ta+0x20]` → desc+0x7b8; kext 0x40b60..0x40b74 copies desc+0x7b0 →
  (downstream)+0x80 and desc+0x810 → +0xe8, and desc+0x810 is a resource
  GPU VA (vtable +0x98 call at 0x1990) **[static]**. desc+0x7b8 holds
  ta+0x20 = 5·M unshifted; the device's f64[17] = 20 = (5·M) >> 2, so the
  >>2 happens in the firmware's useq build **[hypothesis]** (A10's
  ISP_RGN = 0x14 = 20 at its size matches).
- The r32 half of the same fill: useq+0x3b4/+0x3b8 = rodata pair
  {0x20000, 0x88} (kext `__TEXT+0x8f0`, TE_PSG + sample positions);
  +0x3bc = (byte desc+0xcd2 << 3) \| byte desc+0xcd8 \| 0x2 \| (0x800 if
  the +0x770/+0x774 words are set) (PPP_CTRL); +0x3c0 (q0) = desc+0xd90 =
  {PPP_SCREEN, TE_SCREEN, TE_MTILE1, TE_MTILE2}; +0x3d0 = desc+0xda0 =
  mtile stride **[static, kext 0x4476c..0x447cc]**. This is the device
  r32[0..7] = 0x14c64-area block; device 64×64 values all match **[device]**.

### 3. Tilebuffer output: what Apple's own programs do (ds-g10p corpus)

The 94 ds-g10p objects each hold one small entry stub (the `__text`
section is 6 bytes) plus the real body up to the metadata; the body ends
at a `08 01` stop. Decoded with `tools/g10p_isa/disasm.py` + the local
Apple table (all **[corpus]**):

- **89__agc.background and 59__agc.eot are stop-only** (one `08 01`).
  Already known **[corpus + device frag4/7]**: a stop-only ESL is a valid
  background/EOT program.
- **`agc.main.constant_program`** (05/06 + the `.cfg` variants 04/41/92)
  are tiny kernels that load background/config words with the uniform-base
  load (`load rX, duN, …`) and store them to **sequential uniform-register
  slots** with the 4-byte family **a4495** (`42 … 10`: o1 = u-slot,
  o2 = source register, o3 = 0x10 32-bit / 0x00 16-bit) and its 16-bit
  sibling **a4496** (`02 … 10`). Example (05, function 1): load 1 word,
  then a4495 u26 ← r1, a4496 u30 ← r2l, a4495 u28 ← r0, stop. This
  confirms the ISA KB's "a4495 = store to uniform register" guess
  (Addendum 12) **[corpus]**.
- **65__agc.background (the background uber, ~170 KB)**: a preamble
  repacks the background descriptor words (du0 offsets 49/4/6/…) into
  uniform regs u8..u16, then a large exec-mask dispatch
  (a826 `else_fcmp` / a628 `pop_exec` / a573 `jmp` / a2311 `if_icmp` on a
  format key in r13). The per-render-target work is the pair
  **a6223** (10-byte, o1 = 0x8000_0000_0000_mask \| flag with mask
  1/3/7/15 = R/RG/RGB/RGBA at bits 7..10, flag 0x04 at bit 2; o2 = 0x4,
  o3/o5 = registers) + `wait a` + **a4301** (6-byte, o1 = (hi<<4)\|lo with
  lo ∈ {2,4,5,6,7,a}, hi ∈ {1,3,4,5,6,7,8,9,d,f} — a format/type pair).
  Mesa's G11 comment ("background and fragment programs write with image
  stores; the end of tile program does nothing") says this pair is the
  **image store** path; a6223 vs a4301 as store vs per-format companion is
  **[hypothesis]** (data flows into a6223's o3 register from the dispatch;
  a4301 always follows its wait).
- **01/34/47/64__agc.eot (the EOT uber, 46 KB, one function ending in a
  single stop)**: **no 0x45-family store and no a6223 at all**. The body
  is exec-mask dispatch over format keys (0x1a0..0x1b4, 2306..2314, …)
  plus the 6-byte family **a2767** (`71 … 74`: o1 = 0x7, o2 = 16-bit
  register, o3 = component index 0..15, high field = a per-format size
  code: 0x280/0x480/0xa40/0x1080/0x1880/0x1a80), each guarded by
  `if_icmp component == k`. 1428 a2767 in one kernel. Reading: the EOT
  uber exists for per-component format conversion cases; **the plain
  end-of-tile TIB→memory write is not a shader store** — it is the
  fixed-function store configured by the image descriptor, consistent
  with (a) A10, whose EOT is a PDS program pointing at an image
  descriptor, and (b) Mesa G11: "The block store encoding is not known,
  so background and fragment programs write with image stores and the end
  of tile program does nothing" **[corpus + static + Mesa-G11 comment;
  the a2767 = TIB access reading is hypothesis]**.

**Image descriptor** (the store target's description): A10's EOT image
descriptor at R13+0x58 = `fb05050a 00007e01 8000a000 80000000` (+ zero
words): word 0/1 = format/dimension, words 2+3 = one 64-bit address field,
encoded (VA >> 1) with bit 63 as a flag; the capture's 0x8000a000 =
0x1_00014000 >> 1 (the render target), and a second, zero address caused
the A10's harmless VA-0 write **[device + A10 KB, RENDER.md 627–650]**.
G11's PBE descriptor (Mesa 4.4 `genxml` diff, 24 bytes) is laid out
differently: Dimension 3b@0, Layout 2b@3, Channels 7b@5, Type 3b@12,
swizzles 2b each @15–21, Width 14b@23 (−1), Height 14b@37 (−1), Samples
2b@56, Mode 2b@59, Buffer 36b@64 (address >> 4), Level 4b@100; G11 word 0
sits "a bit lower than on G13". The A10 words do **not** decode under the
G11 positions (width would read 511 for a 128-wide target), so the G10P
descriptor layout is neither exactly — **unknown**, to be taken from a
G10P capture or AGXMetalA11's PBEStateEncoderGen5 (the G11 comment cites
`PBEStateEncoderGen5<kAGXRevG11>::StateFields`, the same encoder family
AGXMetalA11 ships) **[static/hypothesis]**.

**Tilebuffer configuration, cross-checked:**

- G10P device: r32[9] (0x11f70) = the tib word, expected
  ⌈utile_w·utile_h·samples·sample_size_B / 2048⌉; ours is 0 and =2 was
  device-tested inert (draw21) **[device]**.
- G11 fragment block word 1 (Mesa 4.4 `agx_g11_encode_ppp`): the Counts
  word with **bits 15..31 = the tilebuffer words the shader writes, set
  all-ones (17 bits) whenever the shader has a tilebuffer**
  (`agx_g11_tib_size_B` non-zero); presence word 0 = 0x180 (vs G10's
  device-proven 0xc0, draw18); word 2 = USC words \| regs
  (`(DIV_ROUND_UP(nr_gprs,16)&15)<<2`); word 3 = varyings table; word 4 =
  CF binding count **[static, Mesa diff]**.
- G11 `agx_usc_shader_g11_frag` (the LoadShader word): bytes per pixel in
  8-byte units at 35:32 (= sample_size_B/8), tile layout at 31:26 (47 =
  32×32, 63 = 32×16, 54 = 16×16), tile bytes in 256-byte units at 23:16,
  "has tilebuffer" bit 8; sample_size_B = 0 without a tilebuffer; G11
  tilebuffers are single-sampled **[static, Mesa diff]**.
- G11 counts when the tilebuffer spills: textures += 2·rt_count,
  samplers = 16 (RT descriptors are copied into the texture/sampler state;
  G11 has no bindless) **[static, Mesa diff]**. G10P's analogue for our
  stub (f32[9] = 0, no spill) is untested beyond draw21 **[unknown]**.

### 4. Varyings for one vec4 (OUTSEL, counts, FS read) — short form

- Vertex write side is solved and device-proven: `st_var rS, slot[, last]`
  (KB §1a; 4-byte op, byte 0 = 0x01/0x81, bits 10–15 = 2·reg, bits 16–20 =
  slot). One vec4 = four st_var ops, slots 0..3, w = 1.0 **[corpus +
  device draw05/06]**.
- PPP side for the same: OUTSEL block (header 0x20000) with
  vertex-size/varying words; G11's OUTSEL word =
  `uvs->osel.opaque[0] | fs_osel | bit16`, point size = (psiz word + 1) at
  bits 31:24 (0 = not drawn), emitted as the 2-word block
  `{bit17, osel}` **[static, Mesa diff]**. G10's exact OUTSEL encoding for
  one vec4 beyond what draw04a already used (outsel vtxsize 4) —
  **unknown**.
- Varying counts (cmdbuf.xml "Varying Counts", 4 bytes): smooth/flat/
  linear, 8 bits each at 0/8/16 **[static, Rogue-order]**; the G11
  fragment block carries the varyings *table pointer* at word 3, and a
  zeroed table changes nothing on G10 (draw19) **[device]**.
- FS read side (iter/ldcf): **not decodable from ds-g10p** — its fragment
  mains are 6–14-byte utility kernels (00 = mov16 + one 0x45 store to a
  uniform-base pointer + stop; 03/14 = uniform-register shuffles). The
  948-object iOS fragment corpus used in earlier sessions is not on this
  machine any more. FS varying read encoding stays **unknown** (the
  fragment job has never got past the macrotile walk on device, so this
  is not the blocker).

### 5. Ranked plan (what to try on device, in order)

1. **128×128 with the correct, unchanged macrotile values** (they are
   identical to 64×64 — §1): `--rt 128 --geom` plus the §1 PPP_SCREEN/
   TE_SCREEN/f32[2:8] updates (now automatic via `--rt-apple 128,128`).
   If the fragment job still shades only part, the blocker is the
   3D-side macrotile walk config, not the geometry numbers.
2. **r64[16] = base+MTILE from the start** (`--r16-mtile`): the only
   pointer the 3D side dereferences pre-stall; make sure the TA's EOT
   mtile output and R64[16] point at the same 0x10000 region
   (16 mtile entries at 128 = stride 16 × 8-byte entries — compare the
   device dump's `{k<<24 | 0x28·m, 0x08001700+row}` shape).
3. **Region-header array size**: try sizing RGN from the device observation
   (row stride 0xa0 = 32 entries × 5 B) scaled with n_x/n_y
   (`(3·n + …)` candidates), not with tx/ty.
4. **f64[17] = (5·M) >> 2 and [ta+0x10]/[ta+0x138] consumers**: trace
   kext xrefs of ta+0x10/0x138 to see what eats 80·M / 128·M before
   guessing values for them at 1080×1920.
5. Only after the fragment job completes: EOT store to the image BO
   (`--eot-store`, §D3) with the descriptor words from a real capture —
   the A10 descriptor shape (addr >> 1, bit 63) with G10P format nibbles
   from a4301's o1 corpus values is the first candidate.
6. FS colour write (`--frag-prog 5`): first G10P image-store attempt =
   the a6223 form (o1 = 0x8000_0000_0000_0f04 for RGBA, data in o3) —
   a one-instruction kernel, device-probeable exactly like the 14L probes.

## Handback-7 tests (draw36–43, device, 2026-12-05 late)

All on the TAJ2 module, 64×64 recipe unless stated (`--f32 11=0x300`,
PPP 0xc0, VS token 0x48004000, triangle (-0.8,-0.8)/(0.8,-0.8)/(0,0.8)).
No hang, no reboot, every fragment job completed, post-render compute
passed every time.

| # | test | result |
|---|---|---|
| draw36 | B1 `--eot-store 64` | **EOT runs once per tile**: 4 words at pixels (0,0), (32,0), (0,32), (32,32) — inside the EOT program sr80/81 = the **tile origin**, not a pixel. The EOT is the per-tile flush hook, not a per-pixel shader. |
| draw37 | B2 `--frag-prog 5` (a6223 RGBA image store) | job completes, **0 pixels** in the image BO, no MMU fault. a6223 does not write memory without a descriptor (or it writes the tilebuffer, which nothing flushes yet). |
| draw38 | A2 `--rt 128 --rt-apple 128,128` | identical to draw32: **650 px, all inside x<64, y<64**. The formula values are exactly what draw32 already ran (n = 4 at 128), so the registers are exonerated at 128. |
| draw39 | 128, tiny triangle in tile (3,0) (`--vs-pos 0.55,0.55;0.95,0.55;0.75,0.95`) | TA writes region entry **3**; 0 px shaded |
| draw40 | 128, tiny triangle in tile (1,3) (`--vs-pos -0.45,-0.95;-0.05,-0.95;-0.25,-0.55`) | TA writes region entry **49**; 0 px shaded |
| draw41 | B3 `--frag-prog 1 --eot-store 64` | same 4 EOT words as draw36 (`--eot-store W` replaces the EOT program, so this is not a fixed-function-store discriminator) |
| draw42 | C1 `--vcounts 1,0` (plan's `1,0,0` is a typo: the option takes C32,C16) | varying-counts block `{0xc0000, 1, 0}` accepted, FS hits identical, no hang |
| draw43a | A1 `--rt 256 --rt-apple 256,256` (TE_MTILE 0x14140f, stride 25, f32[8] 0x50005, f64[17] 31) | completes, **0 px** |
| draw43b | A1 + `--r32 7=20 --f64 17=25` | completes, **0 px** |

A3 (512) and A4 (1080×1920) were **not run**: with the 64×64 clip below
they cannot show anything new, and they are the moderate-risk ones.

**Findings:**

1. **The 3D side renders only the top-left 64×64 pixels, at every target
   size.** 128: shading is exactly the part of the triangle inside
   (0..63, 0..63); single-tile triangles at tiles (3,0) and (1,3) shade
   nothing; 256: the triangle does not touch (0..63, 0..63) and nothing
   is shaded. The post-job snapshot of the 50 status registers is
   identical at 64/128/256. Nothing in the kernel's 3D command template
   or the script holds a 64-size constant (checked).
2. **The TA's region-header layout is row-major, 4n entries per row**
   (5-byte entries, entry = y·4n + x): at n = 4 tile (3,0) → entry 3,
   tile (1,3) → entry 49, the big triangle → rows 0–3 cols 0–3; at
   n = 5 (256) the big triangle's rows start at entries 3/23/43/63/83 =
   a 20-entry row. So the TA does follow TE_MTILE n.
3. **The TA writes the mtile array from r32[7] (0x14c80):** entry k =
   `{k<<24 | (k·5·r32[7]/2) & 0x7f, 0x08001700 + ((k·5·r32[7]/2) >> 7)}`,
   i.e. offsets in 2-byte units, 0x80 units per "row" step. r32[7] = 16 →
   step 0x28 (80 bytes); 25 → 0x3e (124 bytes); 20 → 0x32 (100 bytes,
   draw43b). Always 16 entries (last has bit 31), whatever the size.
4. **At n = 5 the handback's stride n_x·n_y = 25 disagrees with the
   TA's own row layout (4n = 20 entries = 100 bytes).** At n = 4 both
   give 16, so the 64×64 evidence cannot separate them. Also note the
   G11 kernel (`rn_tiling`) uses tpm = ALIGN(⌈tiles/4⌉, 4), which keeps
   n = 4 up to 16 tiles (512 px), while the handback's G10 formula
   gives n = 3 + ⌈tiles/4⌉ (5 at 256). Neither fixes the 64×64 clip.
5. So the open question moved: **what makes the 3D walk stop at one
   64×64 block?** Candidates, none device-tested yet: the macrotile walk
   in the firmware's Start3D (fw side of 0x15378/0x15380 and the 0x10008
   tile-mode word; how it turns the 16 mtile entries into tile
   coordinates — the `0x08001700` second word and the `k<<24` byte are
   undecoded); a tile-count/extent the 3D side reads from the PM slot or
   the ISP state page; f32[8] = 0x40004 being in 16-px units (4 × 16 =
   64 — would explain the clip exactly, but G11 says utiles and Apple
   writes 0x40004 for 64×64); r64[8] in another encoding than
   height<<32|width (draw35 tried 0x8000000080).

## The 3D macrotile walk (offline, 2026-12-05, eighth session)

Offline only (no device access this round). Labels: **proven** = read out
of Apple's code with addresses (and cross-checked against Apple's own
upstream driver source on this machine); **static** = arithmetic/derivation
only; **hypothesis** = inference; **unknown** = not recoverable offline.

Sources: the kext `__TEXT_EXEC` (`agxg10p.asm`, cited `kext 0x…`) and its
`__TEXT` rodata (`AGXG10P__TEXT.bin`, kext `__TEXT+0x…`); the firmware
(`gfx.raw.dis`, cited `fw 0x…`); IMG's own upstream driver in
`~/linux/drivers/gpu/drm/imagination/` (`pvr_hwrt.c`, the same arithmetic
Apple's kext compiles to); the round-7 device logs (`draw36-43-logs/`); and
`~/.cache/g10p-re/rogue_cr.xml` / `rogue_ipf.xml` (Rogue register and
control-stream layouts).

### 1. The corrected macrotile formulas (proven)

**The round-7 n = 3 + ceil(tiles/4) was wrong.** Two independent sources
agree on the real formula:

- **The kext function at `0x43f60`** (`RT+0x40` = {W, H}, `RT+0x90/+0x94`
  = tile sizes for the f=2 sample check, `RT+0x48` = samples). The SIMD
  sequence `kext 0x43f70..0x44064` computes, per axis with `t` = tiles:
  `v1 = (t + 31)`, `v3 = 3 + (v1 >> 5)`, `v4 = 3 + (v3 >> 2)`, then
  `m = v4 & 0x07fffffc` — i.e. **`m = round_up(ceil(t/4), 4)`**. This is
  exactly upstream `pvr_hwrt.c` `info.mtile_x[0] = round_up(DIV_ROUND_UP(
  num_tiles_x, 4), 4)` (`~/linux/.../pvr_hwrt.c:274`).
- **`ISP_MTILE_SIZE`** (device `f32[8]`, RGX `0x16038`, G11 `0xf18`) =
  `m_x << 16 | m_y`, i.e. the macrotile **width in tiles** (`x` at bit 16,
  `y` at bit 0) — `pvr_hwrt.c:94..126` (`ISP_MTILE_SIZE_X/Y_SHIFT` = 16/0).
  At 64×64 it is `0x00040004` ✓ device.
- **`TE_MTILE1`/`TE_MTILE2`** = `m<<18 | 2m<<9 | 3m` per axis
  (`pvr_hwrt.c:321..327`; `2m<<9 == m<<10`). So the three fields are
  `m, 2m, 3m`, **not** `n, n, 3n`.
- **`mtile_stride`** (`r32[7]`, `0xc20`) = `m_x · m_y` (`pvr_hwrt.c:300`).

Worked table (all **[proven]**, 32×32 tiles, 1 sample; device reproduces
every 64/128/256/512 row):

| | 64×64 | 128×128 | 256×256 | 512×512 | 1024×1024 | 1080×1920 |
|---|---|---|---|---|---|---|
| tiles x,y | 2,2 | 4,4 | 8,8 | 16,16 | 32,32 | 34,60 |
| **m** x,y | **4,4** | **4,4** | **4,4** | **4,4** | **8,8** | **12,16** |
| TE_MTILE1 (X) | 0x10100c | 0x10100c | 0x10100c | 0x10100c | 0x202018 | 0x303024 |
| TE_MTILE2 (Y) | 0x10100c | 0x10100c | 0x10100c | 0x10100c | 0x202018 | 0x404030 |
| stride `r32[7]` | 16 | 16 | 16 | 16 | 64 | 192 |
| f32[8] `0x16038` | 0x40004 | 0x40004 | 0x40004 | 0x40004 | 0x80008 | 0xc0010 |
| f64[17] `0x16048` | 0x14 | 0x14 | 0x14 | 0x14 | 0x50 | 0xf0 |

**Consequences:**

- **`m` stays 4 up to 16 tiles per axis (512 px)**, so the macrotile
  registers at 128/256/512 are **identical to 64×64** — but the round-7
  handback/script computed `n = 3 + ceil(tx/4)` = **5 at 256**, which is
  not any Apple value (the device session's draw43a/b sent TE_MTILE
  0x14140f, stride 25 and f32[8] 0x50005 / f64[17] 0x1f — all wrong
  values). The KB §1 "128 invariant" was right, the 256 column was wrong.
  `--rt-apple2` (this round) sends the correct values.
- The **device's 64×64 clip is therefore not the macrotile count at
  128** (m is 4, exactly as 64), which confirms the round-7 conclusion
  that the clip is structural — but the 256 experiments sent **wrong**
  values, so the "256 gives 0 px" result (draw43a/b) says nothing about
  Apple's 256 configuration. This is the **first test to redo** (see
  `device/NEXT-TESTS.md`).
- The **region-header array** is laid out by the TA with **m² entries (a
  row of m×m tiles per macrotile) at 0xa0-byte rows** when m=4 (device,
  draw38–40: 32 five-byte entries = 0xa0 = 32×5; row stride 0xa0), and
  **4m-byte rows** at m=5 in the wrong-value run (A1: 20 entries = 0x64).
  The 0xa0 at m=4 is **round_up(4·m·5, …) to a power of two / 64-byte
  line** — the exact alignment rule is **unknown**; it is the region-array
  sizing unknown from round 7, still open. It does not gate the 64 clip
  (m=4 gives the same array at 64 and 128, and only 128 clips).

**The mtile array entry format (device + `rogue_ipf.xml`, partly [static]):**
the PM writes 16 eight-byte entries (device, every run):

    entry k word 0 = (k << 24) | (k·5·r32[7] / 2) & 0x7f        (last: | 0x80000000)
    entry k word 1 = 0x08001700 + ((k·5·r32[7] / 2) >> 7)

- **word 0 bits 24..31 = the macrotile index k** (0..15; the 16th entry
  sets bit 31 = the end flag the round-7 handback named) **[device]**.
- The **low 7 bits + word 1 - 0x1700 form a 15-bit byte offset into the
  region-header store**: `offset = ((word1 - 0x1700) << 7) | (word0 &
  0x7f)`. Entry k owns `k·5·r32[7] / 2` bytes = `5·r32[7]/2` bytes of
  region headers — i.e. **8 header entries at r32[7] = 16** (8·5 = 40 =
  5·16/2). So each macrotile's slice of the region array is **8 five-byte
  entries**, and `5·r32[7]/2` bytes is that slice's byte stride. This
  matches `rogue_ipf.xml` `CONTROL_STREAM` (`cs_link` bits 3..29, shift
  7 = a VA) and the 5-byte `CONTROL_STREAM_LINK_SIPF2` entries the round-5
  decode found **[static from Rogue + device arithmetic]**.
- **0x17 in word 1** is the region-store VA the walk adds in 2-byte units
  above the 0x1700 base — the `0x0800` high half is a tag/flag (unresolved;
  `unknown`); the round-7 guess "0x08/0x17" is still only that
  **[unknown]**.
- **Why 16 entries always:** Apple's HWRT reserves **16 macrotiles** (4×4
  preferred layout, `m <= 16` per axis) regardless of target size; `m`
  only grows past 4 above 512 px (`pvr_hwrt.c` "16 macrotiles").
  **[proven, pvr_hwrt.c:254..270]**

### 2. Why the 3D side stops at one 64×64 block (status)

The round-7 device facts (draw36–43) are unchanged: at 128 exactly the
triangle part inside (0..63, 0..63) shades; single-tile triangles at tiles
(3,0) and (1,3) shade 0; at 256 nothing. **What this round adds:**

- **The macrotile registers are exonerated at 128 by Apple's own code**
  (§1: m = 4 at 128, identical to 64). Since 128 still clips at 64 with
  the exact Apple values, **neither TE_MTILE, nor the stride, nor
  ISP_MTILE_SIZE, nor ISP_RGN is the 64 clip** — consistent with draw38.
- **The 256 experiments are invalid** (wrong m = 5): they neither confirm
  nor deny anything about 256. The corrected 256 run
  (`--rt-apple2 256,256`) is the decisive test now.
- **Candidate for the 64 clip, best first:**
  1. **The region-header walk only visits macrotile 0.** [hypothesis] At
     128 m=4 → one macrotile per axis is 4 tiles = 128 px, i.e. the whole
     target is a single macrotile; the ISP should visit it once. If it
     visits only the first 8-entry slice (tile row 0..1), only (0..63)
     shades — matching exactly. The mtile entry's `k<<24` index and the
     end-flag entry 15 are the knobs: the walk reads `k`, and a
     mis-sized `ISP_RGN` (f64[17], dwords per region fetch) makes it stop
     after the first slice. **Test:** `--f64 17=...` sweep around the
     formula (20) AND the region-array size; plus the corrected 256 (4
     macrotiles per axis = 4 slices should be visited).
  2. **The PM macrotile list (+0xa0) has too few entries.** [hypothesis]
     The TA writes the mlist (draw A2 dump: `0080c6fb …` 13 entries at
     64). At 128 the number of mlist entries that describe *non-empty*
     macrotiles may be wrong. **Test:** `--dump` and count mlist entries
     vs the m² expected (16 at m=4).
  3. **`ISP_MTILE_SIZE` zero-means-max semantics.** [proven register
     text: "A value of zero corresponds to the maximum size"] If the walk
     treats `0x40004` (4 tiles) as the *maximum* macrotile, it may clamp
     the whole target to 4×4 tiles = 128 px at 64/128 — **but that would
     render the full 128**, so it is not the clip. Retired as a clip
     cause; kept as the reason m stays 4.
  4. **The R32[8] encoding in 16-px units (round-7 handover's guess that
     0x40004 = 64 px).** [retired] The register is `ISP_MTILE_SIZE` in
     **tiles** (proven, §1); 0x40004 = 4 tiles × 32 px = 128 px of
     macrotile *extent*, not 64. Not the clip.

The single most informative test is the **corrected 256** (§3 of NEXT-TESTS):
with m=4 at 256 there are 4 slices per axis = the whole target in 4
macrotiles; if 256 then shades the whole triangle, the clip is a macrotile
*count* seen at 128 only (i.e. the walk emits m_x·m_y = 16 tiles' worth but
the ISP reads fewer slices), and the fix is the region-array stride.

## Handback-8 tests (draw44–52, device, 2026-12-06)

Firmware check first: the phone loads `/run/gfxfw/apple/gfx-t8015.bin`,
md5 `ccce2513…`, byte-identical to `gpu-gfxkf/gfx-t8015.bin` (the image
`gfx.raw.dis` and the KB firmware addresses come from).
`gfx-t8015-const.bin` (md5 `6be0af1c…`) is a different build — don't use
it for addresses.

All runs on the TAJ2 module, 64×64 recipe + `--rt-apple2` (handback 8's
corrected formula: m = 4 up to 512 px). Per-tile pixel counts come from
`tilecount.sh` (32×32 tiles of the 128×128 image).

| # | test | result |
|---|---|---|
| draw44 | A2f `--rt 128 --rt-apple2 128,128` | 650 px, tiles (1,0) 90 + (1,1) 560 — identical to draw32/38 |
| draw45 | A1f `--rt 256 --rt-apple2 256,256` (m = 4, the corrected redo of draw43) | 0 px. TA layout perfect: entry = y·16 + x, rows 0–7 hold exactly the triangle's tiles |
| draw46 | R17 sweep at 128: `--f64 17=` 10, 0xa0, 0x100, 0x280 | all 650 px — **f64[17] (0x16048) is inert** |
| draw47 | A3f 1024×1024 (m = 8: TE_MTILE 0x202018, stride 64, f32[8] 0x80008, f64[17] 0x50), `--frag-prog 2` | completes, 0 FS hits (triangle is outside 0..63). mtile array still **16 entries**, step 0xa0 units = 320 B = 64 entries = 8×8 tiles per macrotile |
| draw48 | A4f 1080×1920 (m 12×16, TE_MTILE 0x303024/0x404030, stride 192, f32[8] 0xc0010) | completes, 0 FS hits; non-square accepted. mtile steps 0x1e0 units = 960 B = 192 entries |
| (slip) | `--split 0x7f=0` (index must be decimal) | script died between TA and 3D → next compute job timed out → driver reset, rmmod OK; 64 baseline 1352 px right after. **In split mode a script error after the TA leaves a half-done render — validate args first** |
| draw49 | `--split 33=…,35=…,49=…,51=…` (clear flag bit 0x40 on the four 128 entries with bit 39 set) | 650 px, unchanged |
| draw50 | `--split 1=0x60` (blank tile (1,0)'s header) | **tile (1,0)'s 90 px vanish**, tile (1,1) 560 stays — the 3D side reads this array, row stride 16 |
| draw51 | `--split 18=0x8000002000` (give tile (2,1) a valid header, flag 0, bit 39, tile (1,1)'s stream 0x20) | still only (1,0)/(1,1) — **tile (2,1) is never visited** |
| draw52 | `--f64 8=` 0x7f0000007f, 0x7f007f, 0x300000003, 0x30003, 0x400000004 | all 650 px — r64[8] (0x15048) inert in every encoding |

**Conclusions:**

1. **Macrotile model (device-proven):** the screen is always a 4×4 grid
   of macrotiles (the mtile array always has 16 entries). Each macrotile
   is m×m tiles and owns 5·m² bytes of region headers: the mtile offset
   step is k·5·r32[7]/2 in **2-byte units**. Handback 8's "8 entries per
   macrotile" is a units slip: 0x28 units = 80 B = 16 entries at m = 4.
   The region entry for tile (x,y) is y·4m + x — **row-major across the
   whole screen**, not macrotile-major. At m = 4 that is the same as
   "macrotile k = row k" for rows ≤ 15.
2. **The 3D walk visits only tiles x < 2, y < 2 at every size.** This
   doesn't depend on:
   - the region contents (draw50/51);
   - the macrotile registers (TE_MTILE, stride, f32[8]);
   - f64[17] or r64[8].

   The extent must come from something we don't vary. Prime suspect:
   a value the firmware's Start3D (`0xe756`) derives from the command,
   the PM slot or the ISP state page, or a TA-side register it copies,
   that still holds its 64×64 meaning (2×2 tiles).

## LARGER RENDER TARGETS WORK (2026-12-06, draw53–55): the PPP terminate clip

**The 64×64 limit was the PPP terminate state.** It's the last PPP block
before STREAM_TERMINATE: `{0x02000000, TERMINATE0, 0}`. Since the first
A10-derived stream it had been hard-coded to TERMINATE0 = `0x00040001` =
(last tile column 1) << 18 | (last tile row 1), i.e. 2×2 tiles. The ISP
processes only tiles inside this clip. The region clip in the clip+viewport
block (0xc00) is a different word and was already scaled by `--rt`. The
A10 notes had the format all along: the iOS 1536×2048 capture's terminate
is `0x00bc003f` = 47 << 18 | 63 (RENDER.md "screen" capture), and the
A10's resized render patched "the PPP terminate clip".

New option `--term V` (additive; the default stays 0x00040001; the dry run
gives 28/28 vectors identical): TERMINATE0 = (tx−1) << 18 | (ty−1).

| # | target | `--term` | pixels | expected (triangle area) |
|---|---|---|---|---|
| draw53 | 128×128 (`--rt-apple2 128,128`) | 0xc0003 | **5202**, 12 tiles, symmetric per-tile counts | ≈ 5243 |
| draw54 | 256×256 | 0x1c0007 | **20 808** | ≈ 20 972 |
| draw55 | 512×512 | 0x3c000f | 44 288 — the first stored pixel (index 89) has the colour for y = 128, so the shader's index wraps at 65 536 (prog-4 index arithmetic, not the GPU; open) | ≈ 83 886 |

The 256×256 image is clean: the full triangle, every covered tile, no
gaps. It was shown on the phone desktop as a PNG in Firefox.
Recipe for a W×H target:

    --rt W --rt-apple2 W,H --term $(( (tx-1)<<18 | (ty-1) ))

With this, draw38–52's "3D walk visits only x<2, y<2" is fully explained.
The region headers, f64[17] and r64[8] experiments there were run inside
a 2×2 clip.

## Real output and full-screen targets (offline, 2026-12-06, ninth session)

Labels: **[proven]** = device-tested; **[static]** = decoded from the
A11 kext/AGXMetalA11 or a corpus object; **[hypothesis]** = consistent
with the evidence but not proven; **[unknown]** = no evidence. This
session had **no device access**; every new register value below is a
static decode plus the dry run.

### 1. TERMINATE0 belongs to userspace; its exact fields (A1)

**Who writes it.** The kext does *not* write TERMINATE0. In
`agxg10p.asm`, `grep -in "terminat"` finds no PPP terminate state, and
the numeric searches for `0x40001` / `0x02000000` find nothing in the
render path (the one `lsl #18` at `0x209d8699c` is a
`VertexProgramKey` hash, and `0x43f60` only computes sizes) **[static]**.
The word is in the userspace PPP stream; the device's default
`0x00040001` changed to `0xc0003` / `0x1c0007` / `0x3c000f` when
`--term` changed it and the clip moved with it **[device draw53–55]**.

**Where it sits.** The last PPP state block before `STREAM_TERMINATE` is
the terminate block `{0x02000000, TERMINATE0, 0}`. In the script's apple
path it is block 5 at `base + STREAM + 0x240` (no `--vcounts`) or block 6
at `+0x280` (with counts); the dry run prints the address and all three
words, e.g. the 1080×1920 recipe:

    PPP block 5 @0x8000100240: 02000000 0084003b 00000000

**Field layout** (Mesa `ppp.xml` `STATE_TERMINATE0`, same as the A10
wire format) **[static + A10]**:

| bits | field | width | 1080×1920 |
|---|---|---|---|
| 8:0 | `clip_bottom` (last tile row) | 9 | 59 |
| 17:9 | `clip_top` | 9 | 0 |
| 26:18 | `clip_right` (last tile column) | 9 | 33 |
| 31:27 | zero | 5 | 0 |

`x` is the high field (bits 18+), `y` the low field (0–8), both 9 bits
— not 10. The A10 capture values decode correctly under this layout:
`0x000c0000` = 3<<18 | 0, `0x00bc003f` = 47<<18 | 63 **[A10,
RENDER.md 295–312]**.

**New option `--rt-apple3 W,H`** (additive):

- drives the `--rt-apple2` macrotile math with `W,H` (same registers);
- uses `W,H` for the `0xc00` clip+viewport block instead of the square
  `a.rt` (this block was the missing half of `--rt-apple2`, which only
  scaled the registers);
- sets `TERMINATE0 = (ceil(W/32)−1) << 18 | (ceil(H/32)−1)` when
  `--term` is absent; an explicit `--term` still wins;
- uses the **ceil** tile count: 1080 is 34 tiles, not 33, so the clip is
  33 (the old `a.rt//32` floor gave 32). For powers of two ceil == floor,
  so no existing `--rt`/`--rt-apple2` output changes;
- relaxes the `--rt % 32` assert only when an apple option is set, so the
  draw53 recipe `--rt W --rt-apple3 W,H` also accepts W = 1080.

Dry-run: `--rt-apple3-check` proves the TERM word, the 33×59 clip and
the 540/960 viewport, that `--rt-apple2` alone still sends clip 1×1 and
TERM `0x40001`, that `--term` wins, and that `--rt 1080` no longer
asserts.

### 2. 1080×1920 buffer sizes (A2)

The kext `0x43f60` (upstream `pvr_hwrt.c`) computes, with
`t = ceil(W/32)`, `u = ceil(t/4)` per axis:

    m_x = round_up(u_x, 4)          m_y = round_up(u_y, 4)
    M   = m_x · m_y
    header array  = 0x50 · M · U    (RT+0x10,  region-array bytes)
    TPC / tails   = 0x80 · M · U    (RT+0x138, per-layer tail cache)
    region data   = 5 · M dwords    (RT+0x20,  ISP_RGN = (5·M)>>2)

`U = (32/utile_w)·(32/utile_h)` is the number of utiles per 32×32 tile.
The kext's `RT+0x90/+0x94` are not a direct store: `ldp w6,w7,[x0,#0x90]`
(at `0x43fbc`) is followed by `cinc w10,w9,eq` twice, i.e.
**fx = 2 iff `[+0x90] == 0x10` else 1** (same for fy at `+0x94`), so
`U = fx·fy` and the utiles are **16×16** unless something sets
`+0x90/+0x94` to 32 — and no writer of `+0x90/+0x94` is visible in the
kext text (the four `str w, [x, #0x90]` sites are unrelated objects)
**[static]**. A 16×16 utile is also IMG's documented minimum (`MIN_TILE_SIZE_PX
= 16·16` in upstream `agx_tilebuffer.c`), so **`U = 4` is the assumption to
plan for: header 0xF000 and TPC 0x18000, which do NOT fit the script's
0x8000 RGN/TAIL buffers**. The 128/256 runs did not fault, but a small
triangle only touches the first region slice, so they do not discriminate
**[device, non-discriminating]**. If `U = 1` (32×32 utiles) the 0x3C00/0x6000
row holds. Treat this as **unknown until a full-screen run or a kernel
capture says which**, and treat 0x8000 as **too small under `U = 4`**.

**Widening the script buffers (not yet done, no default change needed).**
Moving RGN/TAIL is possible without touching anything else: RGN sits at
`gen+0x70000` with TAIL at `+0x78000`, and the region between `+0x8c000`
(CSTACK) and `+0x100000` (end of the 1 MiB BO) is only used by
`--ctx-bufs` (`+0x90000/+0x98000`). So RGN = `gen+0x68000` (size 0x10000)
and TAIL = `gen+0x78000` (size 0x8000) fits `U = 4` at 1080×1920
(0xF000 + 0x18000) **if** `--ctx-bufs` is not used with a full-screen
target; a larger BO would be cleaner. This round keeps the 0x8000 layout
so every existing vector stays byte-identical.

| target | t_x,t_y | m_x,m_y | M | header | TPC/tails | region |
|---|---|---|---|---|---|---|
| 128×128 | 4,4 | 4,4 | 16 | 0x500 | 0x800 | 0x50 |
| 256×256 | 8,8 | 4,4 | 16 | 0x500 | 0x800 | 0x50 |
| 512×512 | 16,16 | 4,4 | 16 | 0x500 | 0x800 | 0x50 |
| 1024×1024 | 32,32 | 8,8 | 64 | 0x1400 | 0x2000 | 0x140 |
| 1080×1920 | 34,60 | 12,16 | 192 | **0x3C00** | **0x6000** | **0xF00** |

**Verdict:** with `U = 1` the 0x8000 RGN and 0x8000 TAIL are enough
(0x3C00 and 0x6000). With `U = 4` they are **not** (0xF000 > 0x8000 and
0x18000 > 0x8000) — the 1080×1920 test must either read the header array
back first (region bytes written per run) or use the widened buffers
above. The region *data* (0xF00) and the mtile/mlist sizes below do not
depend on `U`. The parameter buffer is 256
pages of 0x1000; one page per macrotile, 192 ≤ 256, so it fits **[static
formula + device 128/256]**. The PM mtile array is 16 entries with a
step of `5·stride/2` 2-byte units; at 1080×1920 stride = 192, so
16 × 480 = 7680 units = 15360 B, inside the script's 0x10000 MTILE. The
mlist is M 8-byte entries (1536 B), inside 0x10000 MLIST.

The earlier 1080×1920 run (draw48) completed, so the TA did not fault;
with a small triangle it only touches a few region entries. A full-screen
1080×1920 triangle writes the whole header array (0x3C00), still inside
0x8000.

### 3. The prog-4 store index: 16-bit truncation and the 32-bit fix (A3)

draw55 at 512×512 wrote a pixel at image index 89 with the colour of
source pixel (y = 128, x = 89). The source index is
`128·512 + 89 = 65 625`; `65 625 mod 65 536 = 89`. The 256×256 run was
clean because its largest index is 65 535 < 65 536 **[device draw54/55;
arithmetic]**. So the effective element index is truncated to **16
bits**, period 65 536 pixels (2^18 bytes), even though the `iadd` is
32-bit. A byte-offset period is ruled out: the 256 run reached byte
offset 262 140 with no wrap. This is a hardware/store-addressing
property of the register store index, not the shader arithmetic
**[hypothesis for the mechanism; the two runs fit only this period]**.

The fix avoids the narrow index entirely: compute the byte offset in
32-bit, add it to the **base register's low word**, and store with index
0. This uses only the proven 32-bit `iadd` and a base-address store; it
does not rely on a wider offset field. The old `--img` path is untouched.

**New option `--img-big W,H[,XSR,YSR]`** (with `--frag-prog 4`):

- own image BO at `general + 0x400000`, size
  `round_up(W·H·4, 0x1000)` (1080×1920 = 8 294 400 → **0x7E9000**), filled
  with `0xdeadbeef`;
- asserts the size is ≤ 0x4000000 and that
  `(IMG & 0xffffffff) + size ≤ 2^32`, so the low-word add cannot carry;
- the FS computes `y·W + x` by shift-add (Horner over W's bits, so a
  non-power-of-two W = 1080 works), multiplies by 4, adds that to the
  base pair's low word, and does `store32(colour, base_pair, 0)`.

The new dry-run vector `img-big-1080` shows the 0x7E9000-byte BO at
`0x8000400000`; `imgbig-check` also proves the plain `--img` path still
gets exactly one extra 1 MiB BO.

### 4. The two real-output routes (B)

#### 4.1 Fixed-function: the PBE descriptor and the EOT PDS

AGXMetalA11's G10 encoder is
`PBEStateEncoderGen4<kAGXRevG10>::StateFields`
(`0x209d45004`...`0x209d453e8`); it builds a **24-byte** descriptor
(word0 at +0, word1 at +8, word2 at +16) **[static]**. The fields,
directly from that ctor:

| word | bits | field | width |
|---|---|---|---|
| 0 | 2:0 | Dimension | 3 |
| 0 | 3 | Layout/flag | 1 |
| 0 | 11:5 | Channels | 7 |
| 0 | 14:12 | Type | 3 |
| 0 | 22:15 | Swizzle R,G,B,A | 2 each |
| 0 | 36:23 | Width − 1 | 14 |
| 0 | 50:37 | Height − 1 | 14 |
| 0 | 51 | mipmapped | 1 |
| 0 | 52, 53 | two flags (rotate/flip order [hypothesis]) | 1 each |
| 0 | 55:54 | rotation | 2 |
| 0 | 57:56 | samples | 2 |
| 1 | 35:0 | Buffer VA >> 4 | 36 |
| 1 | 38:36 | Buffer index | 3 |
| 1 | 41:39 | mode | 3 |
| 1 | 42 | swizzle flag | 1 |
| 1 | 59:44 | stride/16 − 1 | 16 |
| 1 | 60 | extra-buffer flag | 1 |
| 2 | 35:0 | second Buffer VA >> 4 | 36 |

This matches the G11 24-byte `PBE` struct in the Mesa `cmdbuf.xml` diff
(Dimension/Layout/Channels/Type/swizzles/Width/Height/Samples/Mode,
Buffer 36b@64 shr(4), Level, Buffer offset) — so **G10 Gen4 and G11 Gen5
share the 24-byte layout** **[static]**. The A10 16-byte descriptor
`fb05050a 00007e01 8000a000 80000000` is a different (A10/G9) layout;
do not decode it with this table.

How it reaches the hardware **[static]**:

- `TextureGen2::pbeState` (`0x209d585b0`) calls the ctor at
  `0x209d58764`; `FramebufferGen3`'s ctor (`0x209decdf8`) calls
  `pbeState` twice (`0x209ded790`, `0x209ded8a8`) and copies the 24-byte
  results into the framebuffer's PBE array.
- `getEOTProgramVariant` (`0x209decc48`) returns one of four precompiled
  EOT variants; variant **2** is the one the PBE path asks for
  (`0x209e5d30c` / `0x209e5d350`, `w1 = 2`).
- The variant carries a bitmask at +0x1a0 and the descriptors at
  **+0x258 + 24·i**. `EndOfTileEmitter::emitEndOfTileArgumentsEarly`
  (`0x209e6c588`) copies 0x80 bytes per selected descriptor into the EOT
  PDS data buffer; `emitEndOfTileArgumentsLate` (`0x209e6c8f4`) emits the
  state-loader entry (type 0xa) that points at that buffer.

So the descriptor is **baked into the EOT program variant at compile
time**, not written as a per-draw PPP state, and the EOT PDS is fed from
it at flush time. An offline implementation must either reproduce that
variant's descriptor array/PDS offset or add a PBE state block if a
capture shows one; the layout above is no longer the blocker.

#### 4.2 Descriptor-free: FS → tilebuffer → EOT → our store

This route writes the tilebuffer with the FS image store and reads it
back in the EOT, then stores to memory with our own `store32` — no PBE
descriptor. Its state is the **tilebuffer configuration**, and our
current recipe sends none of it:

- G11 LoadShader word (`agx_usc_shader_g11_frag`): bytes/pixel in
  8-byte units at 35:32; tile layout at 31:26 (47 = 32×32, 63 = 32×16,
  54 = 16×16); tile bytes in 256-byte units at 23:16; has-tilebuffer
  bit 8 **[static Mesa G11]**.
- G11 PPP fragment block word 1: bits 15..31 are the tilebuffer words
  the shader writes, all ones when the shader has a tilebuffer
  **[static Mesa G11]**.
- G10P `r32[9]` (0x11f70) = `tib` =
  `ceil(utile_w·utile_h·samples·sample_size_B / 2048)`; a 32×32 RGBA8
  single-sample tile is `ceil(4096/2048) = 2` **[static formula; r32[9]
  = 2 alone was device-inert in draw21]**.

Our defaults are `r32[9] = 0`, `--frag-hdr 2` (word1 tib bits 0) and
LoadShader `0x1001f` (bit 8 = 0), so draw37's a6223 had no tilebuffer:
the job completed with **0 pixels** and no fault **[device draw37]**.
The FS write itself is the corpus pair **a6223** (10-byte image store,
o1 = `0x8000_0000_0000_<mask><flag>`, RGBA mask 15, flag 0x04) +
**a4301** (6-byte format/type pair); the EOT read is **a2767** (8-byte,
o1 = 7, o2 = 16-bit register, o3 = component 0..15, high field a
per-format size code 0x280/0x480/0xa40/0x1080/0x1880/0x1a80; 1428 of
them in the EOT uber) **[corpus bg65/eot01]**. The plain TIB→memory
store is not an a2767 or a 0x45 store: it is the fixed-function store
configured by the descriptor, consistent with Mesa's G11 comment that
the background/fragment programs do the image stores and the EOT does
nothing **[corpus + static]**.

To make this route work we need all three tilebuffer fields (tib,
PPP word1, LoadShader), the a6223 write format, and an a2767-style read
(or a simpler tilebuffer load) followed by our `store32`; a6223 has
already failed once without them.

#### 4.3 Ranking

1. **Fixed-function PBE first.** The 24-byte descriptor is now fully
   decoded and the EOT variant/PDS delivery is static and known; the
   conversion, swizzle and stride are done in hardware, so there is no
   tilebuffer write/read shader to get right. The remaining unknown is
   the PDS offset/variant code (and whether a per-draw PBE block exists
   after all), which is one address to find. Cost: a 24-byte descriptor
   builder + the EOT PDS placement. Risk: moderate (wrong address → no
   write, not a hang).
2. **Descriptor-free second.** It needs three tilebuffer fields plus the
   a6223 write (already 0 px once) plus an a2767 read decode plus a
   custom store; more unknowns and more shader code, but it avoids the
   PBE descriptor and reuses our proven `store32`. The `--img-big`
   index fix is useful here as well.
3. **Not recommended:** writing the PBE descriptor as a per-draw PPP
   state. The encoder and emitter evidence says it is baked into the EOT
   variant; no per-draw PBE block has been seen.

#### 4.4 Varyings (C)

The VS write side is proven (`st_var`, slots 0..3, w = 1.0; KB §4), and
the OUTSEL/counts blocks are partly decoded, but the FS varying read
(iter/ldcf) is still **[unknown]** (the ds-g10p fragment mains are
6–14-byte utility kernels, not a varying reader). No new varying work
this session; it remains a follow-up once the EOT store is real.

### 4.5 The PBE probe options and what the device run must show

Two additive options expose the fixed-function route to a device run
without guessing anything the decode does not cover:

- `--pbe-desc W,H` (with `--frag-prog 4 --ppp apple`): replaces the
  fragment block's word 1 (+4) **and** the four words after it with the
  24-byte descriptor + its `Buffer>>4`/stride continuation (the block
  packed at block 0 +0x10..+0x1c; the block length is unchanged, so the
  rest of the stream does not move). The descriptor is built by the new
  `pbe_descriptor()` helper exactly per §4.1: dimension 2, channels 4,
  `(W−1)<<23 | (H−1)<<37`, `va>>4` at word 1 bits 0..35, `stride/16−1`
  at bits 44..59 (stride = 4·W), and `va>>4` again in word 2. A 256×256
  RGBA8 descriptor at 0x8000400000 is
  `ff800082 0001e020 0003f008 0001e020 00000008`. The FS is turned into
  an empty barrel (it stores nothing): the PBE route's write is the EOT's
  job, and the test has to attribute pixels to the EOT, not the FS.
- `--pbe-capture` moves the descriptor's VA to a 24-byte in-BO buffer
  (buf+0xe0200) and `--eot-pbe` makes the EOT store its sr0..sr11 as
  twelve 4-byte words at buf+0xe0300. If the EOT PDS really carries the
  PBE descriptor, one of those registers is the fragment block's word 1
  and the read-back equals `ff800082` (or `7f800082` for 256). If all
  twelve stay `deadbeef`, the EOT's PDS does not carry it and the probe
  registers (sr0..11) are the next question.

These are probes, not the decoded route: the EOT variant's own PDS
offset (variant+0x258 array → PDS, §4.1) is still **[unknown]**, and the
device run is what ranks this route against the descriptor-free one.

### 5. Script and dry-run changes (D3)

`device/g10p-ta.py`, additive (defaults byte-identical):

- `--rt-apple3 W,H` (§1): macrotile math from `--rt-apple2`, `W,H`
  clip+viewport with ceil tile counts, TERM0 unless `--term` is given,
  `--rt` assert relaxed only when an apple option is set.
- `--img-big W,H[,XSR,YSR]` (§3): size-checked full-frame image BO and
  the base-low-word-add 32-bit index; `--img` unchanged.
- the `--rt-apple2` clip stays `a.rt//32` (floor), so its output is
  unchanged; only `--rt-apple3` uses the ceil count.
- `--pbe-desc W,H`, `--pbe-capture`, `--eot-pbe` (§4.5), plus the
  `pbe_descriptor()` builder and a `parse_args()` entry point so every
  NEXT-TESTS recipe is run through argparse in the dry run.
- the image BO is one 1 MiB object at `gen+0x400000`; `--img-big`
  replaces it with the size-checked `round_up(W·H·4, 0x1000)` one at the
  same address (≤ 1 MiB, asserted), so the `--eot-*`/`--pbe-*` probe
  buffers at `+0xe0000..+0xf0000` are always inside it.

`tools/g10p_ta_dryrun.py`:

- new vectors: `rt-apple3-1080`, `rt-apple3-term`, `img-big-1080`,
  `img-big-odd`, and the six exact `ninth-*` NEXT-TESTS recipes (all run
  through argparse and the in-memory fakes);
- new checks `--rt-apple3-check` and `--imgbig-check` (TERM/clip/viewport,
  `--term` precedence, `--rt 1080`, the 0x7E9000 BO at 0x8000400000, and
  the untouched 1 MiB `--img` path);
- equivalence against `b908951`: the four new vectors `SKIP` on the old
  script; **every common vector hashes identically** (record and 1 MiB
  buffer); `--r64-check`, `--taj2-check`, `--s3d-check`,
  `--rt-apple2-check`, `py_compile` and `g10p_isa/run-tests.sh` pass.

### 6. Still open

- Does a real G10P capture contain a per-draw PBE state block, or only
  the EOT-variant descriptor? The emitter says the latter; a capture
  would settle it.
- The exact EOT PDS offset for the PBE descriptor array (the emitter
  copies 0x80 bytes from variant+0x258+24i, but the PDS base is chosen
  by the framebuffer).
- `U` for the A2 sizing (32×32 vs 16×16 utiles); 0x8000 is enough only
  if `U = 1`.
- The 16-bit store-index mechanism (§3) is an arithmetic fit, not a
  register decode; a 512 run with the fix is the discriminator.
- FS varying read (iter/ldcf) encoding.


## Handback-9 tests (draw56–63, device, 2026-12-06)

TAJ2 module, recipe + `--rt-apple3`. No reboot. Four driver GPU resets
(T3 ×3, T5); each recovered on the next load.

| # | test | result |
|---|---|---|
| draw56 | T4 `--rt-apple3 128,128 --img 128,80,81` | **5202 px** = draw53 — `--rt-apple3` (TERMINATE0 0xc0003) is right |
| draw57 | T3 `--rt-apple3 512,512 --img-big 512,512,80,81` | **fails**: the FS writes to VA 0x8_0001_c4c0 (MMU write fault, requester 0x11), and the script dies before the fragment readback; next compute job times out → driver reset |
| draw57b | T3 with the zero-index register r8 → r4 | same; fault VA 0x8_0000_9140 |
| draw57c | T3 with `addr(6, IMG)` moved to the program start | same; fault VA 0x8_0000_c440 |
| draw58 | T5 256×128 `--img-big` | same failure (fault VA 0x8_0001_45c0) |
| draw59 | T1 `--pbe-desc 512,512 --eot-pbe --pbe-capture --frag-bufs 4,5,6,7` | **fragment job −110**, MMU fault record (RGX 0x17040 `0x0a0000000c043a1d`), EOT probe all `deadbeef` |
| draw59b | T1 with `--frag-bufs 16` | fragment job −110, no fault record |
| draw59c | `--eot-pbe` without `--pbe-desc` (`--img 512`) | completes; the FS stores (3350 px, aliased); **the EOT probe still all `deadbeef`** |
| draw60 | T6 1080×1920 full-screen triangle, `--frag-prog 2` | **completes**. FS hits in all 34 tile columns (sr0); EOT counter 352; region headers fill 4 pages (0x70000–0x73000 < 0x8000); free list used |

T2 was not run: it carries the same fragment-word-4 descriptor as draw59.

**Findings:**

1. **Full-screen targets render.** 1080×1920 with `--rt-apple3` completes
   with the fragment shader in every tile column. The region array fits
   the script's 0x8000 buffer, so no kernel or buffer change was needed.
2. **The `--img-big` store fails because the add of the image base reads
   r6 as 0.** Every fault VA is 8·2³² + (y·W + x)·4 for an in-triangle
   pixel, e.g. 0x9140 = (18·512 + 80)·4. So the FS runs, the offset is
   right, and `iadd(6, 6, 2)` returned just the offset, without the
   0x00400000 that `addr(6, IMG)` moved into r6. Moving the base load to
   the program start doesn't help, so it isn't a hazard. The same `iadd`
   works on the index and colour registers (r2/r3 with r0/r1/r5).
   Unknown: the register/operand form for a 32-bit add into a store base.
3. **A PBE descriptor in fragment block word 4 times out the fragment
   job** (draw59/59b). Retire it. The real delivery path (EOT PDS, KB 9
   §4.2) is still open.
4. **The `--eot-pbe` EOT kernel stores nothing**, even when the job
   completes (draw59c), while B1's `--eot-store` kernel did store.

## Full-screen image and the EOT path (offline, 2026-12-06, tenth session)

Labels: **[proven]** = device-tested; **[static]** = decoded from the kext / Apple's binaries; **[corpus]** = read from Apple's shader objects; **[hypothesis]** = consistent but unproven; **[unknown]** = no evidence. No device access this round; every value below is static decode + the dry run.

### 1. Why the round-9 `--img-big` failed, and the store forms

draw57–58 stored through the **base pair** after `iadd(6, 6, 2)` and faulted at `8<<32 | (y·W+x)·4`, i.e. the high word of r6 was 0 (KB 9's log). What the device showed is precise: the base register r6 is written by `mov r7, high; mov r6, low` (the `addr` form) and then by the 32-bit `iadd`; the result lost the `0x00400000` low word, so **the 32-bit iadd into a register that also feeds a store base does not do what the compute kernels do with r2/r3** **[device draw57–58; the cause is open — the ISA KB's a2084 iadd and the G10P.xml operand forms were both used in the compute kernels, so this is register/encoding-specific, not generic]**. Two consequences:

- **The store's own index is the safe place.** `store r3, [dr6], r2` (the proven register-index store of the compute kernels and draw53–55) adds an index register to the base pair and leaves the base untouched for the next lane **[proven: draw53–55]**.
- **The register index is 16-bit** (draw55's wrap; the XML `memindex` reg field is 8 bits + size/zx). It covers 65 536 pixels.
- **The XML memindex immediate** (case 1, bit 16 = 1, sign-extended, `[driver + displacement]`) would give a 32-bit index; our assembler emits it with bit 26 = 1 (`store32_imm`). **It is unproven on the device** (the a6223 image-store path never exercised it, and no compute kernel uses it) **[static encoding; unknown hardware]**. A 512-pixel row is also ≥ 2·512·2 = 2 KB, so an immediate byte offset *could* reach the window; the script only uses the *zero* immediate in probes.

Rebuilt `--img-big` (KB §5):

- DS 1 (default), **W·H ≤ 65 536 and W a power of two**: the proven store (`addr(6, IMG); store32(3, 6, 2)`, index register = r2). This is draw53–55's program **[proven]**.
- DS 1 + `--img-imm`: one 32-bit sign-extended store immediate (probe).
- DS 2: row = y << 21 (W ≤ 2**19), idx = row + x, and the store's shift field 3 (bytes), so (2x, 2y) is housed in one immediate index (probe). The shift field is from the XML (`shift` bits 42:43); its meaning on the store is **[static, unproven]**.

The image BO stays size-checked (`round_up(W·H·4, 0x1000)`, 1080×1920 = `0x7E9000`) at `general + 0x400000`, and a 2x store keeps every pixel index < 2**31 so the sign-extended immediate cannot go negative.

For an FS store to reach more than 65 536 pixels without the immediate, the **free-register route** (build idx in two halves with `mov` + `add32`, then `store`s) needs the add32 I built in the restore (`g10p_asm.add32`, the B1 high-element bytes). That is a half unknown here: it needs a read-back of two `mov`-ed values through xor_load. Not tested this round; T3/T4 measure the immediate instead.

### 2. The end-of-tile path

1. **Why round 9's `--eot-pbe` stored nothing** — known facts from handback 9 (draw59c): the job completed, the FS stored (3350 px), the EOT read-back was all `deadbeef`, and the probe kernel's own store **faulting at `0x18001_e0340`** while all other stores of the same kernel completed **[device]**. The probe was: SR reads into r0 (sr0..sr11), index = r5 = 0 via a mov (draw56 showed r8 = 0 hung the FS), `store32(0, dr4, r5)` with `addr(4, buf+0xe0000)`, then a read-back through `addr(24, buf+0xe0300)` and index r5 of r6. The fault VA `0x18001_e0340` has the **FS-side low word `0x18000000`** — the kernel's read of 0x18000000-based data, not of the main BO r24. So the read-back's base was the fragment programme's own data view, which does not contain our BO **[hypothesis]**. A second difference: round 7's B1 kernel is the only **proven** storing kernel; it reads into r0, stores at index 0 through an `addr` base, ends with `A.end()`, and is launched by the EOT pair at r32[0..1] (`--eot-store`) **[proven: draw36]**.

   The fixed probe `--eot-pbe SHAPE` reuses exactly the B1 shape (addr bases, SR into r0, stores at index 0), launched by `--progs` (r32[0..1]) or by fragment block word 1/2 (shape 3). Shapes 0–2 also run three tiny extra tests whose result says whether r0 is a full 32-bit register in the EOT (a mov-ed constant stored bytes 0–3 = `0x600d0000`, then a load of the block's own word 0x20 + 1 stored). Every shape ends with `A.end()` except 0, which tests that too.

2. **Where the PBE descriptor really goes** — from the kext (KB 9 §4.2): `FramebufferGen3` bakes the 24-byte descriptor into the `EndOfTileProgramVariant` at `+0x258` (bitmask `+0x1a0`), and `emitEndOfTileArgumentsEarly` copies 0x80 bytes per descriptor into the EOT **PDS** (the `r94:r95` pair region); nothing there comes from the fragment block. Fragment block word 4 is therefore the wrong place **[static; device draw59 timed out]**; the probe that can reach it without a kernel is the EOT reading its own state via get_sr **[hypothesis]**. The PBE route stays ranked first only in the sense that the hardware conversion exists; it cannot be driven until the PDS copy is found.

3. **The descriptor-free route** is unchanged from KB 9 §4.2: tib config, a6223 tilebuffer write, a2767 EOT read. T1/T2 measure whether an EOT shader can store at all, which that route needs as well.

### 3. Region-header sizing (what draw60 measured)

draw60 at 1080×1920 had **non-zero pages `0x70000..0x73000`** in its dump **[device]** — the region array occupied less than 0x4000 there. The exact byte count in that dump was not recorded, so the A2 question stays open: 0x50·M = 0x3C00 (the kext's RT+0x10 formula), the touched-row rule (0xA0 per tile row) and 0x50·M·4 = 0xF000 (`U = 4`, 16×16 utiles, KB 9 §2) all fit inside four pages for this target **[hypothesis; discriminator: count the region bytes in a T6-style `--dump`]**. The script's 0x8000 RGN buffer holds any of the three at 1080×1920; a future wider target does not.

### 4. Register facts gathered on the way

- **Fragment block word 1 = the shader programme pair, word 4 ≠ 0 times out the fragment job** (`--pbe-desc` in word 4, draw59) **[device]**.
- **Round 9 read r6 = 0 after `addr(6, IMG)` + `iadd`** (draw57–58) and **round 8 hung the FS with `mov r8 = 0`** (draw56); the register-index store (`store32(3, 6, 2)`) is the only proven storing form for the FS **[device]**.
- **The EOT kernel's read-back through a mov-ed base faulted with the FS-side image low word** (`0x18001_e0340`), so our BO is not FS-visible at the EOT's own data view **[device]**.

### 5. Script changes (all additive)

`device/g10p-ta.py`: `--img-big` rebuilt (§1: register store at DS 1 with W·H ≤ 65 536, `--img-imm` for the 32-bit immediate, `--img-ds 2` for the (2x, 2y) housing), `--pbe-desc` back to PPP block word 4 (+0x10..+0x1c = descriptor words 1–4), `--eot-pbe SHAPE` 0–3 (§2). `tools/g10p_asm.py`: `store32_imm` (XML memindex case 1, used), `add32`/`xor_load` (B1 forms, unused). `tools/g10p_ta_dryrun.py`: the `tenth-*` vectors.

**Equivalence vs `3cd3e82`** (the base handover #10 names): 45 shared vectors, **39 have identical record and 1 MiB-buffer hashes**; the 6 that differ are the deliberate rebuilds `pbe-desc`, `pbe-tib`, `tib-desc`, `tenth-eot-colour`, `tenth-eot-probe1`, `tenth-eot-probe3` (declared in NEXT-TESTS). Every other command (`baseline`, `apple-frag2`, `bare-stream`, the r32/r64/f32/f64/s3d overrides, `split`, the `rt-apple*` family, `ninth-*`, `img-big-*`) produces the same record and buffer as before. The checks (`--r64-check --taj2-check --s3d-check --rt-apple2-check --rt-apple3-check --imgbig-check`), `py_compile` and `g10p_isa/run-tests.sh` pass.

## Review of the tenth offline round + draw61–63 (device, 2026-12-06)

**Script defects in `c624c97`, found and fixed by the device session**
(the round's working copy had been damaged and partly rebuilt):

1. **`main()` was truncated after `--dump`.** The post-render compute
   (PM page return), the free-list check and all readback were gone:
   `image: N`, the FS/VS hit lists, `--count`, `--img-out`, the EOT store
   word. `--post-compute` was accepted but did nothing. The dry-run proof
   missed this: the harness hashes only the record, the 1 MiB main BO and
   `--img-out` bytes, not the out BO or the shader code BO. Restored from
   `3cd3e82`. The old `--eot-pbe` readback was replaced by one for the new
   probe targets (buf+0xe0000 and image BO word count).
2. **Non-square viewport.** `--rt-apple3` wrote (W/2, H/2, W/2, −H/2); the
   layout is translate X, scale X, translate Y, scale Y (Asahi
   cmdbuf.xml Viewport), so it is now (W/2, W/2, H/2, −H/2). Square
   targets are byte-identical. draw60's full-screen run had the wrong
   viewport (it still hit every column).
3. `--img-big` (DS 1, register path) loaded an unused r16:r17 base. Moved
   it to the immediate path, so the proven path stays in r0..r7.

**Not run, and why:**
- **T3** (`--pbe-desc` + `--eot-pbe 3`): shape 3 replaces fragment block
  word 2 (the FS program) with the EOT kernel and writes word 4 =
  0x2002. Word 4 ≠ 0 is a known −110 (draw59).
- **T4a `--img-imm`:** `store32_imm(3, 16, 0)` — the immediate is 0, so
  the computed index is never used.
- **T4b `--img-ds 2`:** builds idx = y << 21, which is no valid offset.
- The `--eot-pbe` shapes launch with chunk field `| 4` (not the proven
  `chunks << 4` = 0x20) while using r10..r22. Untested allocation; left
  for the offline round.
- The handback's reading of draw57 says "the base pair's high word 0".
  It was the **low** word: fault VA = 8 << 32 | offset.

| # | test | result |
|---|---|---|
| draw61 | T1 `--rt-apple3 128,128 --img 128,80,81` (restored readback) | 5202 px, post-render compute OK |
| draw62a | T2 `--rt-apple3 256,128 --img-big 256,128,80,81` (old viewport) | 1300 px in tiles (3..4, 2..3): the triangle centred at (128, 128) with scale 64 — the viewport bug |
| draw62b | T2 with the viewport fixed | **10 506 px** (area ≈ 10 486) — **non-square targets work** |
| draw63 | T5 1080×1920 full-screen triangle, viewport fixed, `--frag-prog 2 --dump` | completes; FS hits **all 34 columns (sr0) and all 60 rows (sr1)**; region headers end at **0x3C00 B** (= 16 · 5 · 12 · 16, as predicted); post-render compute OK; free list used |

## Full-screen image and the EOT path, second try (offline, 2026-12-06, eleventh session)

Labels: **[proven]** = device-tested; **[static]** = decoded from the kext / Apple's binaries / the XML / the local corpus; **[dry]** = checked only by the offline harness and the assembler; **[hypothesis]** = consistent but unproven; **[unknown]** = no evidence. No device access this round. Every new shader was assembled and disassembled, every recipe was parsed by the script's argparse and run through the in-memory fakes, and every BO was hashed; none of that is a hardware result.

### 1. The proof itself (D0), because it changed the numbers below

The tenth-session harness hashed the record, the 1 MiB main BO and `--img-out` bytes. It missed the **out BO** (the post-render compute's result) and the **USC code BO** (every shader), so `main()` truncated after `--dump` still passed. The harness now adds two columns and keeps the old three:

| column | bytes hashed |
|---|---|
| `record` | the job record (old) |
| `buf` | the 1 MiB main BO (old) |
| `out` | `--img-out` bytes (old) |
| `bos` | **every** BO the script creates, sorted: `addr:size:bytes` (new) |
| `stdout` | the script's captured stdout (new) |

`--bo-detail` prints the per-BO sha256 and every stdout line behind a digest. `--compare-base SCRIPT` replays every vector on an older script and classifies each one as `same`, `intentional` (named set), `new` (the base cannot parse the option) or `DIFF`; any `DIFF` exits non-zero. `--trunc-check` builds a temp copy under `/tmp/opencode` whose `main()` ends immediately after the `--dump` block and requires the `bos` and `stdout` columns to differ while `record` and `buf` stay equal. It never touches the tracked file.

**Measured against `0d436f6`** (the same harness, `--compare-base /tmp/opencode/gpu11/g10p-ta-0d436f6.py`):

    compare: 34 same, 6 intentional, 9 new, 0 unexplained

- **34 vectors**: all five columns identical.
- **6 intentional**: `pbe-desc`, `pbe-tib`, `tib-desc`, `tenth-eot-probe1` (the EOT probe is the B1 store form now, not the round-9 shape) and `eot-probe0`/`eot-probe2` (same reason).
- **9 new**: `img-big-1080`, `img-big-odd`, `ninth-img512`, `ninth-img1080-256`, `ninth-1080-full`, `ninth-1080-a3` (they now pass `--img-rowtab`, which `0d436f6` rejects) and `eot-sr12`, `img-rowtab-256`, `img-rowtab-1080` (new vectors).
- The negative control is the truncated copy itself: `--compare-base` against it reports **17 unexplained** and exits 1, so the comparison is not vacuous.
- `trunc-check: ok (baseline; record/buf unchanged=True, bos/stdout differ=True)`.
- `py_compile` and `--r64-check --taj2-check --s3d-check --rt-apple2-check --rt-apple3-check --imgbig-check --retired-check --trunc-check` all pass (rc 0).

The old `rt-apple3` check expected the pre-`0d436f6` viewport order and failed against `0d436f6` too; it now expects `(540, 540, 960, -960, 0, 1)`, the order the script writes after the device fix.

### 2. (A) Full-screen image: the per-row base table

#### 2.1 What the device established

- **The register-index store is the only proven FS store.** `store32 r3, [dr6], r2` writes at `base + 4·r2`; the index register wraps at **65 536 elements** (draw55's pixel at index 89 carries y = 128's colour) **[proven: draw53–55]**.
- **Adding to the base low word reads the base as 0.** draw57–58 ran `addr(6, IMG)` then `iadd(6, 6, 2)`, with `IMG = 0x800400000` (`gen = 0x800000000`). The MMU logged writes at `0x80001c4c0`, `0x800009140`, `0x80000c440` and `0x8000145c0` **[proven: device logs]**. Those are `0x8_0000_0000 + (y·W + x)·4`: the **high** word 0x8 is right and the **low** word is the offset alone, so r6 read as 0 and the `0x00400000` that `mov` had put there was not added. Moving `addr(6, IMG)` to the program start (draw57c) did not help, so it is not a move/use hazard in the obvious sense. The same `iadd` form on the index and colour registers r2/r3 works. **Why** the ALU-on-base case fails is **[unknown]**: operand encoding, register-pair class, or a rule that a store base cannot be written by `iadd` are all consistent with the four VAs. Practical rule: **never ALU a register that also feeds a store base**.
- **There is no 32-bit index in the XML forms we decode.** `memindex` case 1 is a **16-bit sign-extended immediate** (imm bits 0:15, bit 16 = 1, bit 17 = 0) and the register-index field is 8 bits plus size/zx, i.e. 16-bit index **[static: `tools/g10p_isa/G10P.xml`]**. `store32_imm` emits it (bit 26 = 1) but cannot carry `y·W + x` past 32 767, so it cannot be the full-frame route. The round-9 probes used an immediate of 0, which is why their computed index was never used **[static + the round-10 review]**.
- **The DA/xor_load route was never implemented** and is retired rather than left looking usable **[unknown]**.

#### 2.2 The implemented route: one base per row (band height 1)

`--img-rowtab` is the (A1) per-band base with **band height 1**. The host writes `H` 32-bit low words into the main BO at `buf+0x58000`:

    table[y] = (IMG + y·W·4) & 0xffffffff

`0x58000..0x70000` is free: the three per-unit buffers end at `0x40000 + 3·0x8000 = 0x58000`, and the region array starts at `0x70000`. The script asserts `H·4 <= 0x18000` (H ≤ 24 576), `W <= 0x10000` (x must fit the 16-bit index) and the existing whole-image `(IMG & 0xffffffff) + isz <= 2^32` check (so the constant high word is valid).

The FS is 272 B and uses **r0..r7 only**:

    r0 = sr80 (x), r1 = sr81 (y)
    r3 = 0xff000000 | (y << 8) | x        (the colour; r5 = 0xff000000)
    addr r4, buf+0x58000                   (table base pair r4:r5)
    load32 r6, [dr4 + r1*4]                (r6 = table[y])
    mov r7, IMG >> 32                      (0x8 on the phone, 0x80 in the dry run)
    store32 r3, [dr6], r0                  (index = x, 4·x bytes)

No instruction writes r6 or r7 after the load/mov; the store's own index adds x. This is a **band base with band height 1**: `store32` never sees an index above W−1 (≤ 65 535), and the base is never ALU-ed. A band table with height h > 1 would use `base = table[y/h]` and `index = (y mod h)·W + x` (still < 65 536 when h·W ≤ 65 536); it needs one more multiply/modulo on the index, is not implemented, and is the natural next step if the per-row table is too big or the load cost matters. For 1080 wide, h = 60 gives 32 bands.

**Ranking of the routes:**

1. **Per-row/per-band base table (implemented).** Proven store form; one new hardware assumption: a base loaded by `load32` behaves like an `addr`/`mov` base. **[dry; the assumption is unknown on the device.]**
2. **Band table, height > 1.** Same assumption, fewer entries, more index ALU. Not implemented. **[hypothesis]**
3. **A real 32-bit index.** No encodable form found; the XML cases are 16-bit. **[static negative; unknown whether another form exists.]**
4. **ALU the base.** Rejected by draw57–58. **[proven negative]**
5. **DA / xor_load address building.** Never implemented. **[unknown, retired]**

#### 2.3 Launch word, registers and the arithmetic at 1080×1920

The proven launch word is `0x1001f | (code>>6) << 38` with its bits 4..7 replaced by `chunks << 4`; `chunks = 2` gives `0x20`, so the low word is `0x1003f` before the address. The EOT/background pair is `{2, (usc + offset) | 4·chunks} = {2, … | 8}` **[proven: draw36 / B1]**. The driver's own test-kernel model in `tools/g10p-check.py` treats one chunk as 16 register halves = 8 32-bit registers, so `chunks = 2` allocates r0..r15 **[static/tool model]**; B1 used r0..r6, and every new shader here stays inside **r0..r7**, a strict subset, so none of this depends on the wider allocation.

At 1080×1920: `isz = 0x7E9000`, the table is 1920·4 = 7680 B, the last row's low word is `0x00400000 + 1919·4320 = 0x00BE7B20` (no carry), and the last pixel is index 2 073 599. The dry run checks the table entries, the single `store` (`dr6`, `r3`, `r0.sx`), the `load` from `dr4` indexed by `r1`, `mov r7, 128`, and that no register above r7 appears in the disassembly (`--imgbig-check`).

**Not proven:** the loaded base is accepted by the device; the store lands; a second loaded base on the next row does not alias; the 8.3 MB BO is fully writable. Those are the T1/T2/T3 questions.

### 3. (B) The end-of-tile path

#### 3.1 Correction to KB 10 §2

KB 10 §2 says B1 "reads into r0, stores at index 0 through an `addr` base, ends with `A.end()`". The draw36 log does not support "index 0": round 7's **B1** was `--eot-store 64`, the **image-store** kernel:

    sr80 → r0, sr81 → r1; r2 = (y << sh) + x; r3 = colour;
    addr(6, IMG); store32(3, 6, 2); end

with the launch word `chunks << 4` (0x20) and the EOT pair at `r32[0..1]`; it wrote four words at the tile origins **[proven: draw36; log7-B1.txt]**. The `--eot-store flag` variant in the script (`addr(2, buf+0xf0000); mov(4, 0x33333333); mov(8, 0); store32(4, 2, 8)`) was **never in the draw36 log** and is **[unknown]** on hardware. The "index 0" sentence describes that flag variant, not the proven run. Treat the proven facts as: the launch word, the EOT slot, `addr`-base + `store32` + `A.end`, and r0..r6; not the flag kernel's specific registers.

#### 3.2 The B1-form probes (`--eot-pbe 0|1|2`)

Every new probe keeps the proven **form**: an `addr` base pair, a `mov` value, `store32`, waits, `A.end`, the launch word `chunks << 4` with chunks = 2, and the EOT slot `r32[0..1]` via `--progs`. The value is a constant `0x33333333` at `buf+0xf0000` instead of the per-pixel colour, because a constant is unambiguous in a read-back. The three shapes differ from each other in exactly one thing:

| shape | kernel | the one variable |
|---|---|---|
| 0 | `addr(2, buf+0xf0000); mov(4, 0x33333333); mov(0, 0); store32(4, 2, 0)` | no `A.end` (96 B) |
| 1 | shape 0 + `A.end()` | the B1 tail (124 B) |
| 2 | shape 1, index from a `mov`-ed r1 instead of r0 | a register index that is not the zero register (124 B) |

The kernel is 96/124 B at `code+0x3040`; the ESL is at `code+0x3000`; the program is `{2, (usc+0x3000) | 8}`. **No fragment block word 2 or 4 is touched.** Shape 3 (the fragment-block programme) is removed: it replaced word 2 (the FS programme) and set word 4 ≠ 0, which is the known −110 (draw59), and `--eot-pbe 3` now exits with that reason.

**What each outcome means.** `EOT probe N: buf+0xf0000 33333333 …` ⇒ the EOT ran and stored ⇒ the launch word, slot, `addr` base and `store32` are all good, and the only question left is the EOT's ability to read the state it needs. `deadbeef …` ⇒ the EOT did not store (or the store was lost); compare shape 0 vs 1 to separate a missing `A.end` from the launch/slot. A fault at an address with the FS-side low word (`0x18001_e0340` in draw59c) ⇒ the EOT's data view is not the main BO **[hypothesis]**.

**Not proven:** any shape on hardware. The dry run cannot execute the store, so its `deadbeef` read-back is expected and says nothing.

#### 3.3 The 12-SR probe (`--eot-sr12`)

B1's proven store form, one store per special register:

    mov(1, 0)
    for N in 0..11: addr(2, buf+0xe0000+4N); get_sr(0, N); store32(0, 2, 1)
    end

Registers r0..r2, 914 B at `code+0x3040`, the same launch word and EOT slot. The read-back is `EOT sr12: buf+0xe0000 …` after `--post-compute`. It answers three things at once: whether the EOT shader can read sr0..sr11 at all; whether any of them is nonzero at entry (a PDS/uniform clue); and whether the draw59c fault was the read-back base rather than the stores. It is a different kernel from B1 (twelve values, twelve bases) but uses only B1's proven store mechanics; the one thing under test is the **source** of the value (`get_sr` instead of `mov`). **[dry; device unknown.]**

#### 3.4 The PBE descriptor hand-over

From the kext (KB 9 §4.2, unchanged): `getEOTProgramVariant` returns one of four precompiled EOT variants; the variant carries a bitmask at `+0x1a0` and 24-byte descriptors at `+0x258 + 24·i`; `emitEndOfTileArgumentsEarly` copies `0x80` bytes per selected descriptor into the **EOT PDS** buffer, and `emitEndOfTileArgumentsLate` emits the state-loader entry (type `0xa`) that points at that buffer **[static]**. The fragment block is the FS's own state: word 4 ≠ 0 is a −110 **[proven: draw59]**, and words 2/4 are not the EOT's program slot. The EOT's program slot is `r32[0..1]` (0x15378/0x15380) **[proven: draw36 / static kext]**.

**Hand-over hypothesis:** the PDS is a firmware-private buffer selected by the EOT variant; userspace cannot name it from the fragment block, and our script has no way to write the `0x80`-byte copy. The missing pieces are the EOT variant pointer (`[fb+0xba8]`, KB 9 §4.2) and the PDS allocation/offset for our job **[unknown]**. A kernel patch could reproduce the copy, but it would need both, and there is no device this round to test a wrong guess; D2 was therefore **not attempted** (no worktree, no patch, no build). This is a deliberate stop, not a proof that the route is impossible.

**Descriptor-free route (unchanged):** FS → tilebuffer (a6223 write), EOT tilebuffer read (a2767) → store. The EOT store half is exactly what §3.2/§3.3 measure; the tilebuffer half still needs the a6223 descriptor and the EOT's read descriptor **[unknown]**. Do not start it until a probe in §3.2 stores.

### 4. (C) Varyings

Deferred. (A) is only **[dry]** until the loaded-base store lands, and (B) has no device result at all. Varyings need an FS input path and the same fragment-block/EOT hand-over that is still open; adding them now would stack an unproven input layout on an unproven output path. No new claim.

### 5. Script and harness changes (all additive; defaults unchanged)

| change | status |
|---|---|
| `--img-rowtab` | new; explicit only; large/odd `--img-big` without it exits with a message pointing at it |
| `--img-imm`, `--img-ds 2`, `--img-da` | retired: clear `SystemExit`; `--img-ds 2` was an assert, now a refusal |
| `--eot-pbe 0|1|2` | rebuilt in B1's store form (addr/mov/store32/end, chunks<<4, r32[0..1], r0..r7); shape 3 rejected |
| `--eot-sr12` | new: 12 SRs into `buf+0xe0000` in B1's store form; mutually exclusive with the other `code+0x3000` probes |
| old `--img-big` immediate path | gone: its immediate is always 0, so it could never store the computed index |

`py_compile` and every `--*-check` pass. The six feature strings match `0d436f6` exactly: `post-render compute` 1/1, `pixels written` 2/2, `FS lin_id` 1/1, `invocations: end of tile` 1/1, `VS threads` 1/1, `img_out` 4/4 (old/new). The intentional vector list is in §1.

### 6. What is not verified

- The loaded-base store, the 256×256 and 1080×1920 row tables, and every EOT probe are **dry-run only**.
- The draw57 cause is still unknown; the row table avoids it rather than explaining it.
- The PBE descriptor hand-over is static decode + hypothesis; no PDS address was captured.
- The descriptor-free tilebuffer route has no new evidence.
- No device access, no kernel patch, no build, nothing pushed.

## Handback-11 tests (draw64–76, device, 2026-12-06)

The eleventh offline round (`245d565`) was reviewed and its proof re-run:
34 same / 6 intentional / 9 new / 0 unexplained against `0d436f6`, every
check ok, feature `grep -c` list identical. Its B1 correction is right: B1's
EOT program word was `0x2 0x3008` (draw36 log), which the new probes use.

**Row table: the base may come from a load** (proven). `--img-rowtab`
(`load32 r6, [dr4 + y]`, `mov r7, hi`, `store32 r3, [dr6], x`) is
byte-for-byte as good as the register path:

| # | test | result |
|---|---|---|
| draw64 | T1 `--rt-apple3 256,128 --img-big 256,128 --img-rowtab` | **10 506 px**, colour = position (pixel 3455 = y 13, x 127) |
| draw65 | T2 256×256 row table | **20 808 px** (= the register path) |
| draw66 | T3 1080×1920 | `CREATE_BO` **EINVAL**: size 0x7e9000 is 4 KiB-rounded; the D21 kernel has 16 KiB pages → rounded to 0x3fff |
| draw67 | T3, one 0x7ec000 BO | fragment −110, MMU fault **write va 0x80053ac80, level 1, requester 0x11** (a valid pixel: row 298, x 496) |
| draw68a | T3 with the image split into 1 MiB BOs (`SplitBO`) | same fault class (va 0x800556400, level 1) |
| draw68b/c | 256×256 row table at `--img-base 0x500000` / `0x1000000` | 20 808 px each — the VA range is fine |
| draw68d | 512×1024 row table (2 MiB, 2 BOs) | fault va 0x800454440 (inside the **first** MiB), level 1 |
| draw68e | 256×256 target, 256×2048 image (2 BOs, writes in the first 256 KiB) | 20 808 px — two BOs are fine |
| draw68f | 256×256 target, 1024×256 image (writes to +0xE5000) | 20 808 px — the whole first MiB is writable |
| draw68g | 512×256 row table | **41 820 px** (area 41 943) |
| draw68h | 256×1024 row table | fault va 0x800432dc0, level 1 |
| draw68i | 64×1024, register path (no load) | 21 008 px |
| draw68j | 256×1024 row table, triangle in the top rows | 18 360 px |
| draw68k | row-table readback after draw68h | 0 of 1024 entries changed |
| draw68l | 256×1024 row table, small triangle in rows ~308–511 | 21 012 px — rows ≥ 256 are fine |
| draw68m | 512×512 row table (~84 k px) | fault, level 1 |
| draw69 | draw68m with 200 waits after the load (`--rowtab-wait 200`) | same fault — not load latency |
| draw70 | draw68m with `--rowtab-mod 64` (stores folded into 64 rows = 8 pages) | **24 192 px, no fault** |
| draw70b/c | `--rowtab-mod 128` (16 pages) / `256` (32 pages) | **44 288 px ok** / fault |
| draw71a | 256×256 `--img-tiled` (32×32 tiles as 4 KiB blocks, x table) | 20 808 px, identical after de-tiling |
| draw71b | 512×512 `--img-tiled` | fault va 0x800427fc0 (tile 39), level 1 |
| draw72 | 512×512 row table, image BO without `BYPASS_DEVICE_CACHE` (`--img-cached`) | same fault |

**The full-screen blocker is now an MMU fault, not the shader.**
[proven] An FS store to a mapped, valid image address faults at page-table
**level 1** (draw57's unmapped holes were level 0) when a heavy job
(≳ 80 k stores) spreads its stores over more than ~16–32 distinct 16 KiB
pages. The same job confined to ≤ 16 pages runs clean; ~50 pages at
~20 k stores also ran clean. It does not depend on the load, the wait
count, the VA, the BO split, the row number, the tile layout or the BO
cache flag. [hypothesis] The page walk on a TLB miss fails while
something invalidates or changes the GPU MMU during the 3D job (the PM
returning or mapping parameter-buffer pages is the first candidate); a
working set that stays in the TLB never walks. Kernel/firmware side:
the T8015 page-table setup, MMU cache invalidation during the fragment
job, and whether the PM's catalogue updates race the USC walks.

**EOT probes (B1 form) — the EOT path reads and stores** (proven):

| # | test | result |
|---|---|---|
| draw73 | T4 `--eot-pbe 1` (128×128) | **buf+0xf0000 = 33333333**, rest deadbeef — the EOT stores |
| draw74 | T5 `--eot-pbe 0` (no `A.end`) | all deadbeef: **the EOT needs the `A.end` tail** |
| draw75 | T5 `--eot-pbe 2` (index r1) | 33333333 — a nonzero index register works |
| draw76 | T6 `--eot-sr12` | **sr0..11 = 3 3 0 0 0x20 0x20 1 0 0x20 0x20 1 0** — the last tile's (x, y) = (3, 3) on 4×4 tiles, 32×32 twice, then a 1 |

No hang anywhere in draw64–76; every fault recovered with the driver reset,
and the post-job compute check passed after each run.

Script changes from the device session (all opt-in, defaults unchanged;
the proof against `245d565` gives 42 same, 7 intentional, 0 unexplained):
- the image BO is rounded to 16 KiB;
- images > 1 MiB become `SplitBO` (1 MiB BOs at consecutive VAs);
- `--img-base`, `--rowtab-wait`, `--rowtab-mod`, `--img-tiled` (with
  host de-tiling) and `--img-cached` (via a `flags` argument on
  `g10p-uapi.BO`, default unchanged);
- a row-table readback after the job.

## MMU level-1 fault resolved + full-screen 1080×1920 image (draw77–78, device, 2026-12-06)

**Root cause of the draw67–72 level-1 MMU fault** [proven]:

1. `g10p-ta.py` ran its initial `control` compute job *before* creating and
   mapping the image BO at `0x800400000` (L1 page-directory entry 2).
2. `pvr_mmu_op_context_destroy()` defers MMU cache flushes on map operations
   (`/* Map flushes can be deferred. */`), relying on `pvr_job_submit()` →
   `pvr_mmu_flush_exec()` to bump `HEAP_MMU_GEN` before the next job.
3. The DEBUG debugfs entry point `pvr_apple_t8015_render_write()` bypasses
   `pvr_job_submit()` and never called `pvr_mmu_flush_exec()`. As a result,
   `HEAP_MMU_GEN[0]` was never bumped after mapping `img`, so the firmware's
   generation check (`fw 0x19cd4(0)`, called by TA dispatch `0xc5a2`) saw
   `old_gen == new_gen` and skipped invalidating context 0.
4. Because PD entry 0 (`buf` at `0x800100000`) and PD entry 2 (`img` at
   `0x800400000`) share the same 64-byte L1 page-directory cache line, the
   `control` compute job left a stale zero for `L1[2]` in the MMU/SLC cache;
   once a heavy fragment job evicted L1 TLB entries (> 16 pages) and re-walked
   L1, it faulted at **level 1** on valid mapped addresses.

Running a 1-workgroup compute job *after* mapping `img` and *before* writing
`apple_g10p_render` (`--pre-flush` in `g10p-ta.py`, saving/restoring
`code[0:0x200]`) triggers `pvr_mmu_flush_exec()` → `HEAP_MMU_GEN[0] +=
0x400000` → full firmware MMU invalidation (`G10P_RGX_MMU_INVAL` level 4) on
the existing TAJ2 module with no kernel rebuild. (In Phase 3, real kernel
render-job submission goes through `pvr_job_submit()`, which already calls
`pvr_mmu_flush_exec()`.)

| # | test | result |
|---|---|---|
| draw77 | 512×512 `--img-rowtab --pre-flush` (same recipe as draw68m) | **84 050 px**, 0 faults (`RGX 0x17040 = 0`), EOT 39 / BG 33, post-render compute 2.5 ms (`0x22222222`), 32/32 compute after ok |
| draw78 | **1080×1920 full screen** `--rt-apple3 1080,1920 --img-big 1080,1920,80,81 --img-rowtab --pre-flush` | **663 552 px written** (exact recipe triangle area, bbox `(108,194)..(971,1727)`, **0 bad pixels** out of 663 552 against `0xff000000 \| (((y << 8) + x) & 0xffff)`), 0 faults (`RGX 0x17040 = 0`), EOT 254 / BG 122, PM returned 37 pages to free list, post-render compute 2.8 ms, 32/32 compute after ok; converted to PNG and displayed in Firefox on the phone's labwc desktop |

Script change: opt-in `--pre-flush` in `device/g10p-ta.py` (dry-run proof
against `9bf5167`: **49 same, 0 intentional, 0 new, 0 unexplained**, all
checks ok). Blocker 1 is closed; **Blocker 2 (real EOT/tilebuffer/PBE output
path)** is now the active front.

## Real hardware PBE colour output (draw79, device, 2026-12-06)

Cross-checking the G10P ISA tables (`a2877`, `a4301`, `a2767`), `bg65.asm` /
`eot01.asm`, and the A12/G11 Mesa port (`OrchardLinux/mesa#44`) resolved the
real colour-output path on G10P:

- **`a6223` (`0x21`) is `texture_load`, not a store** (explaining draw37's 0 px):
  in `bg65.asm` it is followed by `wait a` and `a4301` (`0x09` = `st_tile`,
  matching G11's 8-byte `st_tile` layout; bit 51 selects `ld_tile`).
- **`a2877` (`0x31`) is `image_write_block`** (8 bytes for 2D, identical bit
  layout to G11 `agx_pack.c`: `0x31 | (1<<8) | ((R&0x3f)<<10) | ((C&0xf)<<16)
  | ((T&0xf)<<20) | (0x09<<24) | ((T>>4)<<32) | ((C>>4)<<36) | ((R>>6)<<40) |
  (coh<<44) | (2<<48)`).
- **24-byte G10P `PBE` descriptors are delivered directly in the shader's ESL**
  via the 8-byte `USC Texture` state-loader entry (`tag = 0x17`, `start` at
  15:8, `count` at 25:20, `pbe_va >> 2` at 63:26), with `texture_state_register_count`
  set in the launch / PPP word (`0x13` in CDM launch word 0; `--frag-hdr 0x12`
  in PPP fragment block word 1). No firmware-private PDS pointer is needed.
- **Linear RGBA8 UNORM PBE descriptor** (matching G11 `cmdbuf.xml`):
  `w0 = 2 (2D) | 0<<3 (Linear) | 0x28<<5 (R8G8B8A8) | 0<<12 (UNORM) |
  (0<<15|1<<17|2<<19|3<<21) (RGBA) | (W-1)<<23 | (H-1)<<37`,
  `w1 = (va>>4) | ((W*4 - 16) << 40)`, `w2 = 0` (`AGX_PBE_STRIDE_BIAS = 16`).
  (Note: the earlier `pbe_descriptor()` helper used `channels = 4`, not `0x28`.)
- **`a2767` (`0x71`) in `eot01.asm`** is G10P's 6-byte EOT hardware
  tilebuffer → PBE block writeback instruction (`o3 = 0..15` selects PBE slot;
  next follow-up once tilebuffer `st_tile` is enabled).

| # | test | result |
|---|---|---|
| comp-pbe | Compute PBE probe (`/run/t/test-pbe-comp.py`): 64×64 linear RGBA8 UNORM PBE at `out+0x400`, `USC Texture 0x17`, CDM `0x13`, FS-style `0x31` writing `(1.0, 0.5, 0.25, 1.0)` at `(3, 2)` | **2.8 ms**, `img[2*64+3] = 0xff4080ff` (exact RGBA8 UNORM hardware conversion, 1 pixel changed), 0 faults, 32/32 compute ok |
| draw79 | **256×256 FS → Hardware PBE** (`--frag-prog 6 --frag-hdr 0x12 --img-big 256,256,80,81 --pre-flush`, 84 B FS writing float `(1.0, 0.5, 0.25, 1.0)` via `0x31`, PBE desc at `buf+0xe4000`, zero row table / zero address math) | **20 808 px written**, all **`0xff4080ff`**, EOT 12 / BG 7, `RGX 0x17040 = 0`, post-render compute 2.8 ms, 32/32 compute after ok |

Note: putting the PBE descriptor at `buf+0xe0000` first clobbered `--vs0 3`'s
vertex X-position table at `buf+0xe0000..0xe3000`; moving it to `buf+0xe4000`
resolved that immediately.

Script change: opt-in `--frag-prog 6` in `device/g10p-ta.py` (dry-run proof
against `5ecde8b`: **49 same, 0 intentional, 0 new, 0 unexplained**, all
checks ok).

## Full-screen PBE, hardware varyings (RGB triangle), and on-chip tilebuffer (draw80–90, device, 2026-12-06)

All 11 runs on the existing TAJ2 DEBUG module (`7.3.0-rc1-orchard-apple-16k`),
zero GPU faults (`RGX 0x17040 = 0`), zero hangs, zero reboots, `rmmod 0` and
32/32 post-run compute ok after every single run.

### 1. Hardware varyings: `iter` (`0x11`) & `iterproj` (`0x51`) [device-proven: draw81–83]

- **PPP fragment block (G10 presence `0xc0`)**: word 3 is the 32-bit USC
  address of the CF binding table (4-byte aligned, matching the `0x3` low-bit
  mask in the render emit) and word 4 is `cf.nr_bindings & 0x7f`. (Earlier
  draw59 timed out because `--pbe-desc` overwrote word 4 with a PBE word,
  telling the ISP to fetch a huge garbage binding count from USC offset 4.)
- **CF binding table** (at `code+0x2f00`, `--frag-w3 -1`, identical to G11 /
  G13 `agx_link_varyings_vs_fs`):
  - 4-byte `CF binding header`: `nr_slots` (`1 + nr_user_indices`, slot 0 = W)
    at 7:0, `nr_cf` at 15:8.
  - 4-byte `CF binding` entries: `(components - 1)` at 1:0, `shade_model` at
    4:2 (`3` = Linear, `7` = Perspective, `0` = Flat v0), `source` at 7:5
    (`0` = Varying), `base_slot` at 15:8 (`0` = W, `1` = first user varying
    corresponding to VS `st_var` slot 4), `base_cf` at 23:16.
- **VS / PPP varying state**: `VDM_STATE` word 0 `0x48004000` (class `<= 8`
  outputs), word 3 = `8` (`st_var` slots 0..3 = `xyzw`, slots 4..7 = `rgba`,
  `last` bit `0x80` on slot 7 only); OUTSEL bit 16 (`0x10000`); varying-counts
  block `{0xC0000, counts_32, counts_16}` where `counts_32 = smooth | (flat<<8)
  | (linear<<16)`.
- **G10P `iter` (`0x11`) / `iterproj` (`0x51`) / `ldcf` (`0x91`)** (8-byte form
  with bit 31 set, center interpolation `interp = 0`):
  - `channels` at bits 23:22 is **`channels & 3`** (`1->1`, `2->2`, `3->3`,
    **`4->0`**; confirmed by draw81 vs draw82: `bits 23:22 = 3` only wrote 3
    channels `r4..r6` and left `r7` uninitialized, whereas `bits 23:22 = 0`
    wrote all 4 channels `r4..r7` with `bad_alpha = 0`).
  - GPR32 destination `rN` is `2*N` at bits 15:10 (with bit 9 = 1 for GPR32);
    `cf_I` at 21:16, `cf_J` (W) at 29:24 (for `0x51`).
  - Verified 4-channel encodings: `iter` `r4..r7, cf0` = `0x0000000080002211`;
    `iterproj` `r4..r7, cf1, W=cf0` = `0x0000000080012251`.

### 2. Hardware on-chip tilebuffer: `st_tile` (`0x09`), `ld_tile` (`0x79`), `wait_pix` (`0x48`) & EOT `a2767` (`0x71`) [device-proven: draw84–90]

- **LoadShader tilebuffer config** (matching G11 `agx_usc_shader_g11_frag`):
  bit 8 = 1, `(size_B / 256) << 16`, `layout << 26` (`47` for 32×32 tiles),
  `((sample_size_B / 8) & 0xf) << 32`; PPP fragment word 1 sets tilebuffer
  write mask bits `0xffff8000` (`--frag-hdr 0xffff8012`); `f32[9]` (`0x11f70`)
  = `4` (`8192 / 2048` for 8 B/px 32×32 tile).
- **`st_tile` (`0x09`) & `ld_tile` (`0x79` = `0x39 | bit 6`)**: 8-byte layout
  matches G11 `agx_pack.c` (format at 9:7: `1` = `I16`, `2` = `I32`, `4` =
  `U8NORM`; register in 16-bit halves at 15:10; pixel byte offset at 23:20;
  bit 49 = GPR32 vs GPR16; bit 51 = 1 on `ld_tile`; channel mask at 55:52;
  immediate sample mask `0xff` at 63:56). Note: in `agx2-g10.json`, `0x39` has
  bit 6 as an operand bit, so `0x39 | (1<<6) = 0x79` is G10P's `ld_tile`.
- **Cross-stage tilebuffer handoff**: within a single FS invocation, `ld_tile`
  reads the pre-draw tilebuffer SRAM (draw85/draw89); across stages, BG
  `st_tile` (`0x09` `U8NORM`) writes on-chip tilebuffer SRAM and FS
  `wait_pix(0x8)` (`0x00000848`) + `ld_tile` (`0x79` `U8NORM`) reads it back
  with exact hardware `U8NORM` quantization (`1.0, 0.5 -> 0xff, 0x80 ->
  0x3c00, 0x3804`, draw90).
- **EOT `a2767` (`0x71`, 6 B)**: `71 49 00 51 00 74` (bit 30 = 1, PBE slot 0
  via `USC Texture 0x17`, `r9l = 0`) flushes `st_tile` `U8NORM` tilebuffer
  data out through PBE slot 0 (`0xff4080ff` at pixel 0, draw86–87), while
  `71 49 00 11 00 74` (bit 30 = 0, draw88) uses a different format. With
  `r9l = 0` only a 2×2 block at `(0,0)` is emitted; decoding `r9l` / full-tile
  EOT block writeback is an optional future optimization (FS `0x31` PBE +
  `st_tile`/`ld_tile` already matches Mesa G11 PR #44's full rendering model).

### 3. Device runs (draw80–90)

| # | test | result |
|---|---|---|
| draw80 | **1080×1920 full-screen PBE** (`--frag-prog 6 --frag-hdr 0x12 --img-big 1080,1920,80,81 --pre-flush`) | **663 552 px written**, all **`0xff4080ff`**, EOT 243 / BG 57, `RGX 0x17040 = 0`, post-render compute 2.8 ms |
| draw81 | 256×256 RGB triangle (`--frag-prog 7 --cf-mode linear --vs-rgb --frag-w3 -1 --frag-w4 1 --vcounts 0x40000,0 --ppp apple,outsel=0x10000`, `iter` bits 23:22 = 3) | **20 706 px**, exact interpolated R/G/B corners (`253,1,1` / `1,253,1` / `1,1,253`) and centroid (`87,81,87`), uninitialized A (`r7`) — proved bits 23:22 = `channels & 3` (`3` = 3 ch, `0` = 4 ch) |
| draw82 | **1080×1920 full-screen RGB triangle** (`--frag-prog 7 --cf-mode linear --vs-rgb`, fixed 4ch `iter` `0x80002211`, vertices `(0,0.8) R`, `(-0.85,-0.7) G`, `(0.85,-0.7) B`) | **660 960 px written**, **`bad_alpha = 0`**, bbox `(81,194)..(998,1631)`, exact corners `top(540,195)=0xff0000fe`, `botL(82,1631)=0xff00ff00`, `botR(997,1631)=0xffff0000`, centroid `(540,1152)=0xff555555` (`85,85,85,255`), EOT 245 / BG 51, 0 faults; converted to PNG and displayed live in Firefox on the phone |
| draw83 | **256×256 perspective `iterproj` (`0x51`)** (`--frag-prog 7 --cf-mode persp --vcounts 4,0 --frag-w4 2`, CF0 = W, CF1 = RGBA, `0x80012251`) | **20 706 px written**, `first 6938:0xfffd0101 ... last 58852:0xff01fd01`, all `0xff` alpha, EOT 12 / BG 7, 0 faults |
| draw84 | 256×256 `--frag-prog 8 --tib-fmt i16` (`ld_op` erroneously `0x09`) | 20 706 px all `0x0` (`0x09` is store-only) |
| draw85 | 256×256 `--frag-prog 8 --tib-fmt i16` (`ld_op = 0x79`) | 20 706 px: `ld_tile` (`0x79`) overwrote zeroed `r4` with per-tile pre-draw tilebuffer SRAM (`0xd4140a48` / `0x2281a0a0`) |
| draw86 | 256×256 `--frag-prog 8 --tib-fmt u8norm --eot-a2767` (FS `st_tile` only, EOT `714900510074`, `r9=0`) | **4 px at `(0,0)..(1,1)`**, pixel `0` = **`0xff4080ff`** — proved FS `st_tile` (`0x09` `U8NORM`) writes tilebuffer and EOT `a2767` (`0x71`) flushes tilebuffer to PBE slot 0 |
| draw87 | Same as draw86 + `--f64 7=0xc000,8=0x10000000100` | Same 4 px (`0:0xff4080ff`) — `f64[7..8]` alone does not expand EOT block extent |
| draw88 | Same as draw87 with `714900110074` (bit 30 = 0) | 4 px (`0:0x0 1:0xffff0000 ...`) — bit 30 selects `U8NORM` format in `a2767` |
| draw89 | 256×256 `--frag-prog 8 --tib-fmt u8norm` (same-FS `st_tile` + `wait_pix` + `ld_tile`) | 20 706 px: `0x389d30e5` / `0x3a873834` (valid F16 `[0,1]` decoded from pre-draw `U8NORM` SRAM) |
| draw90 | **256×256 BG → FS tilebuffer round-trip** (`--frag-prog 8 --tib-fmt u8norm --bg-tib-clear`: BG clears tilebuffer via `st_tile` `0x09`, FS reads via `wait_pix` `0x48` + `ld_tile` `0x79`, zero `st_tile` in FS) | **20 706 px written**, all **`0x38043c00`** = exact F16 `(1.0 = 255/255, 0.50195 = 128/255)` across every tile, `RGX 0x17040 = 0`, post-render compute 2.7 ms |

Script changes: opt-in `--frag-w4`, `--vs-rgb`, `--cf-mode`, `--frag-prog 7|8`,
`--tib-fmt`, `--eot-a2767`, `--bg-tib-clear` in `device/g10p-ta.py` (dry-run
proof against `9bf5167`: **49 same, 0 intentional, 0 new, 0 unexplained**, all
checks ok).

**Phase 2.3 complete:** full-screen 1080×1920 rendering, hardware PBE colour
output (`0x31` + `USC Texture 0x17`), hardware linear (`0x11`) and perspective
(`0x51`) varyings, and cross-stage on-chip tilebuffer `st_tile`/`ld_tile`
(`0x09`/`0x79`) are all device-proven with zero faults.

---

## PHASE 3: CLEAN UPSTREAM KERNEL RENDER SUBMISSION (2026-12-06)

Implemented the clean, non-DEBUG upstream kernel render path for Apple A11
(`T8015` / `G10P`) on branch `pr/t8015-gpu-render` in
`OrchardLinux/trees/pr-t8015-render` (branched from `666a4bdb06b5`, zero
DEBUG commits):

1. **`5f689fc0c9eb` — `drm/imagination: apple: Write shader stores out before fragment fences signal`**
   - Extended `pvr_apple.wb_seq` to `wb_seq[APPLE_ENGINES]` so
     `pvr_apple_t8015_write_out()` (`G10P_RGX_CACHE_CMD <- 0x40`) runs for
     both compute and fragment completions (after both Finalize3D and
     fragment retirement stamps land) before signalling fragment fences.
2. **`8e9b37d5be7d` — `drm/imagination: apple: Add A11 (G10P) render stream definitions`**
   - Added `PVR_STREAM_EXTHDR_TYPE_GEOM_G10P = 3U` /
     `PVR_STREAM_EXTHDR_TYPE_FRAG_G10P = 3U`,
     `struct pvr_apple_g10p_{geom,frag}_regs`, and
     `pvr_apple_g10p_cmd_{geom,frag}_stream` in `pvr_stream_defs.c`.
3. **`1b3ec232cfd6` — `drm/imagination: apple: Implement A11 (T8015) geometry and fragment jobs`**
   - Replaced the A10-inherited G10P geometry/fragment placeholders in
     `pvr_apple_g10p_layout.c` with the device-verified `HEAP_GEOM_FRAG`
     layout (`StartTA 0x22` / `wait 0x801` / `FinalizeTA 0x23` + type-5
     free-list bind object; `Start3D 0x24` / `wait 0x201` / `Finalize3D 0x25`).
   - Fixed multi-job geometry command-ring indexing (`cidx = (2 * (seq - 1)) % 256`,
     `WORK_HEAD = (cidx + 2) % 256`) and kept per-engine `R_CTX` persistent
     across jobs (matching `HEAP_CTX_STATE` for compute).
   - Wired `prepare_geom`, `prepare_frag`, `write_geom`, `write_frag`,
     `frag_ring`, and `frag_retired` (`HEAP_STAMP + 0x24`) into
     `pvr_apple_chip_t8015`, removing the compute-only `prepare_job` gate.

### Device verification (`device/g10p-render.py` — pure UAPI, zero debugfs)

Built `powervr.ko` out-of-tree against `7.3.0-rc1-orchard-apple-16k` with
`clang-19` (zero warnings) and verified on the live iPhone 8 Plus (`D21`,
`apple_perf_state=1`, 31.6–33.7 °C) using only standard `DRM_IOCTL_PVR_*`
ioctls (`CREATE_VM_CONTEXT`, `CREATE_BO`, `VM_MAP`, `CREATE_FREE_LIST`,
`CREATE_HWRT_DATASET`, `CREATE_CONTEXT(RENDER)`, `SUBMIT_JOBS([GEOM, FRAG])`,
`SYNCOBJ_WAIT`) and immediate CPU framebuffer readback (no `--pre-flush`,
no `--post-compute`):

| test | result |
|---|---|
| `g10p-render.py --size 256,256 --count 1` | **8.0 ms**, **20 808 px**, `bad_a=0`, `BL=(250,2,4,255)` `BR=(2,250,4,255)` `TOP=(1,2,251,255)` `CTR=(85,86,85,255)`, `fault 0`, `rmmod 0` |
| `g10p-render.py --size 256,256 --count 5` | **5/5 frames** (rotating RGB palettes), **2.8–3.0 ms/frame**, **20 808 px/frame**, `bad_a=0`, `fault 0` |
| `g10p-render.py --size 1080,1920 --count 3` | **3/3 full-screen frames**, **3.3 ms/frame**, **663 552 px/frame**, `bad_a=0`, `CTR=(85,85,85,255)`, `fault 0` |
| Compute interop (`g10p-uapi.py`) right after 8 renders | **2.8 ms**, **4096/4096 correct**, `0 wrong`, `0 stray`, `rmmod 0` |
| `g10p-render.py --size 256,256 --count 135 --quiet` | **135/135 frames** (270 jobs across `R_CMDRING` + event-ring 256-entry wrap), avg geom 210 µs / frag 2.66 ms, `fault 0`, `rmmod 0` |
| `g10p-render.py --size 256,256 --count 265 --quiet` | **265/265 frames** (530 jobs across 2× `R_CMDRING`, work-ring 0/1, scheduling token `0xff -> 0x100`, `frag_retired` low-byte, and 2× event-ring wraparound), avg geom 213 µs / frag 2.67 ms, `fault 0`, `rmmod 0`, battery steady 33.7 °C |

**Phase 3 kernel render submission COMPLETE.** Next: Mesa G10P bring-up (porting
the small G10P deltas onto `OrchardLinux/mesa` PR #44) and opening the clean
OrchardLinux PR when ready.
