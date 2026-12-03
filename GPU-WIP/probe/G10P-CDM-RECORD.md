# G10P compute dispatch record — offline RE of AGXMetalA11 (2026-11-30)

Source: `AGXMetalA11` (`/System/Library/Extensions/AGXMetalA11.bundle`) from the
iOS 16.7.16 (20H392, iPhone10,2) dyld shared cache, extracted with
`ipsw extract --dyld` then `ipsw dyld extract … AGXMetalA11`. The image keeps its
C++ symbols, so every function below is named. Addresses are the cache VAs. No
Apple bytes are kept in this repository; only the layout and formulas.

Why offline: the A10's first shader (OrchardLinux/gpu run 66) used words captured
under a jailbroken iPadOS. The same capture failed to come up on the D21
(palera1n rootless on iOS 16.7.16 never brought up its telnetd), so the G10P
record is reconstructed from the Metal driver instead.

## Call path

```
-[AGXA11FamilyComputeContext dispatchThreadgroups:threadsPerThreadgroup:]   0x209ddfdb4
 └ ComputeContext::executeKernel                                             0x209de8038
    └ ComputeService::executeKernelCommonImpl  (grid/threadgroup state)      0x209de5c4c
       └ ComputeContext::performEnqueueKernel                                0x209de3878
          ├ ComputeUSCStateLoader::emitComputeProgramVariantAndArguments    0x209dac2d0
          │    writes the argument tables, the program's data blob, then
          │    THE CDM KERNEL RECORD (tail, 0x209dac824..0x209dac954)
          └ agxaReserveCDMTokenSpace                                         0x209da1ad0
```

## The record (default threadgroup distribution: 8 words, 0x20 bytes)

Written at the stream pool's write pointer (`pool[idx].+0x28`, advanced by 0x20):

| word | value | notes |
|---|---|---|
| 0 | `prog[+0x788]` | header, fixed per compiled program (formula below) |
| 1 | `data_va` with bits 0..5 replaced by `prog[+0x78c]` | `data_va` = this dispatch's copy of the program data blob (64-byte aligned in data pool `+0xc8`) |
| 2 | `grid.x * tg.x` | total threads per dimension |
| 3 | `grid.y * tg.y` | |
| 4 | `grid.z * tg.z` | |
| 5 | `tg.x & 0x7ff` | threads per threadgroup |
| 6 | `tg.y & 0x7ff` | |
| 7 | `tg.z & 0x7ff` | |

Two other variants exist: distribution 3 (0x20 bytes, header pair at
`prog[+0x7a8/+0x7ac]`, grid counts not multiplied) and distribution 2 (0x1c bytes,
header at `prog[+0x7c8]` and a 64-bit field). The A10's record
(`0x2103, data, code, 0, 0, 0, 0x40000000, 0`) has a different layout: G10P
carries the grid in the record.

## No PDS: the data blob is an ESL program run by the USC

G10P has no PDS stage for compute. Word 1 of the record points at an **ESL
("encoder state load") program**, built once per kernel by
`ESLStateLoadEncoderGen1` (ctor `0x209deae00`, `finish()` `0x209deb544`) and
copied per dispatch by `emitUscStateLoad<LdShdrTransformCompute>` (`0x209debaa8`),
which only patches buffer addresses into its DMA instructions. It is USC code:
it ends with the same `stop` the A10 uses.

`finish()` emits, in order:

1. the **LoadShader** word (8 bytes, from encoder `+0x60`). This launches the
   kernel;
2. an optional 4-byte word `0x58 | n<<8 …` (encoder `+0x5a` nonzero);
3. either `0x0108` (**stop**, 2 bytes) when the encoder has no continuation
   (`+0x30 == -1`), or `0x0038` plus a 6-byte jump
   `0xc040 | ((addr>>1)&0x7fff)<<17, addr>>16` to it.

The DMA instructions (uniform/image/sampler loads) come before these;
a kernel with no buffers has none. So **the trivial ESL program is
LoadShader (8 B) + `0x0108` (2 B)**.

### LoadShader word (`ProgramVariantESLState` 0x209e18214..0x209e182c0, then the
variant ctor 0x209e02ed4 and `setComputeImageBlockData` 0x209dec200)

| bits | value |
|---|---|
| 0..3 | `0xf` |
| 4..7 | temp registers: `ceil(max(2*regs-1, 0)+1 … /16)` chunks of 16, 16 encoded as 0 (`encodeTmpRegSize`: `TmpRegChunk`=16, `MaxTmpRegChunks`=16) |
| 8 | threadgroup (local) memory used |
| 16 | 1 = no imageblock data (compute without imageblocks) |
| 17..21 | local memory in 2048-byte chunks, 32 encoded as 0 (`encodeLmSize`) |
| 22..35 | imageblock fields (0 here) |
| 36..37 | `state+0x348 >> 6`, capped at 3 (unknown; 0 for a trivial kernel, to be checked) |
| 38..63 | kernel USC address `>> 6` (low 32 bits of the VA; 64-byte aligned) |

## Address window

Word 1 and the LoadShader address are 32-bit. The driver keeps the ESL copies
and the shader code in heaps whose GPU VA is `offset + 0x1100000000` (the
variant ctor adds that constant at `0x209e045ac`), which is exactly what the
AGXG10P kext writes to `P+0x10/+0x18`. So the ESL blob and the kernel must sit
in the 4 GB window at `0x1100000000`; our layout already sets those two bases.

## Stream

- Record per dispatch (above), then **`0x80000000`** to end the stream
  (`endComputePass` 0x209de4ce8); the same word our null job uses.
- `0xc0000160` is written after a dispatch only for the special pools
  0x17..0x19; not needed for a plain dispatch.

## Header formula (`ComputeProgramVariant` ctor, 0x209e04988..0x209e04a50)

`R = prog[+0x278]` is the **ESL encoder** (not the compiler reply):

```
t   = max(R[+0x54], reply_field_6) + 0x1f          ; register/temp count, rounded
h0  = (t < 0x20) ? 3 : ((t>>5) == 8 ? 1 : (((t>>4) & 0xe) | 1))
h0 |= ((R.u8[+0x58] << 1) + 0xe) & 0x1f0
h0 |= ((R.u8[+0x00] << 7) + 0x180) & 0xe00
w1lo = (shared-size granule term from max(R.u8[+0x50], R.u8[+0x24])) << 2 & 0x3c
     | ((R[+0x10] - R[+0x8]) < 0x100 ? (R[+0x10]-R[+0x8]) >> 6 & 3 : 0)
prog[+0x788] = h0, prog[+0x78c] = w1lo
```

- `R[+0x10] - R[+0x8]`: ESL program size; `(size >> 6) & 3` is the number of
  extra 64-byte lines when the program is under 0x100 bytes.
- `R.u8[+0x58]`: highest shared register written by the ESL DMAs (0 with no
  buffers). `R.u8[+0x24]`: the kernel's register count from the compiler reply.
  `R.u8[+0x0]`, `R[+0x54]`, `R.u8[+0x50]`: 0 after the ctor; not set on the
  trivial path as far as read.
- The globals are `TmpRegChunk` = 16 and `MaxTmpRegChunks` = 16.

**Trivial kernel (one thread, no buffers, ≤ 32 temps):** word 0 = `3`; word 1
low bits = `4` (one 16-register chunk); so the record is
`{3, esl_off | 4, 1, 1, 1, 1, 1, 1}`, then `0x80000000`.

## First G10P shader tests (proposed)

Map one page at `0x1100000000` (ESL at +0, kernel at +0x40), stream in the
existing data page:

- **14a** ESL = `0x0108` only (no LoadShader): CDM fetches and runs the state
  program, no kernel. Record `{3, 0x1100000000_lo | 4, 1,1,1, 1,1,1}`, `0x80000000`.
- **14b** ESL = LoadShader(kernel at +0x40, 1 chunk, no LM, no imageblock) +
  `0x0108`; kernel = `0x0108`.
- **14c** a store-marker kernel writing a known value, once 14b passes.

## Results (2026-11-30, DEBUG commit c4e19639afda)

| test | result |
|---|---|
| control null job | stamp 1, fault 0 |
| 14a: record + ESL `stop` | stamp 1, fault 0 |
| 14b: record + ESL LoadShader + `stop`; kernel `stop` | stamp 1, fault 0 |

Clean rmmod, 27.5 → 28.3 °C, watchdog never fired, no GPU errors in dmesg.
A completion with no fault does not show that the USC ran either program:
neither has a visible effect. 14c (a kernel that stores a marker) is the proof.

## Results 14c/14d (2026-12-01, DEBUG commit 705a2d168eb5)

Store-marker kernel (`mov_imm` ×3, `device_store i32 r0 -> [r2:r3]`, `stop`;
target `0x1100000800`): both modes complete (stamp, fault 0, no GPU errors) but
**the marker is not written** (target reads 0). 14d (Apple's `00de 0000 0040`
before `stop`) is the same. So far nothing shows that the CDM runs our record,
the ESL program or the kernel: every result so far is also what we'd see if
the record were skipped.

Next: make the fetch observable. Point record word 1 at an unmapped
address in the code window; an MMU fault means the CDM reads the ESL program.

## Results 14e (2026-12-01, kernel rebased on OrchardLinux main, DEBUG f8f8180401dc)

| test | result |
|---|---|
| control, 14b | stamp, fault 0 (as before, new base) |
| 14c | completes, marker still 0 |
| **14e**: record word 1 → code base + 128 MiB (unmapped) | **job times out (-110), stamp 0**; no fault reported (no T8015 fault path yet) |

So the CDM reads the record and fetches the ESL program from word 1: the
record format is right at least that far. The failure in 14c is after that:
LoadShader, the kernel, or the store. rmmod still works after the hang
("GPU did not retire its jobs before removal").

Next tests to localize: LoadShader pointing at an unmapped kernel address
(hang ⇒ LoadShader is decoded and the USC fetches the kernel); then the
store target unmapped (hang ⇒ the store executes).

14f and 14g are built (DEBUG fff42f5cc2fd) and not run yet: f points
LoadShader at `0x1108000040`, g points the store at `0x1108000000`.

## Where the bytes come from

Every word the tests write is built in the driver from the layouts above:
the record and LoadShader from AGXMetalA11's code paths, the kernel's
`mov_imm`/`device_store`/`stop` from the public AGX encodings (dougallj's
applegpu, read as documentation), checked against the field statistics of
Apple's G10P driver kernels. The only words taken directly from Apple code
are the `stop` value `0x0108` and the 6-byte `00de 0000 0040` tail tried in
14d. No Apple binary or kernel is copied into this repository.

## Result 14f (2026-12-01, second v3 boot)

Control and 14b pass; **14f hangs (-110, stamp 0)**, no fault reported,
`rmmod` OK, battery 29.4 → 29.8 °C. So the ESL program runs, LoadShader is
decoded as laid out above, and the USC fetches the kernel from its address.
What's left of 14c's failure is in the kernel itself or its store: 14g next.

## Apple's own one-thread store kernel, and the CDM barrier (2026-12-02, offline)

**`progress_marker_compute`** (`ds-g10p/00__agc.main`, "compute-progress-
marker-driver-gen3") is AGXMetalA11's internal kernel that writes a progress
byte, 14 bytes:

```
12 00 01 00                 h0 = 1 (A11 4-byte form; 0x12 is icmpsel on G13)
45 00 00 09 00 f0 10 00     device_store i8, mask x, h0 -> [u0:u1 + 0]
08 01                       stop
```

Its address comes from uniforms u0:u1, which the ESL loads from a buffer
binding. `ComputeContext::issueProgressMarkerDispatch` (`0x209de81ac`):

- allocates one byte in data pool 0x14, zeroes it, binds its GPU VA at
  encoder `+0x33e0` (dirty bits `+0x3648 |= 1<<58`, `+0x3668 |= 1`);
- if `+0x578 == 1`, writes **`0xc0000160`** into pool 0x17 before the dispatch;
- calls `executeKernel(pool 0x17, grid {1,1,1}, tg {1,1,1})`, the same grid
  as our tests;
- if `+0x578 == 1`, writes `0xc0000160` again after it.

`dispatchThreadgroups` also uses **pool 0x17**, so 0x17 is the compute
encoder's ordinary CDM stream. (The note above, "only for the special pools
0x17..0x19", is true but misleading.)

**CDM barrier tokens** (single-token `AGXA11FamilyComputeContext` methods):

| method | token |
|---|---|
| `dispatchInvalidateOnly` | `0xc0000020` |
| `dispatchWaitFlush` | `0xc0000080` |
| `dispatchFenceOnly` | `0xc0000100` |
| `insertCompressedTextureReinterpretationFlush` | `0xc000017c` |
| `ComputeService::executionBarrier`, `encodeBarrier` | **`0xc0000160`** = invalidate + bit 6 (flush, by elimination) + fence |

Where `0xc0000160` is written:

- `executeKernelInternal`: after every dispatch, when `+0x578 == 1`;
- `memoryBarrierWithScope:`/`…WithResources:`: when `dispatchType == 1`;
- `endComputePass`: right before the `0x80000000` terminator, when the encoder
  tracked resources (`+0x3630/+0x3638` counts) and a state flag is 1;
- also the progress marker, blits, indirect compute.

`+0x578` is the first word of the encoder config; its meaning (serial or
concurrent) isn't settled.

**Our stream had no barrier at all.** If the store stays in a GPU cache that
only a CDM flush writes back, the host never sees it. And if that cache is
virtually tagged, an unmapped target wouldn't fault either (14g). Test
**14m** (DEBUG `b9e09eeca41a`): 14c's kernel storing into the data page,
stream = record, `0xc0000160`, `0x80000000`.

Store encoding cross-check (corpus, long-form stores): in `agc.main`
programs, register-base stores with bits 44..47 = `d` (ours) are the most
common (8 of 22); the progress marker's `f` (uniform base) is unique. So our
store's form is ordinary.

**14m result (2026-12-02):** stream `{3, 4, 1,1,1, 1,1,1}`, `0xc0000160`,
`0x80000000`. The job completes (stamp 2, no fault), CDM SERV = 1, no MMU
fault, no firmware fault record, data-page target still 0. The CDM accepts
the barrier token (no hang), but the store still doesn't show. A missing
flush isn't the whole story, or the store never executes.

### Rebuilding Apple's progress-marker dispatch: how far offline gets (2026-12-02)

- **Record:** by the header formula above, a kernel with ≤ 32 temps whose ESL
  writes no shared registers gives word 0 = `3`, which is ours. (If the ESL
  writes u0:u1, `R.u8[+0x58]` adds `0x10`.) Grid and threadgroup are
  1x1x1 for the marker, as ours.
- **How a buffer address reaches the kernel:**
  `emitUscStateLoad<LdShdrTransformCompute>` (`0x209debaa8`) patches the ESL
  copy per dispatch in two ways:
  - `word += addr << 24` (a 40-bit address at bit 24 of an 8-byte word);
  - six halfwords where +0 and +6 are kept from the template and
    +2/+4/+8/+a take the address's four 16-bit parts. That is **two 6-byte
    instructions with 32-bit immediates**, the shape of a `mov_imm` pair
    loading a 64-bit register pair.
- `ESLStateLoadEncoderGen1` itself only emits image, sampler and *indirect*
  uniform loads. `addIndirectUniformDMA` (`0x209deb35c`) writes `0x02d2`,
  `0x020e` (iadd) and `0x18`/`0x38`-based loads, per 32 uniforms. The
  template for a **direct** buffer address (the `mov_imm` pair's headers)
  isn't built there; it comes with the compiled program, so offline it
  can't be copied byte for byte without the compiler's output.
- Our kernel does the same thing itself (`mov_imm` r2, r3 from the
  kernel), which Apple's register-base stores (`agc.main` 03 and others)
  show is a legal way to address a store.

**Conclusion:** our record, grid and store form match Apple's; the ESL
differs only in having no address load, which our kernel replaces. Exact
replication needs either an iOS capture or the compiler's ESL template.
The open question is still whether any thread executes, and the
cheapest decisive test is a kernel that never stops (branch to itself):
a hang (job timeout) means threads run. It costs a reboot to recover the
GPU.

## 14n: the kernel runs (2026-12-02)

Kernel `00 c0 00 00 00 00` (jmp_exec_any +0), `40 c0 46 00 00 00` (ESL-form
absolute jump to itself), `08 01` (stop). **The job hangs**: wait returns
-110 after 2 s, stamp stays 1, no MMU fault, no firmware fault record.
`rmmod` works ("GPU did not retire its jobs before removal"); the desktop
and Wi-Fi stay up.

**CDM DEBUG_STATUS (RGX +0x11260) counts while the kernel runs:**

| time (s) | DEBUG_STATUS cdm |
|---|---|
| 2002.32 | job submitted |
| 2004.32 | 0x4dbc69 (5.09 M) |
| 2015.15 | 0x1f2b85a (32.7 M) |
| 2017.21 | 0x242a898 (37.9 M) |

A steady ~2.55 M/s that extrapolates to zero at the submission. After the
completed kernels it read 1 per kernel (14b-14m), where every kernel fits in
one 64-byte line, so it plausibly counts instruction fetches (or loop
iterations). SERV stays 1 (one kernel launched).

So **threads execute**: the launch, the register count and the LoadShader
fields are good enough, and the store kernels ran too (one fetch each). What
stays open is the store itself: it neither writes nor faults, even to an
unmapped address (14g). That points at the data path rather than the kernel:

1. data accesses may use a different MMU context than instruction fetch
   (a per-job data context in the firmware's command that we leave zero),
   one where stores are dropped and faults aren't reported;
2. the store needs something G13 doesn't (a field in the 8-byte form or a
   `wait` before `stop`), though Apple's progress marker has neither;
3. the target's mapping (permissions or cacheability) on the data path.

Next (offline): compare the compute command we submit with the kext's, for
VM/context and data-master fields; then a store with Apple's progress-marker
bits (`f0`, i8) as a cheap cross-check.

## After 14n: the data path (offline, 2026-12-02)

**The fault register proves nothing.** RGX `+0x17040`/`+0x11108` have read 0
in every dump, including during and after the fetch hangs. So 14g's "no
fault on an unmapped store" doesn't show that the store never issued. Reads
through our page tables work (stream, ESL, kernel fetch); writes may not.

**Compute command vs the kext's:**

- RGX `+0x14020` = `cmd+0x68` = the userspace command's `+0x58`, which
  AGXMetalA11's `ContextSwitcherGen2::setupComputeCommand` (`0x209dad3f8`)
  fills with a 0x50-byte, 16-aligned buffer from pool 10 (a CDM context
  save/resume area, by its owner's name). We pass 0.
- Per-unit RGX `+0x118d0` = `(base + i*stride) | flags<<1 | 1` from job
  `+0x4a0..+0x4ac` (kext `0x43594`); the kext writes 0 when the stride is 0,
  so it's optional (per-pipe scratch, probably).
- RGX `+0x10200` = context ID `<< 8`; we use 0 (context 0 = our VM).

**Kext GPU VA regions** (`0x4b3a8..0x4b588`): addresses are sorted into
regions 0..12. Region 0 < `0x1100000000` (our data page); 1 the code window
`0x11xxxxxxxx`; 2 `0x12..`; 3 up to `0x14ffc00000` (P+0x00 + P+0x08); 4 `0x14..`;
5 `0x15..0x18..`; 6..12 at `0x80xxxxxxxx`. Regions 1, 2 and 5 get special
handling (`tst 1<<region, 0x26`). The PTE bits themselves are built
through virtual calls (`updateGPUPageTable`), not traced yet.

**14o (built, DEBUG `c4da6e733c33`):** stores with the CDM barrier into
eight pages, each differing in one property:

| o# | VA | region | PTE bits |
|---|---|---|---|
| 0 | `0x203000` (data page) | 0 | SLC bypass |
| 1 | `0x1300000000` | 3 | bypass |
| 2 | `0x8000200000` | 6 | bypass |
| 3 | `0x240000` | 0 | cache-coherent |
| 4 | `0x244000` | 0 | coherent + bypass |
| 5 | `0x248000` | 0 | none |
| 6 | `0x24c000` | 0 | bypass + bit 1 |
| 7 | `0x250000` | 0 | bit 1 |

All targets are mapped, so none should hang.

## 14o result, and the mov_imm question (2026-12-02, fresh boot)

**14o:** all eight targets complete (job 0, no fault) and none is written:
data page, `0x1300000000` (region 3), `0x8000200000` (region 6), and pages with
cache-coherent / no bits / bit 1 / bypass + bit 1. Each kernel carried its own
address (checked in the printed bytes). So neither the VA region nor the PTE
bits explain it.

**The registers may never be loaded.** Our kernels set r0, r2 and r3 with G13's
6-byte `0x62` mov_imm (`62 01 …`, `62 09 …`, `62 0d …`), but Apple's own
one-thread store kernel sets h0 with a **4-byte `0x12` form** (`12 00 01 00`),
and the ISA notes never settled which encoding is the A11's mov_imm (both
`0x62` and the `0xc2`-byte family occur). If `0x62` isn't a move, the store
went to address 0, which the kernel VM leaves unmapped, and the A11's MMU
faults never show in what we read. That fits 14c-14o.

Built (DEBUG `5f83ab985a78`):

- **14p:** the six halves h0, h1 (marker) and h4..h7 (address) loaded with
  `0x12` (`0x0012 | half << 9`, imm16), then the same store into the data page;
- **14q:** 14c's `0x62` kernel with a page of `0xaa` at GPU VA 0. A changed
  word there means the store issues and the moves don't.

Both also report the canary page. All targets are mapped: no hang expected.

## 14p/14q results, and what 14n did not prove (2026-12-02)

- **14p** (registers loaded with Apple's 4-byte `0x12` form, store into the
  data page): completes, target 0, canary at VA 0 unchanged.
- **14q** (14c's `0x62` kernel, `0xaa` page at GPU VA 0): completes, canary
  unchanged.

Neither move encoding produces a write. **Correction to 14n:** its loop
chained `jmp_exec_any +0` and the ESL-form `0xc040` absolute jump. The
latter is probably unconditional, so the hang shows that the kernel's code
runs, **not that any lane is active**. With an empty execution mask, moves
and stores are skipped and an unconditional jump still loops: that fits
every result. Built (DEBUG `558654fed6dc`):

- **14r:** `jmp_exec_any` to itself alone, then stop. A hang means a lane is
  active (or the word isn't a branch, if it completes).
- **14s:** the `0xc040` jump alone. A hang confirms it was 14n's loop.

Each hang needs a reboot: 14r first. If 14r completes (no active lane), the
dispatch's thread setup is the problem: record words 2..7, the header,
LoadShader bits.

## 14r result: lanes are active (2026-12-02)

**14r** (`jmp_exec_any +0` alone, then stop) **hangs** (-110, CDM
DEBUG_STATUS counting, `0x4dbcef`); rmmod OK, no errors, 36.4 °C. `jmp_exec_any`
loops only while a lane is active, so the dispatch does start threads with
a live execution mask. The empty-mask theory is out; 14s isn't needed.

So threads run, yet neither move form plus a store writes anything. Next,
test the moves without a store (built, DEBUG `7fd8f7fe8e9b`):

- **14u:** `0x62` moves r0 = 0, r1 = `0x2b`; `if_icmp r0l, ueq r1l, 0x2a`
  (bytes `52 00 42 a0 02 00`, G13 layout); `jmp_exec_any +0`; stop. Must
  **complete**: the compare turns lanes off. If it hangs, `if_icmp` isn't
  doing what G13's does.
- **14t:** the same with r1 = `0x2a`: **hangs** if the `0x62` move loaded r1.
- **14v:** 14t with Apple's `0x12` moves.

Each boot: 14u first, then one of 14t/14v (the hang ends the boot).

## 14u result: the branch question reopens (2026-12-02, fresh boot)

**14u** (`62 01 00…` r0 = 0, `62 05 2b 00 00 00` r1 = `0x2b`,
`52 00 42 a0 02 00` if_icmp r1l == `0x2a`, `00 c0 …` jmp_exec_any +0, stop)
**hangs** (-110, CDM DEBUG_STATUS `0x4dbee9`), where it should have completed.
14t was not run. rmmod OK, no errors; battery 37.2 °C (close to the 38 °C
stop line: let it cool before the next run).

Three readings, none settled:

1. `if_icmp` doesn't clear the mask as G13's does (G10P encoding or
   operand types differ);
2. the move didn't load r1, and whatever r1 held equalled `0x2a` (unlikely);
3. **`0xc000` doesn't test the mask on G10P**: then it's an unconditional
   jump, and 14r showed only that code runs, not that lanes are active.

Built (DEBUG `f85bdc3d3ac6`): **14w**, `jmp_exec_none +0` (`0xc020`), then
stop. **Completes**: the branches test the mask and a lane is active, so 14r
stands and reading 1 is the likely one. **Hangs**: the `0xc0x0` jumps ignore
the mask (or no lane is active), and no branch test so far says anything
about lanes.

## 14w result: branches test the mask; lanes are active (2026-12-02, fresh boot)

**14w** (`20 c0 00 00 00 00` jmp_exec_none +0, stop) **completes** (job 0,
stamp 2); 33.5 °C. So the `0xc0x0` branches do test the execution mask, and
**14r stands: lanes are active**. 14u's hang lies with our `if_icmp`
operands (r1l type bits, imm B) or with the move.

Apple's kernels contain `52 00 00 00 00 00` (kernel 79; G13: `if_icmp r0l,
ueq 0, 0`, keeps a lane only while r0l is 0) and many `d2 xx <imm32>`
instructions (a possible second move form; not decoded). Built (DEBUG
`81ca4666d583`):

- **14x:** `0x62` r0 = 1, Apple's `52 00 00 00 00 00`, `jmp_exec_any +0`,
  stop: **completes** if the move loaded r0;
- **14y:** the same with r0 = 0: must **hang** (run last; it ends the boot).

## 14x result (2026-12-02, same boot as 14w)

**14x** (`62 01 01 00 00 00` r0 = 1, Apple's `52 00 00 00 00 00`,
`00 c0 …` jmp_exec_any +0, stop) **hangs** (-110, CDM DEBUG_STATUS `0x4dbbcf`);
14y not run; 34.8-35.0 °C, no errors. Under G13 rules the `if` should have
turned every lane off (r0l = 1) and the job would complete.

applegpu (read only) confirms our bytes are G13's `mov_imm r0, 0x1` (0x62,
bit 8 = 32-bit destination, register in bits 9..14, 6 bytes with bit 15 = 0).
G13's 16-bit move is `62 00 <imm16>` (4 bytes), so Apple's `12 00 01 00` is
**not** G13's mov_imm: the A11 move encoding may differ from G13's.

So far, with lanes active (14r, 14w):

| what we assumed from G13 | evidence on the A11 |
|---|---|
| `0x62` mov_imm loads a register | no effect seen in any test (store, 14u, 14x) |
| `0x52` if_icmp gates lanes on r0l | no effect seen (14u, 14x) |
| `0x45` device_store writes | no write ever seen |
| `0xc000` / `0xc020` branch on the mask | **works** (14r hangs, 14w completes) |

Only the branches behave as G13's do. Either the A11 ALU/move encodings
differ from G13's (Apple's own kernels use `0x12` 4-byte forms and many
`d2 xx <imm32>` instructions we can't decode), or one shared cause (for
example register allocation: the LoadShader temp-register count) makes
every register write a no-op. Next offline: decode `0x12` and `0xd2` from
Apple's kernels in context, and check the LoadShader/record register counts
against Apple's.

## The A11's move is probably `0xd2`, not `0x62` (offline, 2026-12-02)

**From AGXMetalA11.** `ESLStateLoadEncoderGen1::addIndirectUniformDMA`
(`0x209deb35c`) builds three instructions per 32 uniforms:

1. `0x02d2 | imm32 << 16` (6 bytes): **a register loaded with a 32-bit
   immediate** (the byte offset), opcode byte `d2`, D in bits 9..14;
2. `0x020e | …` (iadd, 8 bytes): base register + that register;
3. `0x18` (or `0x38` from uniform 128 up) `| u << 9 | 3 | count << 21 |
   reg << 27 …` (8 bytes): the uniform load itself.

**From the corpus.** Apple's kernels are full of `d2 xx <imm32>`:
`d2 10 80 ff ff ff` (`0xffffff80`), `d2 1a ff ff 00 00` (`0xffff`),
`d2 12 ff 03 00 ff`, `d2 08 de 02 00 00`: the constants a compiler emits for a
32-bit move. G13's `if_icmp` is `0x52` with bit 7 clear (Apple's
`52 00 00 00 00 00`, kernel 79); with bit 7 set the A11 uses the same
low-7 opcode for a move. So **the A11's 32-bit `mov_imm` is very likely
`0xd2`**. G13's `0x62` (which every test kernel since 14c used) does
something else here, which fits 14c-14x: the branches work, the moves don't.

**Store layout cross-check** (G13 fields; our 8-byte store is right: the
progress marker frames only with an 8-byte store):

| store | F | mask | data | base | index |
|---|---|---|---|---|---|
| ours | i32 | x | r0 | **r2:r3** (register) | imm 0 |
| Apple 79 | i32 | xyzw | r0..r3 | **u0:u1** (uniform) | r5 << 2 |
| Apple progress marker | i8 | x | h0 | **u0:u1** | imm 0 |

Kernel 79 writes no register before its store: data, index and base all
come from the state loader. Apple uses register bases too (297 register-base
vs 325 uniform-base long stores in `main` programs), so our form is legal.

**Built** (DEBUG `f8f652841673`):

- **14A:** `0xd2` moves: r0 = marker; address with D = 2, 3, then D = 4, 6
  (the right r2:r3 whether D counts registers or halves); our store into the
  data page; `0xaa` canary at VA 0. No hang possible (all mapped).
- **14B:** `d2 00 01 00 00 00` (r0 = 1), Apple's `52 00 00 00 00 00`,
  `jmp_exec_any +0`, stop: **completes** if the move loaded r0 (hangs
  otherwise; run last).

The framing of this section used a small framer over
`kb/A11-GPU-G10P-LENGTHS.json` (6 bytes by default, 2 for `0x0108`/`0x0008`,
per-word A11-only lengths); `tools/g10p_lengths.py` itself imports
applegpu and wasn't run.

## 14A/14B results: the first register write that works (2026-12-02, fresh boot)

| test | kernel | result |
|---|---|---|
| **14B** | `d2 00 01 00 00 00` (r0 = 1), `52 00 00 00 00 00`, `00 c0 …` loop, stop | **completes** (job 0, stamp 3): the move loaded r0 and the `if` turned the lanes off |
| **14A** | `0xd2` moves (r0 = marker; D = 2, 3, 4, 6 = data-page address), our store, stop | completes; data-page target 0, VA-0 canary unchanged |

32.8-32.9 °C, no errors, GPU not hung.

**Confirmed: `0xd2` is the A11's 32-bit move, and `0x52` (bit 7 clear) is
G13's `if_icmp`.** 14x failed because of the `0x62` move, not the `if`.
Every earlier store test loaded its registers with `0x62`, so those results
say nothing about the store.

With registers loaded correctly, the store still writes nothing at either
target. Open: the `0xd2` D unit (registers or halves: 14A covered both for
the address, r0 is D = 0 either way), and the store itself (`0x45` may
differ on the A11 as `0x62` did; Apple's stores take uniform bases).

**Built next (DEBUG `a904a2116394`), runs on the 14A/14B boot (GPU not
hung):** 14h/14i's Apple endings again, now with `0xd2` moves (14h/14i
loaded nothing). **14C:** store, `41 01 00 80`, stop (kernel 79's ending);
**14D:** store, `de 00 00 00 80 00`, `41 01 00 80`, stop; **14E:** the same
with `…40 00`. All mapped, data-page target, CDM barrier, canary at VA 0.

**14C-14E results (same boot):** all three complete (stamps 2-4, no fault),
data-page target 0, canary unchanged; 35.4-35.5 °C, no errors. Apple's
endings don't make the register-base store land either. Next offline: the
uniform path (load u0:u1 in the ESL with the uniform-DMA encoding from
`addIndirectUniformDMA`, then a uniform-base store like Apple's), and the
store bits against Apple's register-base stores.

## Move width, and a uniform-base store (offline, 2026-12-02)

By G13's destination rule (bits 7..8 = Dt: bit 8 = 32-bit, bit 8 with an
odd D = 64-bit), **14A-14E's `d2` moves (bit 8 clear) wrote 16-bit halves
only**, so the store address was never whole. Apple uses the 64-bit form:
`d2 0b de 02 00 00` (r2:r3 = `0x2de`). 14B worked because it only needed
r0l. The 32-bit forms are our old `0x62` bytes with `d2`: `d2 01` (r0),
`d2 09` (r2), `d2 0d` (r3).

The uniform load in `addIndirectUniformDMA` (offset 0, 8 bytes):
`0x18 (0x38 from u128) | 3 | u << 9 | count << 21 | reg << 27`, plus bit 6
(from the register argument's bit 16) and bit 7 (5th argument). With an
offset the code first emits `0x02d2 + imm32` and an `iadd` (`0x020e`, D = 1:
r0:r1), then the load with reg 0, so **reg 0 = the address in r0:r1**.

Built (DEBUG `14ee57395034`; no hang expected, all targets mapped):

| test | moves | store base | notes |
|---|---|---|---|
| **14H** | `d2 01` r0, `d2 09` r2, `d2 0d` r3 (32-bit) | r2:r3 | ends `41 01 00 80`, stop |
| **14I** | `d2 01` r0, `d2 0b` r2:r3 (64-bit) | r2:r3 | same ending |
| **14F** | ESL: `d2 01`/`d2 05` r0:r1 = pointer, uniform load 4 from [r0:r1] to u0; kernel: `d2 01` r0 | **u0:u1** (`45 01 00 09 00 d0 12 00`) | Apple's way |
| **14G** | as 14F | u0:u1 | record header `0x13` |

The ESL's uniform load is the one untested instruction: if it's wrong, 14F
could hang, so it runs after 14H/14I.

**14H/14I/14F/14G results (same boot):** all four complete (stamps 2-5, no
fault), data-page target 0, VA-0 canary unchanged; 36.4-36.5 °C, no errors.
So the store lands neither with whole 32/64-bit register addresses nor with
a uniform base loaded by the ESL (if that load works: it didn't hang, and
the job completed). Every earlier store test except these used moves that
didn't load a full address, so **14g/14j (unmapped target) and the 14o PTE /
VA-region sweep are void** and worth repeating with `d2 01/09/0d` moves: an
unmapped target that hangs would at last show that the store issues. Built
(DEBUG `531c3d8f3a55`): **14J** (unmapped, last) and mode `o<n>` with `d2` moves.

**14o (d2 moves) and 14J results (same boot):** o0-o7 all complete, no
target written (data page, `0x1300000000`, `0x8000200000`, coherent / no bits /
bit 1 pages). **14J (store to unmapped memory) completes** (stamp 4, no
fault). Battery 37.2 °C (near the stop line). So with a whole address the
store neither writes any mapped page nor hangs on an unmapped one, while
an unmapped *fetch* (14e/14f) hangs. Either the A11 drops a faulting store
silently, or `45 …` as we encode it doesn't reach memory at all: the store
encoding itself is now the main suspect (as `0x62` was for moves).
Next offline: compare our `45` bytes with Apple's register-base stores
field by field, and look for a store whose effect we can see without
memory (none yet).

## Store census, and seeing memory through the GPU (offline, 2026-12-02)

Our long store's fixed bits (S, u1, u3, g, u6, u4, u5, At, Ot, Rt) are
**exactly those of Apple's second commonest long store** (190 in the
corpus, e.g. `45 59 02 01 00 d8 f2 00`). Correction to 14J: a store is posted,
so a faulting store may be dropped silently without stalling the thread
(a fetch can't be): 14J's completion is weak evidence.

Built (DEBUG `d7653d5f6554`): tests that read memory through the GPU, using
Apple's `if` + loop, which works (14B):

- **14K:** r0 = 0; load i32 r0 <- [data page + `0x3100`] (non-zero word),
  `05 01 04 01 00 c0 12 00`; `wait` (`38 00`, as in Apple's constant programs);
  if r0l == 0 loop. **Completes** = loads work.
- **14M:** store the marker (r4) to the data-page target, load it back into
  r0, same check. **Completes** = the store reached memory the GPU sees (then
  only the host's view is missing: caches/flush). **Hangs** with 14K
  completing = the store really doesn't happen.

Both hang in the bad case: one boot each in the worst case; 14K first.

**14K result:** hangs (-110, CDM DEBUG_STATUS `0x4dc1d2`): the load brought
back no non-zero value (35.9 °C, no errors; 14M not run, GPU stuck until
reboot). Load census afterwards: **all common long loads in Apple's corpus
have bit 26 set** (`05 51 14 05 10 c0 12 00` 168x, `05 11 40 0c …`
146x, …); ours had it clear. Apple's stores all have bit 26 clear, like ours.
`38 00` (2-byte `wait`) follows a long load 246 times. Rebuilt with bit 26
set (DEBUG `6556105aada3`): 14K/14M need a fresh boot.

**14K with bit 26 (fresh boot): hangs again** (-110, CDM DEBUG_STATUS
`0x4dbeed`; 31.5 °C, no errors; 14M not run). Kernel: `d2 01 00…` r0 = 0,
`d2 09 00 31 20 00` r2 = `0x203100`, `d2 0d 00…` r3 = 0, `05 01 04 05 00 c0 12 00`
load, `38 00`, Apple's if, loop, stop. So a load with Apple's fixed bits from
a mapped, non-zero word leaves r0l at 0 (or doesn't complete). Together
with the stores: **the shader's data accesses don't reach memory in either
direction, while instruction and ESL fetches do.** Suspects: how data
accesses are translated (another MMU context or page-table root for the
USC data path, e.g. the compute command's context ID at RGX `+0x10200` or
the `+0x14020` context buffer we pass as 0), or a data-path enable the
firmware/kext sets per job.

## Per-job fields, and whether a load returns (offline, 2026-12-02)

What StartCompute (fw `0xed3a`) loads from the job, against the kext:

- RGX `+0x10200` = `cmd[+0x10] << 8 | SKU[+0x1c] & 0x3f`. The firmware's
  fault handler (fw `0x4f20`) matches bits 8..12 against the faulting
  context, so `cmd+0x10` is the MMU context (0 = our VM, whose root is the
  one at T+0x914c). `SKU+0x1c` is the context state's `+4` word (kext
  `0x43408`: `[[job+0x248]+4]`, and `job+0x248` is the context-state slot,
  kext `0x160ec`), which the kext takes from a ring of hardware context
  slots (kext `0x16e28..0x16e8c`); the first context gets 0, so our 0 is a
  valid value. Not the cause, probably.
- `+0x14020` = the user's `+0x58` (a CDM save/resume area); a kernel
  launches without it.
- Per-pipe `+0x118d0` = `(base + i*stride) | size << 1 | 1`, or 0 when the
  stride is 0 (kext `0x43594`): optional, probably scratch.

So nothing in the per-job registers looks like a data-path enable. 14K
can't tell a load that never returns from one that returns the wrong
value. Built (DEBUG `413e764d2f0b`), for one fresh boot, in this order:

| test | kernel | completes | hangs |
|---|---|---|---|
| **14P** | r2:r3 = mapped word, load, stop | control | the load itself blocks the end |
| **14N** | as 14P, then `wait` (`38 00`), stop | the load returns: 14K's value is wrong (zero, or another register) | the load never returns: the data path is blocked, or `38 00` waits on something else |
| **14Q** | as 14N, unmapped address (last) | a faulting load returns quietly | loads reach the MMU and stall on a fault |

**14P result (fresh boot): the control hangs** (-110, CDM DEBUG_STATUS
`0x4dc02e`; 33.0 → 33.5 °C, no errors; 14N/14Q not run). Load, then stop,
from the mapped word: the job never completes. And **the load faults**:
RGX `+0x17040` = `0xadb7cafcc9801151` (bit 0 = MMU fault, requester
`0x11`, context field bits 16..20 = 0 = our context), and the firmware's
fault record in the scheduler page says so (`+0x2c = 1`, class `+0x30 = 2`:
the fault's context matched RGX `+0x10200`, the running compute job).

**Correction: both 14K runs faulted the same way**, which I had missed:
`0xe9b78efec9801151` and `0xb8b7cffec9801151`. "The fault registers have
never been non-zero" was true only up to 14J. The low 32 bits are the same
every time; the high bits change from run to run with a common pattern
(`..b7..fe`/`..fc`), which looks like power-on noise. If the address
sits in the high bits (G13-like `(v >> 30) << 6` gives `0xadb7cafcc0`,
`0xe9b78efec0`, `0xb8b7cffec0`), **the load's address comes from registers
we never wrote**, not from r2:r3 = `0x203100`. Then the moves don't reach
the registers the load reads (the `d2` destination or the load's A field is
counted differently than G13), and the stores, using the same registers,
went to garbage addresses (posted, so no stall).

Next (offline): decode `+0x17040` for certain (kext vtable `+0x740` fills
the BIF fault record; firmware requester table at fw `0x2fb10`), then a
load from a chosen unmapped address, to check that the fault address
follows it.

## The fault register, decoded (offline, 2026-12-02)

The kext reads RGX `+0x17040` in one function (kext `0x41e48`, the source
of its "BIF%d page fault" report):

| bits | field |
|---|---|
| 0 | fault valid |
| 1..3 | reason (table; 3 = `pm_protect`) |
| 4 | is_read |
| 5..6 | level |
| 8..15 | requester (<= `0x3e`, named from a table) |
| 16..20 | MMU context (it then selects it at `+0x17030` and reads that root from `+0x17038`) |
| 24..63 | address: `(v >> 24) & 0xffffffffc0` (40-bit VA, 64-byte granule) |

So 14K and 14P: **a read fault at level 2, reason 0, requester `0x11`,
context 0, address `0xadb7cafcc0` / `0xe9b78efec0` / `0xb8b7cffec0`**, a
different noise address each boot, never our `0x203100`. The load took its
address from registers our moves never wrote.

Built (DEBUG `6356d061826e`; the dump now prints these fields): one per
boot, each expected to fault and hang:

- **14T:** 64-bit moves (`d2`, Dt = 3, odd D = 4k + 1, pair k by G13's
  counting) of `0x40000000 | (k + 1) << 20` into pairs k = 0..15; the 14P
  load (A = 4); stop. A fault address `0x4kk00000` names the pair.
- **14U:** 32-bit moves (even D = 0..62) of `0x40000000 | D << 20 | D << 12`;
  same load. The low word names the D that fed it (and the high byte the
  next one).

A noise address in both means the load's base doesn't come from the
registers `d2` writes at all (for example a uniform, or another A field).

**14T result (fresh boot): faults at noise again**, `0xbdb7cafec0` (read,
level 2, requester `0x11`, context 0; 32.6 → 33.0 °C, no errors). None of
the 16 tagged pairs fed the load. The four fault values so far
(`b8b7cffe`, `e9b78efe`, `adb7cafc`, `bdb7cafe`, all `…c9801151`) share
bytes from boot to boot with a few bits flipping: uninitialised SRAM. So
the load reads a register file the `d2` moves don't write.

Candidate: G13's At (bit 27, "A is a uniform") inverted on the A11. Ours
and every Apple long load have bit 27 clear, and Metal passes buffer
addresses in uniforms. Built (DEBUG): **14V** = 14T with bit 27 set. A
tag in the fault address confirms it; noise again points to the A field
or the load's base operand being elsewhere.

## Fewer reboots: tests that hang only on failure (offline, 2026-12-02)

Apple's small kernels, read raw (not run): the compute kernel
`14__agc.main` loads with bit 27 clear and A = 4 (`05 29 14 05 00 c4 32 00`),
and nothing before it writes register 4 except a 4-byte `c2` move of the
value 2: not an address. That fits "bit 27 clear = uniform base". The
vertex kernel `02__agc.passthrough_vertex` loads with bit 27 set, A = 0
and a register offset written by an `iadd` (D = 4), which fits G13's
meaning (uniform base + register index). So the corpus doesn't settle it.

Built (DEBUG `ba16fcbb36f8`): register pairs 1..15 all hold a mapped
address, r0 = 0, so a test fails only by hanging and a pass leaves the GPU
usable:

| test | kernel | completes |
|---|---|---|
| **14W1** | load (bit 27 set) of the non-zero word at `+0x3100`, `wait`, 14K's loop check | the load used our registers: bit 27 set = register base on the A11 |
| **14X** | store (bit 27 set) of the marker to the data-page target, stop | always; the host looks for the marker |
| **14Y** | 14X, then a load back (bit 27 set), loop check | the store reached memory |
| **14W0** | as 14W1 with bit 27 clear (expected to hang: last) | — |

`device/gpu-shader-seq.sh W1 X Y` runs them in order, stops at the first
job that doesn't complete or at 37.0 °C. If 14W1 hangs, its fault address
(noise or `0x203100`) still tells which side bit 27 is on, and 14V is next.

**14W1 result (fresh boot): hangs**, fault at `0xd22070fa00` (read, level 2,
requester `0x11`, context 0; 32.5 → 32.8 °C, no errors; 14X/14Y not run).
Noise again, but **a different pattern** from every bit-27-clear fault
(`..b7..fe..`): bit 27 switches between two register files, and neither held
our values.

Caveat, found on rereading: 14T and 14W1 wrote registers only with the
64-bit, odd-D `d2` form, which was never shown to write a whole pair. The
clean evidence is 14K/14P (32-bit `d2 09`/`d2 0d` into r2/r3, the form of
the proven `d2 01`). In Apple's `14__agc.main` an 8-byte `iadd` writes D = 8
(r4, counting halves) right before a load with A = 4: if the load's A counts
32-bit registers, A = 4 is r4:r5, which no test of ours set.

Built (DEBUG): the wide tests take a digit (bit 0 = bit 27 set, bit 1 =
32-bit moves). With 32-bit moves every even register holds the address and
every odd one 0, so every aligned pair holds it under either counting.
Next boot: `gpu-shader-seq.sh W2 X2 Y2` (bit 27 clear, as Apple's loads).

## First working load and store: 14W2 / 14Y2 (fresh boot, 2026-12-03)

Run as `gpu-shader-seq.sh X2 X3 X0 X1 W2 Y2` (stores first, since they never
hang). 34.1 → 34.5 °C, no errors, **no hang: all six completed**, no MMU fault.

| test | kernel | result |
|---|---|---|
| 14X2/X3/X0/X1 | store (bit 27 clear/set; 32-bit/64-bit moves) to the data-page target | complete; host sees 0 |
| **14W2** | even registers = `0x203100`, odd = 0 (32-bit `d2`); load, bit 27 clear; loop check | **completes: the load returned the non-zero word** |
| **14Y2** | same registers = target; store marker (bit 27 clear); r0 = 0; load it back; loop check | **completes: the GPU reads back what it stored** |

So:

- **The load's A field counts 32-bit registers** (A = 4 is r4:r5), while
  `d2`'s D counts 16-bit halves (`d2 09` = r2). Every earlier test put the
  address in r2:r3, so the load (and store) read r4:r5: noise, hence the
  faults at noise addresses.
- **Bit 27 clear = register base**, as on G13 (14W1's other file was the
  uniforms).
- **Stores work, but the host doesn't see them**: the marker stays in a
  GPU-side cache (or the CPU's view is stale). Same symptom as Orchard's A8X
  firmware writes stuck in the SLC.

Next (built, DEBUG `14o2`, same boot if allowed: no reboot needed): the `o0..o7`
sweep (data page, `0x1300000000`, `0x8000200000`, coherent, coherent +
uncached, plain, PTE bit 1 pages) with this store, to find the mapping
that makes GPU writes visible to the host.

## Where the store goes: a GPU-side cache (same boot, 2026-12-03)

No reboot needed: the GPU stayed healthy through all of these (the phone
slept once in between and the GPU worked after resume). 33.1–33.6 °C, no
errors, no MMU fault in any of them.

| test | change | completes | host sees the marker |
|---|---|---|---|
| o0..o7 | working store into the 8 sweep pages (data page, `0x1300000000`, `0x8000200000`, coherent, coherent + uncached, plain, PTE bit 1), stream with Apple's CDM barrier `0xc0000160` | all | **none** |
| 14X6 / 14Xa | store, then `00de 0000 0040` / `…0080`, `0141 8000` | yes | no |
| 14Xe | store, `wait` | yes | no |
| **14R** | after 14X2, a new job loads the target; the host did **not** clear it, and RAM holds 0 | **yes** | (RAM: 0) |

14R reads a non-zero value that is not in RAM: the stored marker lives on
in a **GPU-side write-back cache across jobs**, and nothing we do writes it
back. Not the CDM barrier, not Apple's kernel endings, not the page
attributes we can set. Our CPU mapping of the data page is write-combined
(reads go to RAM), so the host view isn't stale on the CPU side.

Next (offline): how Apple gets GPU writes to memory: the firmware's
end-of-job path (FinalizeCompute writes RGX `+0x18030 = 0xf` and polls
`+0x18038`; is that the GPU L2 flush, and does it run for us?), other
firmware flush ops in the microsequence (the kext's optional `0x1f`-type ops),
and the kext's GPU PTE format (`updateGPUPageTable`), which may need a
"write-through/uncached" attribute the Rogue bits don't express.

## The cache command register (offline, 2026-12-03)

RGX `+0x18030` takes cache/MMU commands, and the firmware polls bit 0 of
`+0x18038` until each one finishes. The values it writes:

| fw | value | where |
|---|---|---|
| `0xeeae` | `0xf` | FinalizeCompute (op 0x2a), after every compute job |
| `0x455c`, `0xe676` | **`0x17`** | after a power-down-style sequence (RGX `+0x17020 = n << 3 \| 4` per unit, polled) |
| `0x6776` | `ctx << 24 \| x << 16 \| 0x1c0` | per context |
| `0x10916` | `x << 24 \| 0x3c0` | |
| `0x161fe` | `ctx << 24 \| 0x280` | |

`0x17` adds **bit 4** to FinalizeCompute's `0xf`, and it shows up only on the
power-down paths. If bit 4 writes the GPU cache back to memory, a store
reaches RAM only when the GPU powers off. That fits everything so far:
14R ran in the same power-up as 14X2 (the job numbers kept counting), and
the bits 6..9 commands look like per-context TLB invalidations.

Test (DEBUG `14Z`, cannot hang): 14X2; mode `Z` (a host-only read of the
target, no GPU access) right away; wait for the 1 s autosuspend; `Z` again.

**14Z result (same boot, 36.0 °C, no errors, no hang):** 14X2, then `Z` with
the GPU active: target 0. After 4 s `runtime_pm_status` says suspended, and
`Z` again: **target still 0**. Powering the GPU off doesn't write the store
back (or our suspend skips the firmware's flush path).

More on `+0x18030` (offline, read only):

- fw `0x16288` writes **`0x7ff`** (all command bits). It's called from
  `0x8d24` (after a `0xb0bed0ff`/`0xdeadc0de` marker check: a crash/debug
  path) and from `0x209f4`, which runs when `[0x32448]` (= `P+0x8a8`, a byte
  Apple's kext zeroes) is non-zero and a counter is a multiple of it.
- That counter (`0x5d53c`) counts calls of fw `0x1f4be`, the big state-dump
  handler that also prints "USC Pipe State Overview". So that full flush is
  part of the error/dump path, not the normal job flow.
- The `0x17` writes (fw `0x455c`, `0xe676`) follow a register save into a
  state block (RGX `+0x17200` and others), so they're context save/restore,
  not runtime suspend.

So Apple doesn't flush the GPU cache by command after each job. GPU writes
must reach the CPU through **how the page is mapped**: the GPU PTE format
(kext `updateGPUPageTable`), which may give CPU-shared buffers a
write-through/coherent attribute that the Rogue bits we write (our sweep's
"coherent", "uncached", bit 1) don't express on the A11. Next offline: the
kext's PTE construction.

## PTE attribute sweep (built, offline, 2026-12-03)

The kext builds PTEs through virtual calls (`AGXMemoryMap::updateGPUPageTable`),
which static reading doesn't follow. The firmware's mapping routines
(`0x18460`…) turned out to handle its register-dump ring, not PTEs. So the
test goes straight at the page attributes.

Rogue PTE layout, as our MMU code writes it: bit 0 valid, 1 read-only,
2 coherent, 3 SLC bypass, **4 PM_SRC**, 5 entry pending, **6..11 VP_PAGE_LO**,
12..39 address, 40.. VP_PAGE_HI, 62 PM protect. On a data page, bit 4 and
bits 6..11 mean nothing to Rogue; on the A11 they're the likeliest place
for a cache attribute. Bits from 12 up would move the physical address
(writes into random RAM), and bit 5 could stall the MMU, so those stay out.

Built (DEBUG): sweep pages **o8..of** (SLC-bypass pages at `0x254000`..
`0x270000`) with PTE bit 4, 6, 7, 8, 9, 10 or 11, and all of them together,
each taking the working store. Stores have never hung, so the whole sweep
fits on one boot. Run: `gpu-shader-seq.sh o8 o9 oa ob oc od oe of`.

**PTE sweep o8..of result (same boot, 35.2 → 35.3 °C, no errors, no hang):**
all eight complete, and **none** of PTE bits 4, 6, 7, 8, 9, 10, 11, nor all
of them together, makes the store visible to the host.

Built next (DEBUG `3e6f11ba989d`): exact values instead of "non-zero". If
the USC data path translated to the wrong physical page, loads would return
non-zero junk and stores would land elsewhere in RAM, which looks exactly
like what we've seen.

- **14L:** load the word at `+0x3100` (= `0x203000`, the target's address)
  into r0 (r1 = 0), then load through r0:r1 (the target, which the host sets
  to `0x5a5a5a5a`), then the loop check. Completes only if the first load is
  exact. A wrong value faults at that value, so the fault register reports it.
- **14S:** store `0x203000` to the target, read it back, and load through it
  the same way. Completes only if the GPU reads back exactly what it wrote.

Each hangs only on failure. Order: 14L, then 14S.

**14L result (same boot, 35.1 → 35.4 °C, no errors): hangs**, fault at
**`0xf900000000`** (read, level 2, requester `0x11`, context 0); 14S not run;
the GPU is stuck until reboot. The second load (base A = 0, meant to be
r0:r1) used **low word 0** and **a noise high byte**:

- r0 was still 0 (our `d2 01` before the first load), not `0x203000`.
  Either `wait` (`38 00`) doesn't hold a later load's address operand until
  the earlier load returns (14W2's `if` may interlock by itself), or the
  first load's result went somewhere other than r0.
- r1 wasn't the 0 that `d2 05` (D = 2) should have written. Either D = 2
  isn't r1, or A = 0 doesn't mean r0:r1.

So 14W2 ("r0l became non-zero") and this disagree on a detail. Settle
offline first: Apple's corpus loads followed by a load whose base is the
first one's destination (which `wait` form sits between them, and which
registers), and Apple's writes of r1.

### 14L1 / 14L2 (built, DEBUG `0ef2ba411772`)

Apple's 64-bit loads (`14__agc.main`, others) always pair mask `xy`
(`32 00`) with byte 5 = `c4`; 32-bit loads (`12 00`) have `c0`. A correction
to the last note: Apple's load right after the pointer load uses a different
base (`1a`), so it isn't a proven direct chain; only the xy form is copied.

- **14L1:** load the 64-bit pointer at `+0x3100` (= `0x203000`, high word 0)
  into **r12:r13** (`05 31 04 05 00 c4 32 00`; field bits 9..14 = 24 gives
  r12 whether R counts halves from bit 9 or 32-bit registers from bit 10),
  then `wait`, load through A = 12, then the loop check. No move touches r12.
- **14L2:** store `0x203000` at the target (high word zeroed by the host),
  read it back as a 64-bit pointer the same way, and load through it.

Each completes only if the pointer is exact. If it isn't, the fault address
is the value r12:r13 really held (noise means the load didn't write r12).
Order: 14L1, then 14L2. Needs a fresh boot (14L left the GPU stuck).

**14L1 result (fresh boot, 33.6 → 33.9 °C, no errors): hangs**, fault at
**`0xb9b78efec0`** (read, level 2, requester `0x11`); 14L2 not run; GPU
stuck until reboot. That's the same register noise family as the earlier
uninitialised-base faults (`0xe9b78efec0`, `0xb8b7cffec0`, `0xbdb7cafec0`):
the second load's base r12:r13 still held its power-on contents.

With 14L (r0 still 0) this makes two independent cases: **a loaded value
never shows up as the next load's base**, whether the destination is r0 or
r12 and whether the load is 32- or 64-bit. Either:

1. `wait` (`38 00`) doesn't make the next instruction wait for the load
   (the base is read before the data arrives), or
2. loads don't write their R register at all, and 14W2's loop exit came from
   something else (the `if` reading a different register, or the load's
   own side effect).

Offline next: re-read 14W2's kernel for what exactly made it exit; find an
Apple kernel where a load's destination is used as a base or compared with
nothing else in between, and check its `wait` byte and the load's
scoreboard bits; then a test that tells 1 and 2 apart without hanging
(e.g. load, long dependent-free delay, then use).

### 14L1 explained: my R encoding (offline, 2026-12-03)

applegpu's G13 `device_load` layout (read only), checked against our proven
load `05 01 04 05 00 c0 12 00`:

| bits | field | ours | Apple `05 29 14 05 00 c4 32 00` |
|---|---|---|---|
| 0..6 | opcode `0x05` | ✓ | ✓ |
| 7..9 (+48) | format | i32 | i32 |
| **10..15 (+40..41)** | **R, in 16-bit halves**; bit 49 = 32-bit registers, then reg = R / 2 | 0 = r0 | **10 = r5** (r5, r6) |
| 16..19 (+36..39) | A = 32-bit register of the 64-bit base; bit 27 = uniform | 4 = r4:r5 | 4 = r4:r5 |
| 20..23 (+32..35, 56..63) | offset; bit 24 = immediate | 0 | **1** |
| 30 | wait group | 0 | 0 |
| 42..43 | offset shift | 0 | **1** |
| 52..55 | mask | x | xy |

So Apple's "chain" was `r5, r6 <- [r4:r5 + 8]`, then a load with base
r10:r11: not a chain at all. And **14L1 had R = 12 = r6**: the pointer went
to r6:r7, while the second load read **r12:r13, never written**. That's the
uninitialised-register noise it faulted at (`0xb9b78efec0` vs `0xe9b78efec0`
earlier). Nothing is wrong with `wait` or with loads writing R.

Fixed (DEBUG `491033bb8479`): R = 24 (r12), shift 0. 14L1/14L2 as before.

14L (r0 → base r0:r1) still faulted with r0's low word ≤ `0x3f` and r1's
low byte noise, although a move set r1 = 0. Maybe r0/r1 can't be a base,
or they're overwritten. Apple never uses them as a base; the fixed tests
don't either.

**14L1 with R fixed (fresh boot, 32.5 → 32.9 °C, no errors): hangs again**,
fault `0xf8b7cffcc0`: still the never-written-register pattern
(`0xb8b7cffec0` earlier). 14L2 not run; GPU stuck until reboot.

Likely cause: **register allocation**. LoadShader bits 4..7 (and the record's
word-1 granule, `4` = one) allocate temp registers in chunks of 16, and the
kext computes them from `2 * regs - 1`: **halves**. One chunk is 16 halves =
**r0..r7**. Every test that worked used r0..r5; r12 is outside the
allocation, so the load's write to it is lost and a read gives noise.

Built (DEBUG `0eb2a781666e`), order for the next boot:

1. **14L3:** the 64-bit pointer into **r6:r7** (R = 12, A = 6), one chunk,
   then load through it. Completes if loads write their R register and
   `wait` orders the next load.
2. **14L1:** r12:r13 with **two chunks** (LoadShader `0x20`, record `| 8`).
   Completes if the allocation was the cause.
3. **14L2:** as 14L1, with the GPU's own store as the pointer.

All three hang only on failure; each fault address shows what the base
register held.

**14L3 (fresh boot, 32.0 → 32.2 °C, no errors): hangs**, fault
`0xb8f78efcc0`: r6:r7, inside the one-chunk allocation, also reads as never
written. 14L1/14L2 not run. So allocation isn't the (only) cause.

Three chained-load tests (r0, r12, r6) all saw the second load's base
**unwritten**. Meanwhile 14W2's `if` sees r0 change after a load. **There's
no control showing a load writes the loaded value**: 14W2 only shows r0l
became non-zero. Apple's corpus never loads through a just-loaded pointer
(pointers come in as uniforms), so there's nothing to copy.

Built (DEBUG `b09ff189f29d`): **14L4**, one test, proven forms only:
r2 = tag `0x08000000` (unmapped), r3 = 0, r4 = `0x203100`, r5 = 0; the
proven `i32 x` load into **r2** (R = 4 halves) from r4:r5; **16 waits**; load
through r2:r3; loop check.

| outcome | meaning |
|---|---|
| completes | loads write R exactly; the earlier chains failed on ordering or the 64-bit form |
| fault at `0x08000000` | r2 not written even after 16 waits: loads don't write R as G13 does (14W2's exit came from elsewhere) |
| fault elsewhere | the load wrote r2 with that value (wrong data) |

No other test goes on this boot (anything after a hang is lost).

**14L4 (same boot after a parser fix, 33.6 → 33.8 °C, no errors): hangs**,
fault `0xb9b7cefcc0`. **Neither the tag (`0x08000000`, what our move put in
r2) nor `0x203000`** (what the host wrote at `+0x3100`): the same "noise"
family as every chained test, and the high word isn't the 0 our move put in
r3 either.

A reading that fits every result so far, including 14W2/14Y2/14R and the
store that the host never sees:

> **the GPU's data accesses to the data page don't reach the RAM the CPU
> maps there.** The GPU reads junk from that page (non-zero: 14W2 passes),
> reads back what it stored itself (14Y2, 14R), and the host never sees its
> writes. The `i32 x` load may also write a register pair (r2:r3 = 8 bytes of
> junk here; 14L's r0:r1 the same).

The "noise" pattern (`..b7 8e/cf/ce fe/fc c0`) would then be that other
memory's contents, not register power-on values; earlier conclusions that
relied on "noise = unwritten register" need rechecking. The instruction
fetch (code window `0x1100000000`) does see host writes: our kernels run as
written.

Next boot, non-hanging first: the working store into the **code window**
(host-visible to the fetch path), host reads it back; then a load from the
code window of a known word.

Built (DEBUG `eb49dc9c25c3`), next boot, in order:

1. **14L5** (cannot hang): r4:r5 = code window `0x1100000800` (high word
   `0x11` set by a move), store the marker, `wait`, stop. The host reads the
   code page at `+0x800` and scans the page. **Seen = data-page mapping is
   the problem**; not seen = GPU writes never reach host memory anywhere.
2. **14L6** (hangs only on failure): the host writes a 64-bit pointer to
   `+0x840` (= `0x5a5a5a5a`) at code `+0x800`; load it (i32 xy) into r2:r3,
   16 waits, load through it, loop check. Completes = the GPU reads host
   data exactly in the code window. A fault address near `0xc0ffee..` would
   mean 14L5's store is still held GPU-side.

## 14L5/14L6: first exact load (fresh boot, 33.6 °C, no errors, no hang)

| test | result |
|---|---|
| 14L5: store marker into the code window (`0x1100000800`), wait, stop | completes; **host sees no marker** anywhere in the code page |
| **14L6**: load a host-written 64-bit pointer from the code window (i32 xy into r2:r3), 16 waits, load through it, loop check | **completes**: the GPU read the host's pointer exactly and loaded through it |

So loads, the R/A fields, `wait` and the xy form all work. 14L6 read the
host's pointer, not 14L5's marker: **the store didn't land even GPU-side**.
The data page (`0x200000`) and the code window are mapped with the same
flags in the same context, and the CDM reads its stream from the data page
fine. Only the USC's data accesses there return junk. The VA itself must be
what matters (a USC data window?). 14Y2/14R ("reads back its own store")
were junk reads, so **no store has been shown to work**.

Built for the same boot: 14L8 (store 0 over host `0x5a5a5a5a` in the code
window, load back: completes if the store didn't land), 14L7 (14L6 on a
second page at `0x1100004000`), 14L9 (on a page at `0x1200000000`).
**14L8 oopsed on the host** before any job (my bug: the code page's map was
used before the page is created lazily); rmmod then hung, so the boot ended.
Fixed (DEBUG, next boot): `gpu-shader-seq.sh L8 L7 L9`.

**14L8 (fresh boot, 33.3 → 33.5 °C, no errors): hangs**, fault (read)
at noise `0xfdf78efec0`; host word still `0x5a5a5a5a`; L7/L9 not run. The
kernel was exactly: moves (r4:r5 = `0x1100000800`), our store, 9 waits,
the load from r4:r5 that **14L6 did successfully with the same moves**. So
the store is what goes wrong.

Our store `45 01 04 01 00 d0 12 00` has **bit 26 = 0**. applegpu's G13
`device_store` requires bit 26 = 1 (like every load). Apple's G10P stores in
the corpus also have 0, so it may mean something on the A11, but every
store result fits "the base isn't r4:r5":

- 14L5: the job stopped right after the store, which never landed anywhere;
- 14L8: with waits after it, the store issued and faulted at a noise
  address (a partial write's line fill would read: read = 1).

Built (DEBUG `6d8d3f369fb7`): **14La**: r0 = marker, store with bit 26
set to the code window (host wrote 0), 9 waits, r0 = 0, load back, loop
check. Completes only if the store landed where the load reads. Next boot:
`gpu-shader-seq.sh L7 La L9` (L7 likely completes; L9 likeliest to hang).

## Recovering from a hang without a reboot (offline, 2026-12-03)

Every hang so far cost a reboot because the runbook said "the GPU is stuck
until reboot". That was never tested: the records only show that `rmmod`
works after a hang. And every `insmod` already boots the firmware through a
**PMGR reset of the GFX power domain** (`pvr_apple_t8015_boot()` →
`pvr_apple_t8015_reset()`: assert, 2-3 ms, deassert) with fresh init data,
after taking a core left on through state 0. A reload should therefore
clear a hung USC thread, its MMU fault and the firmware's state.

`device/gpu-recover.sh` tries it and has to prove the GPU healthy before
anything else runs: rmmod (exit 0) → insmod (firmware initialized) → null
job `0, stamp 1, fault 0` → mode `z` with the MMU fault register 0 → the
known-good 14L6 completes → no new kernel errors. Otherwise
`NOT RECOVERED: <step>`, and we reboot as before.
`gpu-shader-seq.sh -r` calls it after a hang and continues (at most two per
run). First use: by hand after a hang, read each step, then `-r`.

Risk: the red screen of 11-29 came at the reboot after a hung null job, so
a hung GPU can leave the display path odd. Recovery stops at the first
failed check, and the reboot is then the same as it would have been.

## Offline checks (2026-12-03)

`tools/g10p-check.py` builds every test kernel from the driver's own
builders and decodes it. All of tonight's kernels decode as intended; it
also shows W2/14L wrote r8..r31, outside the one-chunk allocation (harmless
so far). `tools/storescan.py`: **all 589 of Apple's G10P stores have bit 26
clear**, so 14La (bit 26 set) contradicts every real A11 store and is
dropped. What broke 14L8 is still open; one candidate: its store targeted
the page the kernel itself is fetched from.

Built (DEBUG `6d465557da8e`): **14Lb** = 14L5's store on the window's second
page `0x1100004000` (no code there; cannot hang; host reads the word), and
**14Lc** = 14L8 there.

Next boot plan (also validates `gpu-recover.sh`):
`gpu-shader-seq.sh L7 Lb L9`. L7 should complete (load chain, second
page); Lb can't hang; L9 (outside the window) may hang. After a hang:
`gpu-recover.sh` by hand. If nothing hung, run 14L8 (a known hang) on
purpose to try the recovery once, then 14Lc.

## Boot of 02:00: L7 hangs; reload is not a full recovery (2026-12-03)

34.0 → 34.7 °C, no kernel errors.

| step | result |
|---|---|
| **14L7** (14L6's chain on the window's second page `0x1100004000`) | **hangs**, read fault at junk `0xb9b78afcc0` |
| recovery 1: rmmod, insmod, null job, mode z | rmmod 0; firmware initialized; null job `0, stamp 1, fault 0`; MMU fault register 0; CDM counter back to 1 |
| recovery 1: 14L6 as the check | **hangs**, read fault at junk `0xbd97cefec0`: the code page also reads junk now |
| recovery 2 (check changed to 14B, which touches no memory) | firmware, null job, fault register all fine |
| recovery 2: 14B | **hangs, no fault**, CDM launched it, loop never exits (it completed on the 12-02 fresh boot) |

1. **Reload is not a full recovery.** The firmware, the job path and the MMU
   fault register come back, but the shader core doesn't: even 14B (move,
   `if`, loop, no memory) never exits after a hang plus reload. Some USC
   state (registers, the exec-mask stack, the core itself) survives the
   PMGR pulse of `ps_gfx`, or the pulse doesn't reach the USC.
   `gpu-recover.sh` rightly said `NOT RECOVERED`. Next lead: a Rogue-style
   soft reset (RGX `SOFT_RESET`) or whatever iOS does after a GPU hang.
2. **14L6's one success doesn't stand on its own.** It came straight after
   14L5 (a store to the same word). On a fresh boot, 14L7 (same chain, other
   page) faults at junk. So every USC load except that one has read junk, and
   "loads work" is unproven again. Worth reproducing exactly: on a fresh
   boot, 14B (sanity), then 14L5 then 14L6.

## How iOS recovers a hung GPU (offline, kext + firmware, 2026-12-03)

- **The firmware does it.** Its restart reasons (kext strings near `0xa1a8`,
  `0xbd8c`): "GPU Hang - Channel Restart", "progress timeout", "timestamp
  timeout (locked/unlocked)", "firmware-detected lockup", "CDM Kill timeout",
  `guilty_dm`; per-engine kill counts (DM/GTP/FRG/CDM). The firmware detects
  the lockup, kills the engine, and reports it (`processFirmwareInitiatedRecovery`).
- **Kext side of a restart** (kext `0x32a68`): send the firmware RTKit
  message **`0x85 << 48 | counter`** (beside `0x81` init, `0x83` doorbell,
  `0x84` mapping descriptors), then poll a firmware-written counter for
  `counter + 1` ("Failed to stop GFX FW for GPU recovery" otherwise).
  `resumeFirmwareAfterRecovery` (kext `0x37248`) then writes
  `[X+0x1080] +0x20 = 0`, `+0x30 = 1` in a shared page the firmware polls.
- The GPU-side reset lives in the firmware's `agx_recovery` task, which
  drives Fender power-state transitions (fw `0x17414` polls the Fender state
  `& 0x1f`, `agfPollFenderRegIgnoreRecovery`). `AGXFender::resetGPCSleepStateBits`
  is a panic stub on the A11.

Copying this needs the firmware's lockup-detection fields in the init data,
the ack counter's and `X+0x1080`'s place in our layout: real RE work, and a
raw message we'd otherwise be guessing at.

**A cheaper way to stop most hangs:** every hang tonight but one was an
**MMU fault** (a load or store at a junk address stalls the GPU for good).
A DEBUG "no-fault" GPU address space, with every unmapped PC/PD/PT entry
pointing at one dummy page (shared dummy PD and PT), can't fault: junk loads
read the dummy page's pattern and junk stores land in it, where the host
can see them. Tests would still hang on an infinite loop, so loop checks
need designing around it (a dummy pattern that's non-zero).

## No-fault address space (built, DEBUG `d2b5774a00df`)

`powervr g10p_nofault=1` (module parameter, writable at runtime;
`gpu-shader-seq.sh -n` sets it for a run): for each shader test, every
PC/PD/PT entry of the kernel VM that maps nothing points at one shared dummy
PD → PT → 16 KiB page, filled with `0xd00dd00d`. Junk loads read that
(non-zero low half, so a loop check exits) and junk stores land in it; after
the job the driver prints the changed words of the dummy page (offset =
the store's VA & 0x3fff) and clears exactly the entries it filled. Only raw
tables change (`pvr_mmu_debug_nofault()`), never the mirror tables or
their refcounts; the dummy page is never freed, so a GPU still touching it
after a hang can't hit freed memory.

What it buys: a fault-hang becomes a completed job, and a store with a
junk address becomes visible (its low 14 address bits and its data).
Infinite-loop hangs remain.

Proposed next boot, nothing expected to hang except where noted:
`gpu-shader-seq.sh B` (sanity, fresh boot), then
`gpu-shader-seq.sh -n L4 L5 Lb L8 Lc X2`: L4 (junk chained load; now
completes), L5/Lb (marker stores to the code page / second page: where do
they land?), L8/Lc (store, load back), X2 (data-page store). Then
L5 L6 without -n, to check whether 14L6's one success repeats after 14L5.

## Boot of 03:10: 14B hangs on a fresh boot

`gpu-shader-seq.sh B`, first shader job after a fresh boot and a clean null
job: **-110, no MMU fault**, CDM serv 1, debug `0x4dc030` (same as after the
reload). So 14B's hang after the reload was **not** evidence that reload
fails to reset the shader core: 14B hangs on a fresh boot too.

14B moves r0 with the 16-bit form `d2 00` (bit 8 clear; `g10p-check.py`
flags it). 14A, the job before it on 12-02, used 16-bit moves as well.
Likeliest reading: the 16-bit move doesn't write r0l, and 14B's one pass
came from whatever non-zero value r0 held then. The 32-bit `d2 01` form has
worked (W2/Y2 load addresses).

Built **14B2** (DEBUG `105daede2dd2`): 14B with `d2 01` (r0 = 1). Planned on
this same boot (the GPU needs a reboot anyway): `gpu-recover.sh`, whose
shader check is now 14B2. If it prints RECOVERED, the reload does reset the
shader core and 32-bit moves work; if 14B2 hangs, one of the two is wrong.

**Result (same boot, 03:20):** after rmmod/insmod, null job OK, MMU fault
register 0, then **14B2 hangs** (-110, no fault, CDM debug `0x4dc1e6`;
kernel bytes `d2 01 01 00 00 00 52 … 00 c0 … 08 01` as built).

So **no move + `if` + loop test has a reliable pass**: 14B (16-bit) hangs on a fresh
boot, 14B2 (32-bit) hangs after a reload, 14x (0x62) hung. The `if`/loop
part is suspect, not just the move: e.g. if `52 00 00 00 00 00` compares
r0l with a register (r0l == r0l, always true), the lanes never turn off.
14B's single pass (12-02) stays unexplained.

Consequences:
- The reload question is still open; it was tested with a broken check.
  `gpu-recover.sh` now checks with **14b** (kernel = `stop` only), which
  has passed on every boot it ran.
- Loop checks ("hang only on failure") can't be trusted until an `if`
  form is shown to exit; prefer the no-fault address space and host-side
  readback over loops.

Next boot: null, 14b, then `-n L5 Lb X2` (stores, no loops, no faults)
first; then `gpu-recover.sh` (reload + 14b) as a pure recovery test.

## iOS GPU recovery, traced (offline, kext + firmware, 2026-12-03)

Offline only, nothing tested on device yet. Offsets: kext `__TEXT_EXEC`, firmware Thumb.

- **Handshake block = our `HEAP_MAP_CTRL`** (the kext's `this+0x1080` is
  what it writes to INIT+0x20; confirmed that's where our layout puts
  HEAP_MAP_CTRL). Fields: +0x10 u64 counter the firmware bumps per
  recovery stop; +0x20 = 1 "firmware stopped"; +0x30 resume (firmware
  waits on it, then clears it); +0x40 = 1 host-requested stop.
- **`0x85<<48 | gen`** goes to endpoint 0x21 (as the 0x83 doorbell).
  Firmware handler fw `0x1d894` acts only if gen == current +0x10, ignores
  anything else; no reply message, the ack is +0x10 becoming gen + 1.
  Firmware-detected hangs: type-4 event record + `0x0042…` on ep 0x20.
- **Detection triggers:** (a) the MMU-fault interrupt (RGX+0x10a08 bit 16),
  armed by default: our fault hangs probably left the firmware parked at
  fw `0x592c`, waiting on +0x30 (unconfirmed); (b) the CDM progress
  watchdog ("CDM Kill timeout"), threshold `T+0xbccc`: the kext sets
  `T+0xbccc = 50`, `T+0xbcc8 = 10`, `T+0x24 = 10`; we leave 0 =
  disabled, so non-fault hangs (14B) are never detected. "Progress
  timeout" and the timestamp timeouts are kext-side checks that send 0x85.
- **The reset:** no per-job kill, no RGX soft-reset write. iOS stalls the
  MMU (`RGX+0x17028 |= 0x80000`), powers the core to Fender state 0, then
  reprograms RGX (fw `0x8070`) and MMU roots (fw `0x19abe`) on power-up.
  Our reload already goes through Fender 0: no missing reset step found.
- **Hazard:** the firmware's Fender base is IO-table entry 0, which our
  driver fills with host RAM. A firmware-run recovery would write
  window+0x1000 (likely the firmware image) and poll RAM forever. **Never
  set +0x30 = 1 with today's layout.**

Plan, in order: (1) read the block after the next hang, before rmmod
(DEBUG `dump` line "recovery ctrl", host RAM only); (2) set the kext's T
defaults so the firmware detects non-fault hangs; (3) host-side reset: MMU
stall, Fender 0, PMGR reset, fresh boot; (4) the full 0x85 sequence only
once IO entry 0 points at real Fender (check Fender PA+0x110000 first; the
11-06 boot had that setup).

## Boot of 03:50: no-fault stores, clean reload (no hangs)

| step | result |
|---|---|
| null, 14b (stop only) | complete, stamp 2 |
| recovery ctrl (INIT+0x20 block) | +0x10/+0x20/+0x30/+0x40 all 0 (no stop yet, as expected) |
| `-n` 14L5 (store marker → 0x1100000800) | completes, no fault; word 0; **dummy page unchanged** |
| `-n` 14Lb (store → 0x1100004000) | completes; word 0; dummy page unchanged |
| `-n` 14X2 (data-page store) | completes; target 0; dummy page unchanged |
| `gpu-recover.sh` (reload, null, fault reg, 14b) | **RECOVERED** (baseline: no hang before it) |

33.7-33.8 °C, no kernel errors. Stores still land nowhere the host can see
(neither the mapped target nor the dummy page that backs every unmapped
VA): they're either not executed, lost in a GPU cache that is never
written back, or written to a mapped page we don't check.
The reload is proven safe with no hang before it; recovery after a real
hang is still untested.

**Same boot, deliberate hang + recovery:** 14B2 hangs (-110, no fault, CDM
debug `0x4dbf24`); recovery ctrl block still all 0 (a non-fault hang
doesn't stop the firmware: its CDM watchdog is off). Then `gpu-recover.sh`:
rmmod 0, firmware init, null job OK, fault register 0, **14b completes →
RECOVERED**. 34.1 °C, no kernel errors.

**A reload recovers a hung (loop) shader job without a reboot.** The
"reload doesn't reset the USC" conclusion of 02:00 was wrong: its check
(14B) hangs on any boot. Still to confirm: recovery after an MMU-fault hang
(the no-fault mode now avoids those), and that real kernels (not only
`stop`) run after a recovery.

## Same boot, 04:10: `-n -r W2 L6 L8`

| test | result |
|---|---|
| 14W2 (no-fault on) | **hangs** (-110, no fault, CDM debug `0x4dbf8e`), dummy page unchanged → `gpu-recover.sh` **RECOVERED** |
| 14L6 (no-fault **off**: the reload reset the module parameter) | **completes**; word `0x840` (the host's pointer, untouched) |
| 14L8 (store marker, then load back; no-fault off) | **completes**; word `0x5a5a5a5a` (host prefill: store invisible) |

34.4-34.6 °C, no kernel errors, one recovery used.

- **Recovery works for real kernels:** after the W2 hang and a reload, two
  load + `if` + loop kernels ran to completion.
- **14L6 repeats** (second success overall; first right after a recovery).
- **14L8:** the load read the host's `0x5a5a5a5a` (non-zero → the `if`
  exits); the store before it again left no trace.
- **The `if` does work** when r0 comes from a load (L6, L8), but not when
  it comes from a `d2` move (14B, 14B2, both always hang). Candidates: a
  move → `if` hazard (14B2 has no wait between them; loads are followed by
  waits), or the move writing a different register than the `if` reads.
- **14W2 hung** here, where it once loaded correctly: also a move-set
  address + loop check; unexplained.
- `gpu-shader-seq.sh` now re-enables the no-fault mode after a recovery.

## Move-to-use delay tests (built, DEBUG, 2026-12-03)

Hypothesis: a `d2` move's result isn't ready for the instruction right
after it (an `if` exits after a load + wait, never right after a move;
every store followed its moves directly). A cache flush was not built
again: 14m (barrier token), 14Z (power-down) and the o8..of PTE sweep all
tried that, and 14L8's own load didn't see the store, which a host-side
cache can't explain.

| test | kernel | completes if |
|---|---|---|
| 14B3 | `d2 01` r0 = 1, 8 × wait `38 00`, if, loop, stop | waits cover the move |
| 14B4 | `d2 01` r0 = 1, 8 × `d2 1d` r7 = 0, if, loop, stop | plain delay covers it (waits may not track moves) |
| 14Ld | 14L5 with 8 waits between the moves and the store | (can't hang) marker at the code page +0x800 = store lands |

Run order: `gpu-shader-seq.sh -n -r Ld B3 B4` (Ld can't hang; B3/B4 hang
only if the hypothesis is wrong, and -r recovers).

## Same boot, 04:30: `-n -r Ld B3 B4`, all complete, no recovery needed

| test | result |
|---|---|
| 14Ld (store after moves + 8 waits) | completes; word at +0x800 still 0; dummy page unchanged |
| **14B3** (r0 = 1, 8 waits, if, loop) | **completes** (stamp 3) |
| **14B4** (r0 = 1, 8 × r7 = 0, if, loop) | **completes** (stamp 4) |

34.2-34.3 °C, no errors. Kernel bytes as built.

**Confirmed: a `d2` move's result isn't ready for the next instruction.**
14B2 (no gap) hangs; the same with 8 waits or 8 unrelated moves exits.
Any kernel must put a gap (waits or other work) between a move and its
first use. Earlier tests that read move results immediately (14B, 14B2,
the W/X/Y address setups, every store's last move = r0 data) are suspect.

**Stores remain invisible** even with ready registers (14Ld): the store
encoding or what it needs (wait group, length bit, uniform base as in
Apple's) is the next question, not register timing.

## Store variants with a gap and Apple's ending (built, DEBUG `2d127d071b37`)

Offline evidence first:
- **Our store bytes are an ordinary Apple form.** Register base,
  immediate offset, shift 0, mask x, i32: 42 times in the corpus (e.g.
  `45 09 1c 01 10 d0 12 00`). The instruction isn't exotic.
- **Not read-only:** our test pages map with the Rogue read-only bit clear,
  and a protection error would show as an MMU fault (never seen).
- **Every store before 14Ld followed its moves directly** (14D/E, 14F/G with
  Apple's uniform base, 14H/I, 14X*): void under the move-gap finding.
- **What follows Apple's stores** (corpus): `de 00` (104), `de 02` (82),
  another store, `38 01` (37). The commonest full tail is
  `de 00 00 00 80/40 00`, `41 01 00 80`, stop (74 stores).
- LoadShader bits 36..37 = AGXMetalA11 program `+0x348 >> 6` (0x209e18244),
  a size in 64-byte units capped at 3: likely per-thread memory, not a
  store enable.

| test | kernel | shows |
|---|---|---|
| **14Le** | moves, 8 waits, store → code page +0x800, `de 00 00 00 80 00`, `41 01 00 80`, stop | word 0 → `0xc0ffee14` |
| **14Lf** | same, store → data page `0x203000` (host prefill `0x5a5a5a5a`) | word → `0xc0ffee14` |

Neither has a loop; both can't hang (-n covers any junk address).
Run: `gpu-shader-seq.sh -n -r Le Lf`. tools/g10p-check.py now frames `de`
(6 B) and `41` (4 B).

**Result (same boot, 04:55):** 14Le and 14Lf both complete (stamps 2, 3, no
fault); code page +0x800 still 0, data page target still `0x5a5a5a5a`,
dummy page unchanged. 34.2 °C, no errors, no recovery needed.

So with ready registers, an ordinary Apple store form and Apple's ending,
in both windows, **no store is visible to the host, the dummy page, or (14L8)
the GPU's own next load.** The instruction is ruled out as far as the
corpus can show. What's left is the launch: something in the job (CDM
record header bits Apple sets from `R.u8[+0x0]`/`R[+0x54]`, the
firmware's compute command, or a context/data-master setting) that lets
the USC write memory at all. Loads work, so it's write-specific.

## Offline RE after 14Le/14Lf (2026-12-03, ~05:00-06:00)

**Ruled out (read from code):**
- **Record header bits 9..11** = `(R.u8[0] + 3) / 4`, where `R.u8[0]` is the
  highest sampler index of the ESL's indirect sampler DMAs
  (`addIndirectSamplerStateDMA`, AGXMetalA11 `0x209deb330`); `R[+0x54]`
  feeds the temp count. Neither concerns memory writes.
- **LoadShader bits 36..37** = program `+0x348 >> 6` (64-byte units, cap 3):
  per-thread memory size, not a store enable.
- **Per-job registers** (firmware StartCompute `0xed3a`, re-read):
  `+0x10200` context, `+0x14020` = the 0x50-byte CDM context-switch buffer
  (`ContextSwitcherGen2::setupComputeCommand`), `+0x14000` stream,
  per-unit `+0x118d0` = USC spill buffers (`allocateUSCSpillBuffer` fills
  the user record there). Nothing write-specific.
- **The kext's static VA region table** (`__TEXT 0x1e58`, 12 × {base, size,
  shift, 0}; used by its allocator setup at kext `0x48df4`): the third field
  (`0x10/0x14/0x18`) is an allocation granule, not a permission.

**Open (read, not resolved):** the firmware's power-up programs RGX
`+0x12000 = +0x13000 = 0x100`, then `+0x12100 + 8i = P[+0x50 + 8i]` and
`+0x13100 + 8i = P[+0x350 + 8i]` for 12 entries (fw `0x81e0..0x8396`). The
kext fills those P fields from its device object (`+0x3ae0..`, `+0x3e00..`,
kext `0x322a4..0x323b4`), written indirectly. **We leave all of them 0.**
Twelve entries = the kext's twelve VA regions: if these are per-region
attributes, zero could be what lets reads through and drops writes.

**Re-read:** 14L8 (12-03 04:10) doesn't show the GPU missing its own store:
its data move (r0) had no gap, so the store may have written a stale
non-zero r0 that the load then read back (loop exits either way). A
write-back GPU cache that never reaches RAM (as on the A8X, OrchardLinux/gpu
run 65) is open again. FinalizeCompute's cache command is `0xf`; only the
power-down paths add bit 4 (`0x17`).
Corollary: the host rewrites the code page every test; stale GPU-cached
lines of it could explain the "junk" loads and 14L6's on/off success.

**Built for the next boot (DEBUG, module `powervr-14Li.ko`, `2d5e7eb578cb`):**

| test | can hang? | completes / shows |
|---|---|---|
| 14Lg | without -n | under -n: the dummy page catches USC loads (control) |
| 14Lh | no | dummy +0x800 = marker: stores reach memory (unmapped VA) |
| 14Li | yes (recover) | completes = the GPU sees its own store (code page); host word shows RAM |
| 14Lj | yes (recover) | the same on the data page |
| 14Le then 14Lk | Lk yes | Lk completes = a later job still sees Le's marker |
| o1..of | no | PTE/region sweep, now with the gap + Apple-ending store |

Also: the driver now scans the whole data page for the marker.

## Apple's GPU PTE form: no SLC bypass (offline, 2026-12-03 ~06:30)

The AGXG10P kext page-table class (vtable at kext const `0x484318`):
- `+0x150` (kext `0x49f84`) maps one page: PTE = `attr(flags) | pa`.
- `+0x180` (`0x43890`) gives attr: `1 | (flags & 1) << 1 | (flags >> 4 & 1) << 62`.
  That's Rogue's layout: valid, read-only, PM/FW protect.
- `+0x178` gives `3` for directory entries (valid + 16K page size).
- `+0x170` gives the top-level form from the object (`+0x2f8`).
- At setup (`0x4a400..0x4a63c`) Apple points every unused entry at a shared
  scratch table and page. Unmapped GPU addresses never fault on iOS, which is
  what our `g10p_nofault` copies.

**Apple never sets bit 3 (SLC bypass) or bit 2 (coherent).** We set bit 3 on
every page we map (`PVR_BO_FW_FLAGS_DEVICE_UNCACHED`). If A11 drops or
misroutes USC writes that carry bit 3, that explains reads working and stores
vanishing. Sweep o5 (`0x248000`, flags 0) was the right test, but it ran with
the old unready-register store.

Built (`e27c0d68ea37`, `powervr-14Li.ko` sha `cf8202fce8a29770`):
- `g10p_pte_clear=8` (insmod time; `GPU_KO_ARGS="g10p_pte_clear=8"` in
  `gpu-load-ko.sh`, which recovery reloads keep) maps every page Apple's way.
- The no-fault dummy page now uses Apple's form too.
- The o-sweep now uses 14Le's store (gap + Apple ending).

**Next-boot plan (needs the user's go):**
1. Default load: null, 14b, then
   `gpu-shader-seq.sh -n -r Lh Lg o5 o3 o0 Le Lk Li Lj`
   (stores first; the possible hangs Lk/Li/Lj last). rmmod.
2. `export GPU_KO_ARGS=g10p_pte_clear=8`; load: null, 14b, then
   `gpu-shader-seq.sh -n -r Le Lf Lh Li Lj`. rmmod; unset.
   If firmware init or the null job fails with bit 3 cleared, that's an
   answer too: stop and reload without it.

**Demoted (later on 12-03):** the RGX `0x12100../0x13100..` tables.
- The kext's init-time P builder (kext `0x23a00..0x24400`, P = `[x19+0x270]`)
  writes P+0x00..0x30, +0x638, +0x894..+0x95c, +0x9a4..+0x9e8, +0xdec..+0xe28
  and +0x15e0. It never writes P+0x50..0xac or P+0x350..0x3ac.
- The only source of those fields is the copy at kext `0x32250`. That copy is
  inside the power/DVFS setup function (`0x31598..`, next to the percentage
  tables `x*100/range`), and its source struct is the power configuration.
- So they are most likely clock/power-controller tables. They are not a USC
  write enable, and they rank below the SLC-bypass lead.

## 12-03 10:19 boot: store visibility and Apple's PTE form (no hang, no reboot)

Module `powervr-14Li.ko` (cf8202fc). Every job completed, fault 0, oops 0, 31.1-31.5 C.

**Phase 1** (default PTEs, -n): `Lh Lg o5 o3 o0 Le Lk Li Lj`.
- **Lg completed:** the no-fault dummy page answers USC loads at unmapped VAs
  (0xd00dd00d is non-zero, so the loop exits). The dummy works as a control.
- **Lh:** dummy page unchanged. A store to an unmapped VA writes nothing there either.
- **o5, o3, o0, Le:** host words still 0. o5 is a page in Apple's PTE form.
- **Li, Lj completed** (store marker, gap, r0 = 0, gap, load, loop while
  r0l == 0); the host word stays at its 0x5a5a0000 fill.
- **Lk (code page load check after Le) completed** while host RAM holds 0.
- So the GPU reads back a non-zero low half after its own store, but RAM never
  changes. That points to stores held in a GPU-side cache with no write-back.
  The alternative is a load that returns non-zero junk.

**Phase 2** (`g10p_pte_clear=8`, every mapping without SLC bypass): the
firmware, null job and 14b all work. `Le Lf Lh Li Lj o0` all complete and the
stores are still invisible. **The SLC-bypass bit alone is not the cause.**

**Next control (needs a go):** reload (PMGR reset), then run **Lk first**,
with no store to the code page since the reset.
- Lk hangs (expected, then recover): loads are honest, and the earlier Lk/Li
  completions mean the GPU saw its stores in its own cache.
- Lk completes: loads return junk (or a cache survives the reset), and Li
  proves nothing.
If the cache reading holds, the open question is what flushes or writes back
the GPU cache to RAM: the end-of-job cache command, FinalizeCompute's 0xf vs
0x17, the A8X-style RGX flush register, or the kick's cache-op fields.

## 12-03 10:24 same boot: the control. GPU stores sit in a GPU cache

Fresh load (PMGR reset), null job and 14b ok, then `-n -r Lk Li`:
- **Lk first:** the code-page word is 0 in RAM and nothing stored to it since
  the reset. It **did not complete** (-110), so the load honestly read 0.
  gpu-recover: RECOVERED.
- **Li:** **completed**; the host word stays 0x5a5a0000.

**Conclusion:**
- USC loads are honest.
- USC stores work and the GPU reads them back, but they stay in a GPU-side
  cache that never writes back to RAM.
- The cached data survives across jobs while the module stays loaded
  (phase 1: Lk after Le completed). A reload/reset drops it.
- With or without SLC bypass, it's the same.

**Next (offline):** find what writes the GPU cache back.
- The end-of-job / FinalizeCompute cache command (`0xf` vs the power-down
  path's `0x17`): which microsequence or kick field carries it, and what
  we send.
- Apple's compute-pass end: AGXMetalA11 endComputePass / kick flags
  (cache flush / invalidate bits in the kick or the CDM record).
- The RGX cache-maintenance registers the firmware touches (A8X: 0x3818).

## Orchard upstream check (2026-12-03 ~10:40)

OrchardLinux/gpu `cad1e28`, OrchardLinux/linux `main` (drm/agx A12 driver).

- **A10 (G9P), a10/COMPUTE.md** ("How iPadOS ends a compute pass",
  "Resolved: the type-3 blocks close the race"):
  - Results reach memory only after FinalizeCompute, whose `RGX+0x1720 = 0x13`
    step is the GPU cache flush. Groups that finish after Finalize stay in
    the cache. A later job's Finalize sometimes rescues them.
  - Fix: iPadOS's `encodeBarrier` tail: empty barrier kernel (K0 = 2, K1|2),
    type-3 DOUTC block (K1|4), fenced empty kernel (K0 = 3, K1|4), type-3
    block (K1|4), then terminate. Result: 400/400 jobs.
  - Unlike ours, A10 stores reach RAM at some point. Ours never do, even
    after many later jobs (Le, then Lk/Li/Lj/o-sweep). So on A11 either
    FinalizeCompute's `+0x18030 = 0xf` doesn't run for our jobs, or it
    doesn't write the USC data cache back.
- **A9 (G5P):**
  - `RGX+0x688` is a 3-bit self-clearing flush/invalidate request (7 at boot,
    4 at compute finish).
  - `RGX+0x1720 = global | 3 | unit` (bits 1:0 op, bits 4:2 unit,
    0x10 = compute), busy flag `0x1728` bit 0.
  - A11 firmware has neither as a flush: one init-time write of 1 to
    `+0x1720`, no RGX `+0x688`. A11 uses `+0x18030`/`+0x18038`.
- **A12 (G11P), drm/agx `agx_vm.c`:** PTE = `pa | valid | (ro ? bit 1 : 0)`,
  no cache bits. Same as the G10P kext form. The kick/run message's
  `+0x14 = 1` ("flush") matches our `WORK_FLAG = 1`.
- **A11 iPhone X** (gpu `bb95270d0`): identity and power-up only.

**Offline next:**
1. Find the condition around FinalizeCompute's `+0x18030 = 0xf` (fw `0xeeae`).
   A10's Finalize skipped its CDM stop when a microsequence argument flag
   was set. Does our microsequence (SKU 0x29/0x101/0x2a) take the flush path?
2. Find whether `0xf`'s bits cover the USC/compute unit (A9: `0x10` = compute).

## FinalizeCompute's cache command, and a host flush test (offline, 12-03 ~11:00)

**1. FinalizeCompute (fw `0xee48`) flush condition.** It writes
`+0x18030 = 0xf` and polls `+0x18038` bit 0 (or abort `[0x5d540+0x34]`).
It skips that and jumps to `0xf892` in two cases:
- `[units + idx*24 + 0xc] == 3`. StartCompute leaves 1 there during a job.
- the word its argument `+0x24` points to is non-zero. That's the record's
  `+0x28` = our `CMD_SKIP`, which is 0.

So the `0xf` command does run for our jobs. After it, if
`[unit + 8] == 1`, it clears bit 5 of RGX `+0x11f00` (= `0x11890 + 0x670`;
A9's preamble wrote `0x11f00 = 1`). Since phase 1's Lk read Le's marker
several jobs later, **`0xf` neither writes back nor drops the cache the USC
stores go into.**

**2. Every `+0x18030` value** (three newly found):

| value | where | when |
|---|---|---|
| `0xf` = 7 + **0x08** | `0xeeae` | FinalizeCompute, every job |
| `0x17` = 7 + **0x10** | `0x455c`, `0xe676` | context save (after a register save) |
| `0x27` = 7 + **0x20** | `0xf08e`, `0xf292` | **StartCompute**: when RGX `+0x16058` bit 0 is set, and on a resume path |
| `0x7ff` | `0x162a4` | crash/dump path (all bits) |
| `ctx<<24 \| …1c0/3c0/280` | `0x6776`, `0x10916`, `0x161fe`, `0x19ebe` | per-context (TLB) |

The low `0x7` is common, plus one selector bit 3, 4 or 5. A9/A10 used
bits 1:0 operation and bits 4:2 unit, with 0x10 = compute. Here the unit
holding USC data is most likely 0x10 or 0x20. The firmware never sends
either at the end of a job.

**3. Built** (`706b10ea3ed8`, `powervr-14hf.ko` sha `7afb78afeb3940bd`):
- `g10p_host_flush=CMD`: after a job completes (Fender up), the host writes
  CMD to `+0x18030`, polls `+0x18038` bit 0 for up to 10 ms, and prints
  `host flush <mode>: cmd, status before -> after`. Only then does it read
  the targets.
- `gpu-shader-seq.sh -f CMD` sets it and re-sets it after recovery.

**Next boot (needs a go):** load; null; 14b; then, one `-f` per run:
`-f 0x17 -n -r Le Lf`, `-f 0x27 -n -r Le Lf`, `-f 0x7ff -n -r Le Lf`. A target
showing the marker (`0xc0ffee14`) names the command. A "NOT DONE" status or
a hang at the next job means that command wedges the GPU: recover and go on.

### 13:48 run (same 10:12 boot, no hang, no reboot): **0x7ff writes the stores back**

Module 14hf; load, null job, mode z (fault 0), 14b all OK; 29.7-30.1 C; oops 0.

| run | Le (code page +0x800) | Lf (data `0x203000`) | dummy page |
|---|---|---|---|
| `-f 0x17 -n -r Le Lf` | 0 | `0x5a5a5a5a` | unchanged |
| `-f 0x27 -n -r Le Lf` | 0 | `0x5a5a5a5a` | unchanged |
| `-f 0x7ff -n -r Le Lf` | 0 | `0x5a5a5a5a` | **Le: +0x3ef8 = `0xc0ffee14`; Lf: +0xa2c = `0xc0ffee14`** (one word each) |

Status `+0x18038` read 0x1 before and 0x1 again ~10 us after every command,
so it can't show whether 0x17/0x27 ran at all. Every job completed; the jobs
after a 0x7ff ran normally.

What it shows:
- A store is held on the GPU until some bit of 0x7ff (outside 0x17/0x27)
  writes it out. 0xf/0x17/0x27 don't.
- The write-out goes to the **wrong VA**: one unmapped under -n (so the
  dummy page), with page offset 0x3ef8 (Le) / 0xa2c (Lf) instead of
  0x800 / 0x000. Neither is line-aligned, and the two offsets don't differ by
  the targets' difference.
- Only **one word** changed, not a 64-byte line: a write with byte enables
  (a store/write buffer), not a writeback of a cached line holding page data.
- Yet Li (store then honest load at the target) completes: the GPU's own
  read hits the held store by its right address. The address goes wrong
  only on the way out (or the held entry keeps a partial address).
- Code and data pages are `DEVICE_UNCACHED` (write-combined) and the dummy
  page too, so the host reads RAM; no CPU-cache artefact.

**Next (same boot, needs a go):**
1. `-f 0x7ff -n Le Le Lf Lf Lh`: are the offsets repeatable per target? Lh
   targets an unmapped VA (0x1108000800): does it land at +0x800?
2. Bit bisect on Le: `-f 0x47`, `0x87`, `0x107`, `0x207`, `0x407` (one per run).
3. Last (may hang): `-f 0x7ff -r Le` **without -n**: the wrong-VA write
   then faults, and the dump's fault register gives the full VA.

### Upstream check and the CDM context buffer (offline, 12-03 ~15:45)

Nothing new upstream for the A11 GPU: gpu#19 (ID/power probe) and tools#120
(firmware extraction step) only. Henrik's A12 `drm/agx` (linux#99, #105,
#114, #115, #117) runs compute jobs whose stores reach memory. Its
`agx_fw_run()` differs from ours in one per-job field we know: the compute
command's args (`cmd+0x70`, RGX `+0x14020`) are "a zeroed scratch page mapped
in that context" (`agx_vm.c`: `vm->scratch` at `kernel_start`). We pass 0;
Apple passes a 0x50-byte CDM context buffer. A 0 base would also fit the
0x7ff result: the marker landed at small, unmapped offsets.

Built (`291c409d7efa`, `powervr-14cc.ko` sha `51d1e9700127eec0`):
`g10p_cdm_ctx=1` maps a zeroed page at GPU VA `0x1110000000`, passes it in
`+0x14020` for shader jobs and prints non-zero words in it afterwards.
`gpu-shader-seq.sh -c` sets it (first option, before `-f`).

**Next boot plan** (the 0.4.8 install means a boot of our kernel via
`orchard run` from DFU):
1. load; null; 14b.
2. `-c -n -r Le Lf Li`: the CDM buffer alone. Does a target or the buffer show
   the marker?
3. `-c -f 0x7ff -n -r Le Lf`: with the write-out. Does it now land right?
4. `-f 0x7ff -n -r Le Le Lf Lf Lh`: are the wrong offsets repeatable? Lh lands
   at +0x800?
5. Bisect on Le, one per run: `-f 0x47`, `0x87`, `0x107`, `0x207`, `0x407` (`-n -r`).
6. Last (may hang): `-f 0x7ff -r Le` without `-n`: fault register = full VA.

### 15:57 boot (our kernel via orchard run; 14cc; 33.8 → 34.6 C; no errors, no hang)

Load, null, z, 14b OK. Job numbers restart at 1 after each runtime suspend.

| step | run | result |
|---|---|---|
| 2 | `-c -n -r Le Lf Li` | CDM buffer untouched (0 words); targets unchanged; dummy unchanged |
| 3 | `-c -f 0x7ff -n -r Le Lf` | Le job 1 → dummy +0x3cf8, Lf job 2 → +0xa2c: **CDM buffer changes nothing** |
| 4 | `-f 0x7ff -n -r Le Le Lf Lf Lh` | jobs 1-5 → +0x3cf8, +0x82c, +0x1b8c, +0xf08, +0x2974 (Lh too) |
| 5 | Le with `-f 0x47/0x87/0x107/0x207/0x407` | **only 0x47 writes out** (+0x3ef8); 0x80, 0x100, 0x200, 0x400 do nothing |
| 6 | `-f 0x47 -r Le`, no -n | **write fault at `0xb9b78afcc0`**, context 0, requester 0x11, level 2; no hang |

- **Cache command bit 0x40 writes held USC stores out.** The firmware never
  sends it except inside 0x7ff (crash/dump path).
- The address it writes to is `0xb9b78afcf8`, which is in the **register-noise
  family** of the 12-02 load faults (`0xb9b78efec0`, `0xbdb7cafec0`,
  `0xadb7cafcc0`, …: uninitialised register SRAM). The offset follows the job
  (a different register slot), not the target. So **the store's base isn't
  r4:r5**: it reads a register our moves never write. 14Y2 "worked" because
  every register held the target. Li's completion can't tell this apart: its
  `if` may test all of r0, and the fill `0x5a5a0000` is non-zero.
- The CDM context buffer (`+0x14020`) isn't involved.

Built (`a3a3e96f26a6` local DEBUG, `powervr-14tag.ko` sha `40c2748e64684f8e`, same
kernel, so no reboot needed):
- **14Ll:** every pair rk:rk+1 (k = 0..15) = `0x1108000000 + k*0x200`
  (unmapped), r0 = marker (pair 0 → +0x2e14), gap, store, Apple's ending;
  two register chunks. With `-f 0x47 -n` the dummy offset names the base pair.
- **14Lm:** every pair = data-page target `0x203000` (host prefill
  `0x5a5a5a5a`). With `-f 0x47`, the host should see `0xc0ffee14` in RAM.

Next (same boot, needs a go): swap in 14tag; `-f 0x47 -n -r Ll Ll Lm`, then
`-f 0x47 -r Lm` without -n.

## FIRST HOST-VISIBLE SHADER STORE (same boot, 12-03 16:05-16:25)

No reboot: each test was a module swap on the 15:57 boot. One hang (a write
fault blocks the next job), and `gpu-recover.sh` cleared it (RECOVERED). The
battery climbed 34.1 → 36.5 C, so the session stopped at the start limit.
No kernel errors.

| test | registers | write-out | result |
|---|---|---|---|
| 14Ll ×2 | pair k = unmapped + k·0x200 | `-f 0x47 -n` | dummy **+0x10** (= a pair's high word 0x11): low word from an odd register |
| 14Lm | every pair = target | `-f 0x47 -n` | dummy +0x0 (odd regs = 0) |
| 14Ln ×2 | rN = N·0x100 + 0x40 | `-f 0x47 -n` | dummy **+0x140 → r1** (first run: no write seen, probably late) |
| 14Lo | Ln, r1:r2 = target | `-f 0x47`, no -n | **fault `0x3000203000`**: low word right, bits 32..39 = 0x30 |
| 14Lp ×2 | r1:r2 = target, rest 0 | `-f 0x47` | **fault `0x4a00203000`**: the high bits aren't r2 or any tagged register |
| 14Lp | same | none | job **timed out**: the latched fault blocks the next job → recovered by reload |
| 14F/14G/14I | uniform base u0:u1 / r2:r3 64-bit | `-f 0x47 -n` | dummy +0x100c / +0x100c / +0x1b0c (wrong) |
| **14Lr** | Lp + **r1 by the 64-bit move `d2 07`** (bit 8 set, odd D = 3) | `-f 0x47` | **data-page target = `0xc0ffee14`**, no fault |
| 14Lr | same | none | target stays `0x5a5a5a5a` |

**So a G10P shader store needs both:**
1. **Address in r1 as a 64-bit value.** Our `device_store` encoding
   (`45 01 04 01 00 d0 12 00`) takes its address from r1, which acts as a
   64-bit register: the 32-bit `d2 01|D<<9` move writes only its low half and
   leaves the upper half as power-on noise (VA bits 32..39). `d2 07`
   (64-bit, D = 3) zero-extends. How "A = 4" maps to r1 is still to be decoded.
2. **Write-out: RGX `+0x18030` cache command with bit 0x40** (we send 0x47)
   after the job. Without it the store stays on the GPU. FinalizeCompute's
   0xf doesn't include it.

Every store result before this (14c-14o, o-sweep, Le/Lf/Li, the "GPU-side
cache" theory) mixed up these two effects. Li/Lk's reads are suspect for the
same register reason (loads use A = 4 with bit 26 set = r4:r5, honest).

**Next:**
- Offline: decode the store/load address fields properly (why A = 4 is r1
  for stores; 64-bit register semantics), and the move forms; rerun
  g10p-check.py on Lr.
- Find how Apple gets bit 0x40 sent: firmware paths that write `+0x18030`
  with 0x40 (0x7ff only?), a kick/Finalize flag, or a microsequence command.
  Until then the host sends it after each job (a driver could do so in its
  completion path).
- Device: Lr variants (other offsets, several stores, 64-bit loads through
  r1), then a real compute kernel.

### How Apple's firmware sends the write-out bit (offline, 12-03 ~16:40)

Bit 0x40 is in the per-context cache command `ctx << 24 | id << 16 | 0x1c0`
(fw `0x6772`), issued from the retirement walk `0x65f6` (callers `0x345e`,
`0x7dec`, `0xcbe8`, each after a ring read index advances and when the
queue's `+0x7c` or `+0x50` is set). For each context state on the queue's
list it reads three bitmasks with 4-word arrays after them:

| ctx state | meaning |
|---|---|
| `+0x04` | context id (our `CTX_ID` = 1) → bits 16..21 |
| `+0x20` | MMU context → bits 24+ |
| `+0x24` / `+0x28[4]` | mask A + per-bit words |
| `+0x38` / `+0x3c[4]` | mask B + per-bit words |
| `+0x4c` / `+0x50[4]` | mask C + per-bit words |

If any mask is non-zero it writes the command, polls `+0x18038`, clears the
masks and their words, and cleans the context state's lines from the
firmware's cache. All three are 0 for us, so it never runs.

Mask C is set in `0x7b9e` (fw `0x7e6a`), the handler in record 4 of the
five-engine ops table at `0x2f870` (16-byte records {?, ?, handler, 0};
handlers `0x73e3`, `0x7a9d`, `0x7a97`, `0x7aa3`, `0x7b9f`; we submit on engine
2). It does this for a record whose `+0` type is **7 or 9**:
`ctx = [r+0xc]`, `ctx+0x20 = [r+0x10]`, `ctx+0x50[bit] = r+0x24`,
`ctx+0x4c |= 1 << [r+0x34]`. So Apple probably sends a separate type 7/9
command (engine 4) after work that writes memory, and the write-out happens
when it retires.

**Next device check (cheap, no build needed):** `-f 0x101c0` (ctx 0, id 1,
the firmware's exact form) and `-f 0x1c0`, `-f 0x40` with 14Lr: does the
per-context form write the store out like 0x47? If so, a driver can send
`ctx<<24 | id<<16 | 0x1c0` after each job (as the firmware would) until the
type 7/9 command is understood.

**Next device round (built: `1f5e2b2e2100`, `powervr-14ls.ko` sha `7d8e192572502afa`;
same kernel, no reboot):** swap; null; 14b; then, all with 14Lr's kernel unless named:
1. `-f 0x47 -r Lr Ls`: Ls must put the marker at data +0x3124 only (exact address).
2. `-f 0x101c0 -r Lr`, `-f 0x1c0 -r Lr`, `-f 0x40 -r Lr`: does the firmware's
   per-context form (or bit 0x40 alone) write the store out?
3. `-r Lr` twice with no `-f`, the second after a runtime suspend (> 1 s idle):
   does anything else (power-down 0x17 path) write it out?
No test here should fault: every address is mapped.

### 16:31-16:40 round (same boot; 32.8 → 34.3 C; no hang, no errors)

First try with `14ls`: Ls faulted at `0x2400203100` (= `0x24_00203124`; the
fault register drops the low 6 bits). So **`d2 07` writes r1's upper 32
bits**: r1 is a 64-bit register, with D = 2 its low half and D = 3 its high
half. Lr only worked because `0x203000`'s low byte is 0. Fixed (`d2 07` =
upper word, 0), plus a 2 ms wait after the host write-out (`14lt`,
`2f9035c2965cf345`):

| job | test | result |
|---|---|---|
| 3 | Lr, 0x47 | not written (the first shader job after 14b missed, 3 of 3 times so far) |
| 4 | **Ls**, 0x47 | **marker at data +0x3124 exactly** |
| 5 | Lr, 0x47 | marker at +0x3000 |
| 6 | Lr, **0x101c0** | not written |
| 7 | Lr, **0x1c0** | written |
| 8 | Lr, **0x40** | written |
| 9 | Lr, no write-out (job 1 after a suspend) | not written |

- **Store recipe:** r1.lo = `d2 05 <lo>`, r1.hi = `d2 07 <hi>`, data in r0,
  `45 01 04 01 00 d0 12 00`, then a cache command with bit 0x40 after the job.
- **The write-out bit is 0x40 on its own.** The firmware's per-context form
  `ctx << 24 | id << 16 | 0x1c0` works with id 0, but not with id 1 (our
  context state's `CTX_ID`): the id field selects which context to write
  out, and our jobs run as id 0.
- Open: why the first shader job after 14b loses its store.

### Offline (12-03 ~17:00)

- **Apple's register-base stores** (`At=0, Ot=1`) use A = 2, 6, 10, 14 with a
  flag nibble 4 or 8 at bits 40..43 (ours: A = 4, nibble 0); their address
  registers come from 64-bit `0e`/`8e` adds or 16-bit moves. Full decode left
  for later; our recipe works.
- **No `get_sr`-like opcode (low 7 bits 0x72)** in the corpus census: thread
  IDs probably come preloaded in registers. That needs a device experiment.
- **The first-store-after-14b miss is likely a stale USC instruction cache:**
  14b runs outside the seq script, so no host cache command follows it, and
  its kernel is a lone `stop` at `esl+0x40`, where the next kernel starts.
  Every job after a `0x47`/`0x40` write-out ran its new code (Lr right after
  Ls, same lines). Lr at 16:24 followed only the null job (no USC code) and
  worked. The 0x101c0 miss followed a flushed job with the same code, so it
  is real. The firmware sends `0x27` (bit 0x20) at StartCompute when RGX
  `+0x16058` bit 0 is set: a "code changed" invalidate?

Built (`powervr-14pf.ko` sha `378f9707cfdbde5f`): `g10p_host_preflush=CMD`
(seq `-p CMD`) writes CMD before the kick.

**Next round** (each line preceded by a lone `gpu-shader14.sh b`):
1. `-f 0x40 -r Lr` (control: expect a miss);
2. `-p 0x27 -f 0x40 -r Lr`;
3. `-p 0x7 -f 0x40 -r Lr`;
4. `-p 0x20 -f 0x40 -r Lr`.
A hit in 2-4 names the invalidate a driver must send before each job (or
whenever kernel code changes).

### Register dump and record override (built, 12-03 ~17:15)

`powervr-14lt2.ko` sha `abafac4e46ca7829` (local DEBUG `74c6b94f9a4e`), which
also has the preflush:
- **14Lt:** r1 = slot address (`d2 05` per slot, `d2 07` = 0 once); each 32-bit
  half R = 0, 1, 4..31 is stored as it was at kernel entry (store data
  field bits 9..15 = R, bit 8 set) to `data + 0x3400 + 4R`. The host fills the
  area with `0xeeeeeeee` and prints it (`Lt: halves …`). A slot left
  `0xeeeeeeee` = that store didn't land (or R isn't encoded as assumed).
- **`g10p_rec_word=N` / `g10p_rec_val=V`:** CDM record word N (2..7, grid and
  thread counts, all 1 today) = V.

**Next round** (after the preflush lines above, no reboot):
5. `-p 0x27 -f 0x40 -r Lt`: baseline dump, 1 thread.
6. Last (a bad count could hang, so `-r`): for N = 2..7 one at a time,
   `g10p_rec_word=N g10p_rec_val=2`, then Lt: halves that change from the
   baseline are the ID registers (all threads write the same slots, last
   writer wins).

### 16:40 preflush round (same boot, 36.2-36.5 C): 0x20 wedges the cache unit

`powervr-14lt2.ko`; each line = lone 14b, then `-f 0x40 -r Lr` with:

| job | preflush | result |
|---|---|---|
| 3 | none | not written (the miss again: 4 of 4) |
| 5 | `0x27` | not written |
| 7 | `0x7` | not written |
| 9 | **`0x20`** | status `0x1 -> 0x0`, never done; **job hung (-110)** |

- **No pre-kick invalidate fixed the first-job miss**, so the stale code cache
  theory is weak. Still to look at: something about the first job after 14b
  (14b submits through gpu-shader14.sh directly; jobs 5/7 also followed a 14b).
- **`0x20` alone wedges the cache command unit:** status `+0x18038` went to 0
  and stayed there, and the next job hung. At the recovery's rmmod the
  firmware crashed (RTKit exception in System mode, PC `0xeec8`): its
  teardown writes `0xf` to `+0x18030`, then the read of `+0x1803c` faults
  (r3 = `0xc0018038`). The reload (PMGR reset) brought it back: null job,
  MMU fault 0, 14b all passed. gpu-recover.sh said NOT RECOVERED only because
  the firmware crash logged during its rmmod. **Never send `0x20` without the
  low bits** (the firmware only sends `0x27`).
- Round stopped there (a hang + 36.5 C); the 14Lt dump and record-count tests
  didn't run.

### 16:47-16:55 register dump round (same boot, 35.6-36.0 C, no hang, no errors)

`gpu-shader14.sh` now counts kernel errors from its own run marker only (the
16:40 firmware crash made every later run "stop: errors").

**Store data field** (bits 9..15 of the first halfword), from the
`14lt2` dump with field = h for h = 0, 1, 4..31:
- fields 8 and 10 both stored the slot's own address (r1.lo), 12 and 14 both
  stored 0 (r1.hi); 4/6, 16/18, 20/22, 24/26 and 28/30 matched in pairs.
- **The data register is bits 11..15, counted in 32-bit halves like d2's D**
  (r0.lo = 0, r0.hi = 1, r1.lo = 2, …). Bit 9 set gave 2-byte stores (a size
  or 16-bit flag); bit 10 not yet tested.

**Register contents at entry** (`14lt3` `c13d1f54a3446777`, all halves
0..31 = r0..r15 except r1): **all noise**, uninitialised SRAM. The same job
slot after a fresh load and after a runtime suspend gives nearly the same
pattern with a few bits flipped. With CDM record words 2..7 set to 2 one at
a time, all jobs completed and nothing changed deterministically.
**r0..r15 hold no preloaded thread or group IDs** in this setup. They come
from somewhere else: a special-register read (A11 opcode unknown; no
G13-style 0x72 in the census) or a USC/PDS setup step we don't do yet.

### Offline 12-03 ~17:10: G10P get_sr found (iOS precompiled compute kernels)

- The graphics corpus explains the register numbering: `passthrough_vertex`
  reads the vertex ID from source byte `0xca`/`0x4a` (low 6 bits 0x0a = 16-bit
  half 10 = **Mesa r5**, never written: preloaded, as on G13). Source bytes =
  6-bit 16-bit-half index + 2 type bits. Our "r1.lo/r1.hi" address pair is
  **Mesa r2:r3**; `d2`'s D is a 32-bit register number.
- G10P is not G13's layout: iadd is 6 bytes (`0e DD AA BB ff ff`, sources in
  bytes 2/3, G13 has B at bit 28), and `0x52|0x80` is a move (G13: exec-mask
  stack ops).
- iOS 16 ships **precompiled G10P pipeline libraries** (`*.pipelinelib/
  pipelines.g10p`, LPPM like ds.g10p) in QuartzCore, VectorKit, RenderBox,
  PencilKit, SiriUICore, …: 948 fragment, 237 vertex and **14 compute**
  objects (metadata section `__GPU_METADATA,__compute`). Extracted to the
  scratchpad only (Apple binaries, not in git).
- **All 14 compute kernels read thread positions with opcode `0x62`/`0xe2`,
  4 bytes:** `62 DD SS XX`: halfword 0 = `0x62 | D << 9` (bit 7 = a hint), halfword 1
  = SR[5:0] | SR[7:6] << 10. VectorKit's 96-byte kernel starts
  `62 08 10 04` / `62 0a 11 04` = SR 80 / 81 (`thread_position_in_grid.x/.y`,
  G13's numbering); SR 80 appears 43 times in total.
- So IDs come from get_sr, not preloads (matches the noise-only 14Lt dump).
- `tools/g10p-check.py` updated to the 12-03 model (d2 D = 32-bit reg;
  load/store A and data in 16-bit halves) and decodes get_sr; Lr/Ls/Lu
  added. Its allocation check flags Lr's moves to r16..r62, which ran fine:
  the rule is too strict (or the allocation is bigger).

**Built `powervr-14lu.ko` sha `482744e715205beb`** (DEBUG `db24d153625f`):
14Lu stores 20 SRs (80-82, 0-2, 4-6, 48-53, 20, 21, 8-10) to
`data + 0x3400 + 4k` in Apple's `62 00 SS XX` form (r0 zeroed first).
Next on device: Lu twice (first-job miss), then with `g10p_rec_word=2
g10p_rec_val=4` and `=3/3`. Expected with 1 thread: positions 0, sizes 1.

### 17:05 14Lu on device: get_sr WORKS (same boot, 33.0 C, no hang, no errors)

`powervr-14lu.ko` `482744e715205beb`, `-f 0x40`, all 4 jobs completed, all 20
stores landed (job 2 = the first shader job after load, and it landed this time):

| SR | 1 thread | rec word 2 = 4 | rec word 3 = 3 |
|---|---|---|---|
| 80 thread_position_in_grid.x | 0 | **3** | 0 |
| 81 thread_position_in_grid.y | 0 | 0 | **2** |
| 82 .z | 0 | 0 | 0 |
| 0 threadgroup_position_in_grid.x | 0 | **3** | 0 |
| 1 threadgroup_position_in_grid.y | 0 | 0 | **2** |
| 4-6 threads_per_threadgroup | 1 1 1 | 1 1 1 | 1 1 1 |
| 8-10 dispatch_threads_per_threadgroup | 1 1 1 | 1 1 1 | 1 1 1 |
| 52 thread_index_in_simdgroup | 0 | 0 | 2 |
| 48-51, 53, 20 core, 21 vm_slot | 0 | 0 | 0 |

- **G10P get_sr = `62 DD SS XX` confirmed**, SR numbering as G13.
- **CDM record words 2/3 = grid x/y in threads** (with threadgroups of 1:
  4 groups → the last writer was thread/group 3). Several threads ran: the
  first multi-thread dispatch.
- SR 52 = 2 for the y grid: threadgroups of one thread seem to share a SIMD
  group along y but not x? To check with real threadgroup sizes (words 5-7).

Next (offline): per-thread stores, address = base + 4 * SR80, using an
integer add/shift taken from Apple's compute kernels; then words 5-7
(threadgroup size).

### Offline 12-03 ~17:20: per-thread store built (14Lv)

- Apple's compute kernels compute addresses with 6-byte G10P `iadd`s
  (FaceBundles ends `0e 08 c2 c6 1a 04` + vec4 store `45 29 02 01 00 c8 f2 00`);
  the 64-bit iadd form isn't decoded yet. VectorKit's kernel writes an image
  (`31 01 18 08 …`), not memory.
- No ALU needed for a first parallel store: G10P's store layout has matched
  G13 in every field proven so far, and G13's offset field (bits 20..23 |
  32..35 << 4, `Ot` = bit 24 clear) names a register (16-bit halves), scaled
  by the element size. Apple's corpus has 22 `At=0/Ot=0` stores.
- **14Lv** (`powervr-14lv.ko` `af87349074f36788`, DEBUG `52713b635913`):
  `r0 = get_sr 80`, store `45 01 04 00 00 d0 12 00` = r0 → [r2:r3 + r0], r2 =
  data + 0x3400. Expected with element scaling: thread n writes n to slot n.
  Without scaling: overlapping bytes in slots 0..n/4 (still inside the page).
  The checker decodes it (Ot = 0 → `+ r0`) and is otherwise clean.

**Next device round:** Lv twice (1 thread → slot 0 = 0), then
`g10p_rec_word=2` with `g10p_rec_val` = 8 and 32 (slots 0..7 / 0..31 = 0..31),
then threadgroup words 5-7 with Lu (the record override takes one word at a
time: word 5 = 4 with grid 1 may be invalid, so run it last).

### 17:10 14Lv on device: FIRST PARALLEL COMPUTE KERNEL (same boot, 35.3 C, no hang, no errors)

`powervr-14lv.ko` `af87349074f36788`, `-f 0x40`, every job completed:

| run | result |
|---|---|
| Lv, 1 thread (x2) | slot 0 = 0, rest untouched |
| Lv, rec word 2 = 8 | **slots 0..7 = 0..7** |
| Lv, rec word 2 = 32 | **slots 0..31 = 0..31** |
| Lu, rec word 5 = 4 | SR 8 (dispatch_threads_per_threadgroup.x) = 4; SR 4 (threads_per_threadgroup.x) still 1; positions 0 |

- **The register-offset store works as on G13:** `45 01 04 00 00 d0 12 00` =
  store r0 → [r2:r3 + r0 × 4] (offset register in 16-bit halves at bits
  20..23 | 32..35 << 4, `Ot` = 0, scaled by the i32 element size).
- **32 threads each wrote their own word**: get_sr, the per-thread address
  and the write-out all work across a grid.
- Record word 5 feeds SR 8 (the dispatch threadgroup size) but not SR 4,
  and with word 2 = 1 only one thread ran. The threadgroup size probably
  needs the header word too (the ComputeProgramVariant formula, notes 11-30).

### Offline 12-03 ~17:30: threadgroup and compute tests built

- **Threadgroup size is record word 5** (the iOS header formula has no
  threadgroup term); word 2 is the total thread count. The 17:10 run set
  word 5 = 4 with a total of 1 thread. A second override
  (`g10p_rec_word2`/`g10p_rec_val2`) sets words 2 and 5 together now.
- **get_sr's D is a 32-bit register** (VectorKit: `62 08` writes r4, read back
  as source byte `c8` = 16-bit half 8).
- **G10P iadd (6 bytes), from the vertex shaders:** dst = bits 10..15 (16-bit
  halves; bit 9 a flag), source A = byte 2, B = byte 3 (low 6 bits = 16-bit
  half, top 2 bits = type: 0 = immediate, 1/2/3 = register + hints); `11 00`
  = plain add, `15 01` adds a shift (passthrough `0e 12 ca ca 15 01` =
  r2 = r5 + r5 << 1 = 3 × vertex ID). The checker decodes it.
- **14Lw** (in `powervr-14lx.ko`): slot tid = thread_position_in_threadgroup.x,
  slot 32 + tid = threadgroup_position_in_grid.x.
- **14Lx**: `out[tid] = in[tid] + 1`; in[] = 32 words at the code window +0x800
  (0x1000 + 0x11 i; loads there are proven, data-page loads read junk in
  14L4/14L6), copy[] at data +0x3500 (the raw load), out[] at data +0x3480.

`powervr-14lx.ko` sha `107b8cbff26dd6f4` (DEBUG `29511ee00bd1`).

**Next round:** Lw with word 2 = 32 + word 5 = 8 (expect slot tid = tid % 8,
slot 32 + tid = tid / 8); Lx with 1 thread, then word 2 = 32 (expect copy =
in, out = in + 1). Fallbacks: if copy is wrong the load form is off; if only
out is wrong the iadd immediate type is off.

### 17:27-17:32 on device: threadgroups and the FIRST COMPUTING KERNEL (same boot, 32.6-33.1 C, no hang, no errors)

`powervr-14lx.ko` `107b8cbff26dd6f4`, then `powervr-14lx2.ko` `5e3a3e47772706b6`
(the same plus the 14Lx result print, which the first build missed):

- **14Lw, rec word 2 = 32, word 5 = 8:** slot tid = **tid % 8**, slot
  32 + tid = **tid / 8** (thread_position_in_threadgroup.x,
  threadgroup_position_in_grid.x). **Words 2 + 5 = total threads +
  threadgroup size, as in the iOS record.**
- **14Lx, 32 threads:** copy[i] = in[i] = `0x1000 + 0x11 i` (load with
  register offset, from the code window) and **out[i] = in[i] + 1**
  (`0x1001 … 0x1210`). One thread: slot 0 of each only.
- So these all work on G10P:
  - **load** `05 DD 04 04 00 c0 12 00`: [r2:r3 + r0 × 4], data r(DD >> 2);
  - **iadd** `0e DD AA BB 11 00`: dst bits 10..15, sources bytes 2/3, type 0 =
    immediate, 1 = register;
  - **store** `45 …` with a register offset;
  - **get_sr** `62 …`;
  - **CDM grid and threadgroups** (record words 2..7);
  - the **0x40 write-out**.

### 17:30 14Ly on device: data-page loads work (same boot, 34.3 C, no hang, no errors)

`powervr-14ly.ko` `aa1b8ee78ebce4b3` (DEBUG `043252c2c204`): the 14Lx kernel
with in[] at data +0x3600 (`0x2000 + 0x11 i`), 32 threads. Three runs (two
plain, one with preflush `0x27`): **copy[i] = in[i], out[i] = in[i] + 1** every
time. Ordinary buffers in the data page are fine for loads too; the 14L4/14L6
"junk" was most likely the old register model (address pair r1 vs r2:r3), not
a cache problem. No pre-job invalidate needed for host-written input (the
pages are write-combined and the host writes before the kick).

### Offline 12-03 ~17:45: scale test built (14Lz)

`powervr-14lz.ko` sha `bd3aaca90e4ece80` (DEBUG `9e33fc754c42`, `75c1625d00a7`):

- **14Lz**: the 14Lx kernel over its own 64 KiB buffer at GPU VA
  `0x1120000000` (in at +0, out at +0x4000, copy at +0x8000, 4096 words each,
  in[i] = `i * 0x9e3779b1 ^ 0x13572468`, so every word is distinct).
  `g10p_big_n` threads (default 1024, max 4096) in threadgroups of
  `g10p_big_tg` (default 32) = record words 2 and 5. The host checks all
  4096 words: "Lz: K of N threads correct, W wrong, E words beyond n
  written" plus the first 6 mismatches.
- **`g10p_add_op=1`**: out = 3 · in + 5, using passthrough_vertex's exact
  shift-add (`0e 0a c2 c2 15 01` = r1 = r1 + r1 << 1, only the registers
  changed from Apple's `0e 12 ca ca 15 01`), then the immediate add with 5.
- The add kernel takes in/out/copy addresses now. The checker shows Lx/Ly
  unchanged byte for byte (both known good) and decodes Lz/Lz3.
- `device/gpu-14lz.sh` runs, safest first: (32, 32), (1024, 32),
  (4096, 32), (4096, 64), (4096, 256), (4096, 64, op 1), and last
  (4096, 1024), the largest threadgroup and the likeliest to be rejected.

### 17:42 14Lz on device: 4096 threads, every word correct (same boot, 33.2-33.3 C, no hang, no errors)

`powervr-14lz.ko` `bd3aaca90e4ece80`, `device/gpu-14lz.sh`:

| threads | threadgroup | op | result |
|---|---|---|---|
| 32 | 32 | in + 1 | 32 / 32 correct, nothing beyond n |
| 1024 | 32 | in + 1 | 1024 / 1024 |
| 4096 | 32 | in + 1 | 4096 / 4096 |
| 4096 | 64 | in + 1 | 4096 / 4096 |
| 4096 | 256 | in + 1 | 4096 / 4096 |
| 4096 | 64 | **3 · in + 5** | 4096 / 4096 |
| 4096 | 1024 | in + 1 | 4096 / 4096 |

- Distinct per-word inputs, so no thread read or wrote another's slot; no
  stray writes past n.
- **Shift-add confirmed:** `0e 0a c2 c2 15 01` = r1 = r1 + (r1 << 1); the
  `15 01` modifier word = shift by 1 (with register-type sources).
- Threadgroups up to 1024 accepted (record word 5).
- The battery didn't warm (33.2 → 33.3 C) at the lowest perf state.
- The job counter restarted at the 6th config (runtime suspend in between);
  it made no difference.

## 12-03 evening (offline): minimal and proper compute paths

**Minimal path** (driver `3e7d505fbc93`): debugfs `apple_g10p_run`. A write of
a 52-byte header (magic "G10R", version 1, code size, buffer size, grid[3],
tg[3], chunks, timeout, flags), then USC code and a buffer, runs the kernel once.
The buffer sits at the fixed VA 0x1130000000, and a read returns it after
the job. Tools:
- `tools/g10p_asm.py`: an assembler for the proven forms only (mov, get_sr,
  load32/store32 with a register offset, iadd_imm, add_shl1, end). It
  reproduces the 14Lx/14Lz kernels byte for byte.
- `device/g10p-run.py`: the phone-side runner and checker, with `--vm`/`--vmtest`.

**Proper path** (driver `b6ef3157a6ef`): on T8015 the powervr job ioctl already
reaches the G10P firmware (`write_compute`). Three things were missing:

1. **VM switch.** The generic switch wrote A10 registers (0xE140/0xE148) and
   P+0x162c. Firmware RE (fw.bin, Thumb, base 0):
   - `0x19abe` (power-up, after the RGX reprogram `0x8070`): writes each
     context index to RGX +0x17030 and the root PFN of `root[c]` (T+0x914c
     array; masks at T+0x9150..) to +0x17038.
   - `0x19cd4(ctx)`: generation compare, then RGX **+0x17020 = level | ctx << 3**,
     level from the table at 0x2fc40 = {4 (full), 2, 1}, polled until clear.
   - The compute command's `+0x10` is the MMU context (RGX +0x10200 bits 8+).

   New `switch_vm` hook: root[0] and P+0x162c. When the GPU is powered it
   also writes +0x17030 = 0, +0x17038 = PFN and +0x17020 = 4 (polled). The
   generation bump stays.
2. **Write-out.** New `write_out` hook (cache command 0x40, status bit 0,
   2 ms). It runs in the completion check before the compute fences signal,
   and the fences are capped at `wb_seq`. A chip with it keeps one compute
   job in flight. 0x20 is never sent.
3. **Code window.** `g10p_code_base` (0444, default 0x1100000000, must be
   4 GiB aligned) sets P+0x10/+0x18 and every debug use. Userspace needs the
   USC code heap, **0x2c00000000**.

There is also `g10p_vm_switch` (DEBUG), which lets userspace-VM compute
jobs through `t8015_prepare_job`.

Device tests (`device/gpu-proper.sh`, one boot, two module loads):
`g10p-run.py` (minimal path, automatic write-out), then `--vmtest` (kernel
VM, second VM, kernel VM: same VAs, different data). After that,
`g10p_code_base=0x2c00000000 g10p_vm_switch=1` runs `g10p-run.py` and
`g10p-uapi.py` (its own VM, BOs in the heaps, compute context, SUBMIT_JOBS,
syncobj; the compute command stream is 36 bytes as on the A10 feature set,
override with `--cmd-len`).

**Upstream tools worth using** (checked 12-03):
- Mesa `src/asahi/isa/AGX2.xml` + `isa.py`/`gen-disasm.py`/`test-disasm.py`
  (MIT): a data-driven AGX ISA spec. Its memory fields match G10P exactly:
  data `10:15 40:41 49 52:55`, base `16:19 36:39 27`, index
  `20:23 32:35 56:63 24 25`. A `G10P.xml` derived from it, with the ALU
  forms changed (6-byte iadd, `d2` mov, `0x62` get_sr), would give a real
  disassembler/assembler and a test harness. That beats hand decoding (and
  applegpu.py, which we don't run).
- OrchardLinux Mesa `src/imagination/g9p/`: the A10 backend (NIR to G9P,
  ISA encoders, CDM layouts). A G10P backend would sit next to it.
- Mesa's PowerVR drm-shim (`src/imagination/drm-shim`): offline compiles and
  control-stream dumps without the device.
- `gpu/tools/a10/tools/pvr-compute-test.c`: the A10 uAPI client that
  `g10p-uapi.py` follows.

### 18:11 device: minimal AND proper paths work (same boot, 33.0-33.1 C, no hang, no errors)

`powervr-vm.ko` `5221c1fe`, `device/gpu-proper.sh`:

| load | test | result |
|---|---|---|
| defaults | `g10p-run.py` 32/32, 4096/64, 4096/256 op 1 | all correct (automatic write-out) |
| defaults | `--vmtest` 1024/32: kernel VM, second VM, kernel VM | **all 3 correct**: VM switch + TLB invalidation work |
| `g10p_code_base=0x2c00000000 g10p_vm_switch=1` | `g10p-run.py` 1024/32 | correct at the new code base |
| same | **`g10p-uapi.py` 1024/32** | **fence after 2.8 ms, 1024/1024 correct** |
| same | `g10p-uapi.py` 4096/64 op 1 | fence after 2.7 ms, 4096/4096 correct |

- **The first userspace G10P compute jobs**, through the stock powervr uAPI
  (CREATE_VM_CONTEXT, CREATE_BO/VM_MAP in the general and USC heaps,
  CREATE_CONTEXT, SUBMIT_JOBS, syncobj): the 36-byte A10 compute command
  stream is right for T8015's feature set.
- The `switch_vm` hook (root[0], +0x17030/+0x17038, +0x17020 = 4) is proven;
  the `write_out` hook makes results visible by the time the fence signals.
- No write-out failure or invalidation warning in dmesg.

### 18:40 device: the clean series works on its own kernel (fresh RAM boot)

The clean branch `pr/t8015-gpu-compute` (13 commits on OrchardLinux/linux
main `5c1cf8f5`, tip `d3ff40fb`) was booted with `orchard run … --kernel
~/projects/OrchardLinux/trees/pr-t8015-gpu --no-build --busy-cpu`. Its
powervr (`powervr-clean.ko` `0919f365`) doesn't load into the old-base
kernel (`of_devfreq_cooling_register` missing).

- At boot the GPU node, now on in t8015.dtsi, probed and failed cleanly
  with `-ENOENT` (no firmware in RAM yet), as expected.
- With the firmware in /run/gfxfw (`device/gpu-clean.sh`), userspace jobs
  through the powervr uAPI only, no debugfs, no parameters:

| threads | tg | op | fence | result |
|---|---|---|---|---|
| 32 | 32 | in + 1 | 7.5 ms (first job: firmware start) | 32/32 |
| 1024 | 32 | in + 1 | 2.8 ms | 1024/1024 |
| 4096 | 64 | 3·in + 5 | 2.7 ms | 4096/4096 |
| 4096 | 1024 | in + 1 | 2.7 ms | 4096/4096 |
| 4096 | 256 | 3·in + 5 | 2.7 ms | 4096/4096 |

There were no kernel errors, the battery read 33.5 → 33.6 C, and rmmod was clean.
