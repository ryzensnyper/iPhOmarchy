# Leads from upstream Orchard, and what the A11's own firmware dumps (2026-12-02)

Offline work before test 14g: what Orchard's other GPU bring-ups (A7 to A10)
have that helps the A11, and what the G10P firmware and kext do when a job
goes wrong. The result is a DEBUG dump after every shader test (kernel commit
`4ed70a4f5560`, local), so 14c and 14g say more than "completed" or "timed
out".

## What upstream has

- **GPU desktops now run on the A7, A8, A9 (iPad 5) and A10 (iPhone 7)**,
  through Orchard's Mesa (the PowerVR `src/imagination` driver) and Zink.
  Those GPUs are PowerVR Rogue designs: their shaders are Rogue USC/PDS code.
  The A11's G10P is Apple's own design with the AGX instruction set
  (G10P-CDM-RECORD.md, A11-GPU-G10P-ISA.md), so Orchard's Mesa can't compile
  for it; the A12 (G11P) is in the same position and no one has started its
  GPU.
- Kernel (`OrchardLinux/linux` `drivers/gpu/drm/imagination/`): since our v3
  base only A7/A8 changes (compute-record alternation, ringing again for an
  untaken work-ring entry, A8 DVFS, thermal throttling on the 6s). Already in
  our base and worth reusing later: the firmware interrupt driving job
  completion (A10, `140236f9ec13`) and firmware-crash recovery (A10,
  `c2a85a28bce7`).
- **MMU fault capture** (`2d23d1b9fe85`, A9): reads RGX `0xe150`/`0xe158`
  under iOS's "MMIO licence". The A11 kext never uses those offsets (checked
  over all 101k instructions of AGXG10P), and the A11 firmware decodes its own
  faults from other registers (below).
- **`OrchardLinux/gpu`, A8X notes (run 65):** the firmware's writes stayed in
  the SLC (a write-back cache) because the GPU page-table entries lacked the
  SLC-bypass bit, so the host saw nothing until an SLC flush (RGX `0x3818`).
  Our shader page is created device-uncached, which powervr writes as the
  Rogue SLC-bypass bit (PTE bit 3). Whether the A11 gives bit 3 the same
  meaning is not known; the kext and the firmware name no SLC handling.
- `orchard-warm-restart` (kexec into another kernel from a RAM session) does
  not help us: it refuses while NVMe is in use, and it does not reset a hung
  GPU.
- `examples/ipod-gpu-drm` and `tools/a8` in `OrchardLinux/gpu`: an iOS Metal
  pass-capture program and a Vulkan "ladder" (store a constant, then more).
  The idea carries over (our `a11-ios-capture` branch); the code is A8-specific.

## What the G10P firmware does on a fault (gfx-t8015, iOS 16.7.x)

The GFX firmware is 32-bit ARM (Thumb-2), linked at 0. Its register base is
the RGX block at `0x204000000`, mapped from `P+0x688` (the same block the
driver reads), and its log object is X (init `+0x18`).

- **Page-fault handler** (fw `0x4c60..0x4f4e`):
  - RGX `+0x17040` (u64): bit 0 MMU fault, bits 8..15 requester (`<= 0x3e`,
    63-entry table at fw `0x2fb10`), bits 16..20 a second field;
  - RGX `+0x11108`: bit 0 fault, bits 2..3 type; RGX `+0x10208` bits 8..12
    match it against a slot;
  - it records the result in **host memory**: X+0xf0 (our `HEAP_SCHEDULER`,
    heap `0x34000`) `+0x2c = 1`, `+0x30` = class (0, 1 or 2); `+0x1c/+0x24`
    cleared.
- **USC dump** ("USC Pipe %u State Overview", fw `0x20c88..0x20d5a`): for each
  pipe (count at `P+0x9a4`), select it at RGX `+0x11000`, then print
  `AGX_CR_USC_{VDM,PDM,CDM}_SERV` (`+0x11218/28/38`) and
  `AGX_CR_USC_{VDM,PDM,CDM}_DEBUG_STATUS` (`+0x11240/50/60`).
- **Firmware text log** (print function fw `0x1c9a0`): `vsnprintf` into
  0xd8-byte records (type 3, sequence, timestamp, up to 200 characters) in
  rings at X+0x70 (controls, 48 bytes each, producer at +0x20) and X+0x74,
  text at X+0x104. It is skipped while the word at **X+0x6aa5** is 0, and
  Apple's release kext writes 0 there. Our layout leaves X+0x70/0x74 zero and
  points X+0x104 at a 4 KiB page, so enabling it would first need correctly
  sized buffers: a lead, not done.
- The kext (AGXG10P) turns firmware faults into restart reasons: "USC
  exception for DM: %d", "BIF%d page fault" (requestor, sideband, level,
  is_read, pm_protect, address), "timestamp timeout (locked/unlocked)".

## What changed in the driver (DEBUG, local)

`apple_g10p_shader` now prints after every test (and mode `z` prints it alone):

```
g10p dump <m>: sched +0x00 <64 bytes of X+0xf0's page>
g10p dump <m>: mmu fault <+0x17040>, fault2 <+0x11108>, slot <+0x10208>, pipe sel <+0x11000>, power <fender>
g10p dump <m>: serv vdm/pdm/cdm <...>, debug vdm/pdm/cdm <...>
```

Registers are read only, never written, and only under iOS's MMIO licence as
Orchard's A9 notes give it: Fender control non-zero, bit 29 clear, no power
request in flight, state 1..max; otherwise it says "registers not read".
Modes c, d and g also scan the whole shader page for the marker
(`marker at page +0x...`), in case the store went to another address.

## What to look for in the next run

| test | if | then |
|---|---|---|
| z (baseline) | dump values | the idle values to compare against |
| 14c | `mmu fault` bit 0 set, or sched `+0x2c = 1` | the store faulted: requester/class say which unit; the target mapping is the problem (read-only, protect bit, or the code window) |
| 14c | no fault, CDM debug status differs from z | the USC saw the store; look at the status bits |
| 14c | no fault, nothing differs | the store didn't issue, or sits in a cache: 14g decides |
| 14g | hang, fault bits set | the store issues; then 14c's write goes to a cache or elsewhere |
| 14g | completes | the store doesn't issue: encoding (bit 26, `wait` before `stop`) |

## Results (2026-12-02, booted with `orchard run --no-build --busy-cpu`)

| run | job | MMU fault +0x17040 | +0x11108 | sched record | CDM SERV | CDM DEBUG_STATUS | marker |
|---|---|---|---|---|---|---|---|
| z (idle, after a null job) | — | 0 | 0 | zero | 0 | 0 | — |
| 14c | completes | 0 | 0 | zero | 1 | 1 | not in the page |
| 14b (after a power cycle) | completes | 0 | 0 | zero | 1 | 1 | — |
| 14g | **completes** | 0 | 0 | zero | **2** | 1 | not in the page |

- Fender control reads 0 on the A11 with the core up (the driver reads
  CORE_ID in that state after every power-on), so the dump's licence keeps
  bit 29 clear, no request, state 1..max, and drops "control non-zero".
- CDM SERV counts the kernels the compute pipe has run since the GPU powered
  up (null jobs don't count; it resets with runtime PM). The kernel is
  launched.
- The store issues nothing: no write anywhere in the page, no fault with an
  unmapped target, no firmware fault record. Next: Apple's full kernel
  ending (`00de 0000 0040`, `0141 8000`, `0108`), the store's remaining
  fields against the corpus, and a kernel whose effect doesn't depend on a
  store, to show its earlier instructions run.

## Results 14h-14j (2026-12-02, same boot, module reload)

Apple's 91 G10P kernels nearly all end `0141 8000`, `0108`, mostly after
`00de 0000 0080` (40) or `00de 0000 0040` (32).

| run | ending | job | MMU fault | sched record | CDM SERV / DEBUG | marker |
|---|---|---|---|---|---|---|
| 14c | store, stop | completes | 0 | zero | 1 / 1 | no |
| 14h | store, `0141 8000`, stop | completes | 0 | zero | 2 / 2 | no |
| 14i | store, `00de 0000 0080`, `0141 8000`, stop | completes | 0 | zero | 3 / 3 | no |
| 14j | as 14h, target unmapped | **completes** | 0 | zero | 1 / 2 (after a power cycle) | — |

The ending doesn't change it: the store neither writes nor faults. CDM
DEBUG_STATUS follows no clear rule (it didn't reset with SERV before 14j).

Next (built, DEBUG `c7d29af469a3`): **14k**. The store's A field counts
16-bit halves (r2:r3 = 4), but our `mov_imm` destinations were written as
whole registers (2, 3). If they count halves too, the address never reached
r2:r3, and the store went to address 0, which the kernel VM leaves unmapped
(only userspace VMs get the zero page), so 14c and 14g looked alike. 14k
writes the address into every candidate pair. Apple's corpus uses both even
and odd `mov_imm` destinations (65 odd, 56 even) and an undecoded bit 9, so
the encoding isn't settled offline.

## Results 14k-14l (2026-12-02, same boot, module reload)

| run | change | job | MMU fault | CDM SERV / DEBUG | marker |
|---|---|---|---|---|---|
| 14k | address also in r4, r5, r6; `0141 8000` | completes | 0 | 1 / 1 | no |
| 14l | target in the driver's data page (GPU VA `0x203000`, outside the code window) | completes | 0 | 1 / 1 | not in the data page, not in the code page |

Offline, reading applegpu's G13 field layout (read only, not run):

- `mov_imm`'s destination already counts 16-bit halves (`62 09` = r2,
  `62 0d` = r3), so the original kernel did put the address in r2:r3. 14k's
  premise was wrong; it only added r4/r5/r6.
- Our store `45 01 04 01 00 d0 12 00` decodes as `device_store i32, mask x,
  r0 -> [r2:r3 + imm 0]`. Apple's G10P stores share its fixed bits
  (`4509140100d01200` and similar); G13's "bit 26 = 1" isn't set in Apple's
  G10P stores either. Apple's commonest stores take a uniform base (bit 27).

So the instructions look right, the target window isn't the cause, and the
CDM counts a launched kernel; yet no store lands or faults. What's left is
whether any thread executes: thread count/exec mask in the record (`1,1,1`
grid, `1,1,1` group), the temp-register chunk in LoadShader (bits 4..7 = 1)
against the record's word-1 low bits (`4`), and LoadShader bits 36..37.
Next offline: compare a real Apple trivial dispatch (record, ESL, kernel)
from the `a11-ios-capture` path, rather than guessing more fields.
