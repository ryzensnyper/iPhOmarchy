# Session handoff — A11 (G10P) GPU bring-up

> **Superseded: resume from [STATUS.md](STATUS.md)** (updated 2026-12-01; its
> section "Next session: start here" is the handover), with the test procedure
> in [RUNBOOK.md](RUNBOOK.md) and the compute-dispatch reverse engineering in
> [probe/G10P-CDM-RECORD.md](probe/G10P-CDM-RECORD.md). Below is the
> 2026-11-12 handoff, kept for history (mailbox/PMP era).


*Rewritten 2026-11-12 after boot #58, immediately before a session compaction.
Everything below is committed and pushed; nothing important lives only in the
conversation.  The kernel tree is committed too.*

---

## 0. How to resume (read this first)

The goal is to boot the GFX IOP's firmware (the AGX/RTBuddy) on the iPhone 8
Plus so the GPU can be driven.  Phase 2.2's stated goal — **Fender power +
RGX identity** — was met long ago (boot #15).  What is still missing is the
**mailbox**: without it the IOP firmware never sends its RTKit HELLO, so
`apple_rtkit_boot()` times out (-62) and no AGX endpoint can be started.

**The mailbox has been located** (boot #50/#51, from Apple's own kext) and it
is **dark** — its registers read zero and ignore writes, because the
Kingfisher (the IOP) is not powered.  **The blocker is the power gate**, and
the gate is written by the **PMP**, in the PMP's own address space, which the
AP cannot write directly (boot #58).

So the next session's job is: **get the PMP to ungate the GFX-KF**, or find
another way to wake the IOP.

**The PMP v2 channel on endpoint 32 is fully live and understood at the
message level** (boots #59-#63, tree `3400f64a6f76`):

```
msg = (1 << 52) | (cmd << 48) | (domain << 42) | ((arg >> 12) << 16)
ack = (cmd+1) << 48 | device-echo << 32 | value
```

cmds 1/3/5 respond; drive at ≥200 ms/message or the queue drops; cmd 3
is a read (returns a 32-bit value, ignores the payload, echoes the
device at bits 32..39); cmd 5 acks and changes nothing visible.

**The blocker**: the firmware's clg handler resolves its target through
an **eight-entry runtime registry** (`0x01017284`: count at +0, entries
pointer at +4 = 0x01017264; index = the handle's high 16 bits; entries
are C++ objects, vtable at obj+8; the getter/invoker is 0x0100a23c).
The registry is **EMPTY in the firmware image** — populated at runtime
by the PMP's device drivers — so the valid handles (idx 0..7 × id) are
not decodable from the image, and every gate request so far (device
values 123/124/148/149, or 0..7) has failed the resolve silently.

**Boot #64 (tree `ca9c2729edb8`)**: the bare-cmd acks reproduce exactly
(cmds 1/3/5 ack once per boot, 2/4/6 never); the registry-handle reads
(idx 0..7 × id {0,1,0x95,0x97}) read all-ones; and the bank[20]+bank[40]
toggle fired cleanly inside the mgmt type-3 phase — ON at
(type 3, dev 5, gate 149, payload 1), OFF at (dev 6, gate 0, payload 0).
The toggle has appeared in #59/#62/#63/#64 and only during mgmt phases.
The mailbox stayed dark throughout.

**Ranked next moves**:

1. **Boot #70 (tree `70da27210e7f`, committed, NOT built): cmd 1 across
   the device ids** (0-8, 54, 100, 120-126, 148, 150-152) with the full
   bank/mailbox watch after each — cmd 1 on live devices was only ever
   crash-checked, never watched.  Ends with the deliberate
   (cmd 1, dev 149) crash + recovery for a fresh crashlog.
2. **Offline: decode the cmd-1 handler's table writer** — the code at
   `0x10004a8/0x10004b4/0x1006d38/0x1006eb8/0x100d364/0x1010810`
   (references to the table's page 0x01014000).
3. **Offline: decode the runtime RAM objects** — the 0xb0bed0ff records
   at `0x0101728c` (stride 0x18) and the list head `0x0101de70` (the
   registered device graph — names/ids).
4. The untried `meta-sw-interrupt` lead (`/arm-io/sgx`,
   `0x233104020`/`0x2331040a0`, write 2 then 8).
5. The PMP's mgmt type-6 `SET_IOP_PWR_STATE` with the GFX identity.

See `probe/STATUS.md` boots #59-#69 and `probe/phase2.2/PMP-CRASH-LOG.md`
See `probe/STATUS.md` boots #59-#68 and `probe/phase2.2/PMP-CRASH-LOG.md`
See `probe/STATUS.md` boots #59-#67 and `probe/phase2.2/PMP-CRASH-LOG.md`
for the full data.See `probe/STATUS.md` boots #59-#64 for the full data.  The v2 message shape is now decoded from ApplePMP.kext's
own send path (`ApplePMP::_sendPMCommand`'s construction at
0xfffffff00610b868), which is better evidence than the kext vtables:

```
msg    = (1 << 52) | (cmd << 48) | (domain << 42) | ((arg >> 12) << 16)
ack    = (cmd+1) << 44 | domain << 40 | device << 32 | payload
         (ApplePMP.cpp: pm_msg_get_cmd(ack_msg) == command + 1)
```

The boot sweeps: all sixteen `cmd`s, the device forms (`arg = dev << 28`
puts the device at ack bits 32..39), and the clock-gate word
`{value[11:0], device[19:12], mode[21:20]}` in the placement the
management handler decoded — watching the GFX mailbox's CPU_CTRL, the
GFX ps entry (0x232080338) and gate-bank entry 0 (0x235280000) after
every message.  It runs at stage 3b, early, so the RTKit boot that
follows runs against a live mailbox if one of them wakes the Kingfisher;
it repeats at 9d.

Two new offline facts since the last handoff (both committed):

* **GFX-SGX (148), GFX-KF (149) and GFX-BUSY (123) all have
  `psreg 0, psidx 0`** in the ADT — their ps register is **entry 0 of
  the gate bank at 0x235280000** (boot #58 read it as 0x1f0000ff), while
  the parent GFX (124) is on at `ps_gfx` (0x232080338).
* the management endpoint's type-3 handler bails **silently** if the
  handle it resolves (`obj+52`) is not in the firmware's registry —
  which is why 336 requests never wrote anything: our device ids do not
  index the PMP's function registry.

§8.2 explains why the AP cannot ungate anything itself (the PMGR is a
dock-FIFO agent of the PMP).  §8.3 has the remaining leads, led by the
ADT's `meta-sw-interrupt`, which has never been tried.

---

## 1. Where we are

| item | value | since |
|---|---|---|
| RGX identity | `CORE_ID (0x0018) = 0x7E1` → `{ID=0x0000, CONFIG=0x07E1}`, `n=0x07`, `c=0xE1` | boot #15, every boot since |
| Fender power | the state register answers; the ack never sets | boot #15 |
| window copy | Fender `+0x200c` and IOP `+0x08` read back | boot #15 |
| IOP release | the run bit latches (`+0x2048`) | boot #15 |
| device information | `0x204d04000` — read-only, 8-byte stride; `+0x80 = 40` is the A10's `phys_bus_width` | boot #18/#40, corrected boot #55 |
| DART / IOMMU | `0x204d28000` — `dart_vm_size = 0x4f`, base `0x00020001`/`0x00100101` | boot #21 |
| firmware image | 381728 bytes = 0x5d320 (the KB's `gfx-t8015-const.bin[9:9+0x5d320]`) | boot #28 |
| architecture | **AGX** (`AGXG10P`, `AGXFirmwareKextG10PRTBuddy`) | boot #26 |
| **the G10P mailbox** | **0x204d00110** (control), **+0x114** (status), **+0x800** (TX), **+0x830** (RX) | boot #50/#51 |
| **the AGX register block** | **the Fender window, 0x204d00000** | boot #50 (proved by `+0x4008 = 0x00010704`) |
| **the PMP's gate write** | `*(device<<12 + 0x202) = (old & ~0x8960) \| (msg==1 ? 0x2000 : 0)` — it clears **bit 6** | boot #57 (offline) |
| the PMP answers us | reply = `0x40000000000000 \| payload` (an **echo**, not a status) | boot #53/#57 |

**What still fails:** the RTBuddy firmware never starts.  It never sends its
RTKit HELLO → `apple_rtkit_boot()` = -62 → `start_ep(0x20/0x21)` = -22 → the
AGX init message cannot be sent.

---

## 2. The hardware map (measured; all AP addresses)

| what | address | notes |
|---|---|---|
| RGX core window | `0x204000000` (1 MiB) | **CORE_ID is the only live word in the first 4 KiB** |
| gfx-kf region A ("IOP") | `0x204d20000` (128 KiB) | the IOP's own registers: window regs, DART at `+0x8000`, timebase at `+0x80c`, config at `+0x8130` |
| gfx-kf region B ("Fender") | `0x204d00000` (128 KiB) | **the AGX register block**: the mailbox at `+0x110`, the device-info page at `+0x4000`, the power state at `+0x1000` |
| the ADT's gfx-kf node | `reg = <0x4d20000 0x20000>, <0x4d00000 0x20000>` | the mailbox IRQs 259-262 belong here; `power-gates = 149`, `clock-gates = 149`, `force-timebase-sync` |
| the ADT's sgx node | `reg = <0x4000000 0x100000>, 0x4d00000 0x20000>` | `power-gates = 148, 123`; `has-kf = 1`; `meta-sw-interrupt` = `0x32104020 <- 2`, `0x321040a0 <- 2`, `0x8` |

**Traps — reading these hangs or resets the SoC (no panic, straight to DFU):**

* `0x204d040c0` and beyond (the hole past the device-info page),
* `0x204d10044` (the Fender window's upper half),
* `0x204000000 + 0x00` (the RGX's first core register — only `+0x18`, `+0x20` are safe),
* **anything past a PMGR window's end** — the PMGR's two windows are
  `0x232000000` and `0x235200000` (32 MiB apart, *not* 1 MiB apart; boot
  #54 took an SError by assuming otherwise),
* the A7IOP shim aperture `0x2ee00000` (not reachable from the AP).

---

## 3. The kext: the A11 uses a *different* class

The kernelcache's personality dictionary binds the GFX IOP like this:

```xml
<key>AppleA7IOPV2-GFX</key>  IONameMatch: iop-gfx,{s8000,t8010,t8011}
<key>AppleA7IOPV4-GFX</key>  IONameMatch: iop-gfx,t8015      <-- the A11
```

So the A11 is **`AppleA7IOPV4GFX`** (source
`/Library/Caches/com.apple.xbs/Sources/AppleA7IOP/AppleA7IOPV4GFX.cpp`),
**not** the V2 class our original bring-up spec was copied from.

### SOLVED: the register map

The "register map" is **not** an offset table.  The class's accessor is two
instructions (`__PLK_TEXT_EXEC` 0xfffffff00575b100):

```
ldr  x8, [x0, #256]      ; the mapped AGX register block (_agxMappedRegs)
ldr  w0, [x8, w1, uxtw]   ; ...at the given byte offset
ret
```

so the offsets the kext passes around **are** the physical offsets in the
mapped block.  (`_agxRegisterMap`, member +0x170, is a descriptor struct,
not a table.)  Reproduce all of this with `GPU-WIP/tools/a7iop-v4-gfx.py`.

### The G10P mailbox layout

`AppleA7IOPV4GFX` **overrides** `getMailboxBulk` (vtable slot +97,
`0xfffffff00575ba0c`) and does *not* use the M3Wrap base class's layout:

| offset | register | address on the A11 | evidence |
|---|---|---|---|
| **+0x110** | **CPU_CTRL** — bit 0 = enabled, 16 = TX full, 17 = RX empty | **0x204d00110** | read at 0x575b788/0x575b974/0x575b998/0x575ba44 |
| **+0x114** | **status / enable** — the host does a read-modify-write of **bit 0** | **0x204d00114** | 0x575b72c (slot +124) |
| **+0x800** | **TX data**, 16-byte words | **0x204d00800** | 0x575b94c: `add x10,x10,#2048; stp x8,x9,[x10]` |
| **+0x830** | **RX data**, 16-byte words | **0x204d00830** | 0x575b938: `add x8,x8,#2096; ldp x8,x9,[x8]` |

`0xc0000` (bits 16|17) is the "invalid" state the kext asserts against.
The message size is 16 bytes (`0x575b960: mov w0,#16`) and the control word
is a **ring queue**: bits 8-10 = TX write pointer, bits 12-14 = RX read
pointer, 8 entries deep (`0x575b8f4` decodes them).

The **M3Wrap base class** (`AppleMxWrap`/`AppleM3WrapV2`, the class used by
the M-series IOPs) uses a different set — 0x08 CTRL, 0x48 IntOutIRQEn, 0x4c
IntOutSts, 0x50 INBOX_CTRL, 0x60 TX, 0x80 OUTBOX_CTRL, 0xa0 RX — and **every
earlier boot used those instead** (boots #34/#35's `0x1111` mask, #43/#44's
"V4 enable sequence").  **+0x110 was never read once in 19 boots.**

The class hierarchy, from the kext's own REQUIRE strings:
`AppleIOP → AppleA7IOP → AppleA7IOPV1 → AppleA7IOPV2 → {V2GFX, V2Marconi,
V2PMP} → AppleA7IOPV4 → AppleA7IOPV4GFX`, plus `AppleMxWrap →
AppleM3WrapV2`, `AppleASCWrapV2/V4`, `AppleASCANS2`, `AppleA7IOPNub`.

### Which aperture is the AGX block?

Three independent correlations say **the Fender window, 0x204d00000**: the
kext reads the device-information page at +0x4008 and the power state at
+0x1008, which is exactly where we measured them; and boot #50 read
`+0x4008 = 0x00010704`, the page's third 32-bit field (the page is
**8-byte stride**, not 4).

---

## 4. What the apertures actually contain (boots #36–#58)

| place | contents |
|---|---|
| `0x4d00000` (Fender) | **only three live registers in pages 0+1**: `+0x54 = 0x6`, `+0x1000 = 1` (our own power request), `+0x1014 = 2`.  The mailbox at `+0x110` is **0** and ignores writes. |
| `0x4d04000` | the **read-only G10P device-information page** (8-byte stride): `+0x00 = 0x01001000`, `+0x08 = 0x00010704`, `+0x10 = 0x00090303`, `+0x18 = 0x00020202`, `+0x48 = 0x0f`, `+0x4c = 0x2f`, `+0x60 = 0x2`, `+0x80 = 40`, `+0x84 = 64` |
| `0x4d08000` | all zero |
| `0x4d10000` (Fender) | traps at `+0x44` |
| `0x4d20000` (IOP) | window registers: `+0x08` = window base (our own write), `+0x28 = 0x00100000`, `+0x48 = 0x4f`, `+0x800` = `00000060 00180018 00000000 60000003` |
| `0x4d24000` | **dead**: reads zero and ignores every write |
| `0x4d28000` | the DART (`+0x8000` = `dart_vm_size`, `+0x8108/+0x810c` = base config, `+0x8130`… = page-group masks), timebase at `+0x80c` |
| `0x4d30000` | a **chip-ID block**: `+0x08/+0x0c = 0xffffffff`, `+0x10/+0x14` = a 64-bit serial that counts down between boots |
| `0x04000000` | the RGX core window; only `+0x18` (CORE_ID) and `+0x20` may be read |

---

## 5. The PMP's protocol (decoded from `pmp-t8015.bin`)

> The addresses below are correct only with the *fixed* disassembler:
> llvm-mc prints one line per **instruction**, so addresses have to be
> accumulated from the encoding lengths, not from the byte offset.
> `GPU-WIP/tools/pmpdis.py` does it right; the old `pmpdis2.sh` was 12 bytes
> out, which is why earlier notes had the handler at 0x0100e920 (it is at
> **0x0100e92c**).

* the management dispatch is at **0x0100ddc2**: `ubfx r0, r3, #20, #4` — the
  **type is the message's bits 52..55** (four bits, **16 types**) — and a
  `tbb` jump table at 0x0100dde8.  Type **11 (0xb)** is SET_AP_PWR_STATE
  (the one that works), type **3** is the **clock-gate handler**
  (0x0100e92c, where the `!clg: %08x` string lives).
* the handler decodes the message's **high** word:
  bits 0..11 = the gate id (`sbfx`), 12..19 = the device (`ubfx`), 20..31 =
  the command; **bits 22..23 must be clear** or it prints "!clg".
* the value it writes is `device << 12` (or `<< 20`, `<< 21`) depending on
  the command's bits.
* the actual write (0x0100c142) is:

```
ldr   r1, [r5, #8]        ; the base = device << 12
ldr   r2, [r1, r0]        ; the register at base + 0x202
bic   r2, r2, #0x8960     ; clear bits 5, 6, 11, 12
addeq r2, r2, #0x2000     ; set bit 13 if the message == 1
str   r2, [r1, r0]
```

  **so the PMP clears bit 6 — the "gated" bit — of a per-device gate
  register at `(device << 12) + 0x202`, in the PMP's own address space.**
* the PMP answers a management request with **type + 1** and the payload
  **`0x40000000000000 | <the request's payload>`** — an **echo**, not a
  status (boot #57 proved this: 21 different payloads gave 21 different
  echoes, all in the same shape).

---

## 6. The PMGR picture

| device | id | flags | its register |
|---|---|---|---|
| GFX | 124 | perf | window 0 + 0x80338 = our `ps_gfx` (psreg 4, psidx 7) |
| GFX-SGX | 148 | no_ps | — |
| GFX-KF | 149 | no_ps | — (the ADT's gfx-kf node uses **its** gate) |
| GFX-BUSY | 123 | no_ps | — |
| PMP | 54 | perf, critical, **on** | window 0 + 0x80308 |

The GFX's ps entry decodes as `clk 1, pwr 1, actual 0xf, target 0xf` and the
GPU core answers CORE_ID, so the **core is alive** and it is the
**GFX-KF** (the Kingfisher: the mailbox IRQs 259-262, the Fender/IOP
windows) that is dark.

The ADT's `pmgr/ps-regs[0]` = `{reg 1, offset 0x80000, mask 0x00200c53}` —
the **gate bank** in PMGR window 1 (`0x235280000`).  It has 41 live entries
(8-byte stride); **twelve of them read 0x244** (bits 6, 9, 10) — the
"gated" ones.  The mask is the *PMP's* write mask: **the AP cannot write
this bank** (boot #58: every write read back unchanged).

**Boot #49's other findings:** `pmgr0+0x70000` and `pmgr0+0xa0000` are both
**DVFS/voltage tables** (0x4605 = 17925 µV etc.), not rail registers;
`pmgr1+0x80000` has entries only up to +0x140 and is **not** indexed by
device id.

---

## 7. The firmware's own view

* **IO map** (A11 `g10p.img` at 0x3759c, A10 `gfx-t8010-const.bin` at
  0x35565): the A11 sees `0x04d20000` size 0x20000 and `0x04000000` size
  0x200000; the A10 sees `0x01d20000` size 0x20000 and `0x01000000` size
  0x100000.  The same table in the *kernelcache* is at
  `__PRELINK_TEXT` 0xfffffff005069f44.
* **AGX hwdata** (the host→firmware configuration), 53 entries of
  {firmware address, mask, buffer offset}, including the timebase pair
  0x808/0x80c and the A10-pair 0xc30/0xc34.
* the firmware's **init handler** (the 0x81 message) is at img 0x19318; the
  init page is 0x98 bytes with X/T at +0x18/+0x1c.

---

## 8. The open leads, ranked

### 8.1 THE gate call goes to endpoint 32, not to management (the big one)

`GPU-WIP/probe/phase2.2/PMP-FUNCTION-CALL.md` (written earlier in this
session, still the best document in the repo) has it, and boot #57
confirms it:

* the PMP advertises **endpoint 32** — `RTKit: received endpoint bitmap
  0x1 with base 0x1 (last)` → endpoint 32, i.e. `PMPEndpoint1`, the first
  *application* endpoint.  **Our driver never starts it**: `rtkit.c`'s
  EPMAP handler only starts endpoints 0..8 (mgmt, crashlog, syslog,
  debug, ioreport, oslog), and the RTKit layer refuses to send on an
  unstarted endpoint.
* the ADT's `/arm-io` node carries `function-clock_gate = 30:clkG()` and
  `function-power_gate = 30:pwrG()` — **provider 0x30**, the clock/power
  gate provider, with **no arguments** (the device id comes from the
  caller).  Other examples in the ADT show the same shape:
  `30:TCLK(8, 100, 32768)`, `30:ARST(70)`, `30:Wait(126, 0, 0)`,
  `75:pKW4('rBK3', 0x5020000)`.
* the ApplePMGR kext has the matching classes —
  `ApplePMGRFunctionClockGate` (vtable 0xfffffff006c9edb8) and
  `ApplePMGRFunctionPowerGate` (vtable 0xfffffff006c9eef0) — both built
  with provider **0x30**, on top of
  `ApplePMGRFunctionPMPInterrupt` (vtable **0xfffffff006ca0010**, kext slots
  -1, 0 and **+12 = 0xfffffff005674354**), whose
  `_callFunctionPMPv2()` is what turns a `function-<name>` call into a
  message on the PMP v2 interface.
* **So the gate request is an RTKit message to endpoint 32 carrying a
  "call function" payload.**  Everything we have sent so far went to the
  *management* endpoint (0), which is why the PMP only ever echoed it.

**Boot #59 does all three** (committed as `6586463337d4` in the tree):
`apple_t8015_pmp_start_ep(32)`, then the sweep above, then the mailbox.
The v2 message layout is decoded from `ApplePMP::_sendPMCommand`
(ApplePMP.kext at __PRELINK_TEXT 0xfffffff0050e0e00, size 0x1b9b; its
REQUIRE strings name the pm_msg accessors — see the update to §0).  The
ApplePMGRFunction* vtable slots turned out to be OSMetaClass
constructors, not the call function; the real evidence is the send path
itself.

### 8.2 Why the AP cannot ungate anything (explains boot #58)

`PMP-POWER-MODEL.md` §2: the PMGR node has `pmp = 1`,
`pmgr-dock-fifo-agent = 1`, `pmgr-dock-fifo-channel = 3`, and `sgx` sets
`pmp-sw-interrupt = 1` — **the PMGR is an agent of the PMP's dock FIFO, so
the hardware forwards power-state transitions to the PMP.  A PMGR write can
only ever be a *request*.**  The three GPU gates (`GFX-SGX` 148,
`GFX-BUSY` 123, `GFX-KF` 149) are "virtual" (`no_ps`) devices that the
PMP has to move.  That is exactly what boot #58 measured: the AP's writes
to the gate bank were silently dropped.

`PMP-POWER-MODEL.md` §4 also records the PMP firmware's **tunable table**
(file 0x17c68): `DOCK=1 CLKG=1 PWRG=0` — **dock handling and clock gating
are on by default; *power* gating is off by default**, and it is the
AP-side `ApplePMPFirmware` kext (kernelcache strings `pmp-clock-gating` /
`pmp-power-gating` / `pmp-dock-fifo` / `light-em-up`) that can turn it on.
So `pwrG` may be a no-op until that tunable is set, while `clkG` should
work — **try the clock gate first**.

### 8.3 The remaining leads

1. **The ADT's `meta-sw-interrupt` (never tried).**  `/arm-io/sgx` has
   `meta-sw-interrupt = 0x32104020 <- 2, 0x321040a0 <- 2, 0x8` — a software
   interrupt to the GPU's *meta* processor, i.e. **a way to wake the
   coprocessor that does not involve the mailbox at all**.  In the AP's
   space that is `0x233104020` / `0x2331040a0`.  Cheap, safe, untried.
2. **The PMP's `SET_IOP_PWR_STATE` (type 6, never tried).**  The PMP's
   dispatch has type 6 → 0x0100ddde; the driver's
   `apple_rtkit_set_iop_power_state()` sends `(6 << 52) | state` with the
   state in bits 15:0, but that is for the *PMP's own* channel.  Sending
   it with the **GFX IOP's identity** in the payload may be what raises the
   Kingfisher.  (Decode the type-6 handler at 0x0100ddde offline: it shows
   which payload field carries the IOP.)
3. **The PMP's management type-3 handler** is decoded (§5) but the *device*
   field is still unexplained: `device << 12` is used as an address base in
   the PMP's space (its own PMGR descriptor is `base 0x32000000, size
   0xd8000`), so the device may not be the PMGR device id.  We swept the
   device {149, 148, 123, 124}, the gate id 0..255, the command
   {0x03, 0x23, 0x43, 0x83, 0xc3, 0x40000003, 0x80000003} and 21 payloads;
   the reply is an echo, so nothing could be learned from it.
   Note the handler's `ldrb.w r0, [r4, #56]` — **the gate id's low byte
   must be zero** to take the normal path — and the payload's low 5 bits
   select a "gate class" (31 and 16 are special).
4. **The AGX block's +0x1014 = 2.**  One live register we have never
   explained; it may be a state or a revision.
5. **The core window (0x04000000).**  The firmware can reach it, so the
   mailbox may be there — but the RGX's registers trap, so it has to be
   probed one offset at a time.

---

## 9. How to build and boot

```sh
# build (the phone must be in PongoOS: 05ac:4141)
cd /home/doug/orchard
./bin/orchard build /home/doug/omarchy-iphone/d21-desktop-boot --device d21 \
  --kernel-tree /home/doug/projects/OrchardLinux/trees/d21-touchgood \
  --pongo "/home/doug/Known Good State/loaders/Pongo.bin"

# boot the built payload
./bin/orchard run /home/doug/omarchy-iphone/d21-desktop-boot --device d21 \
  --no-build -y
```

* The kernel tree is a git repo on branch **`gpu/phase2.2`**; the driver work
  is committed as **`6586463337d4`** (boot #59: the PMP v2 call on
  endpoint 32; before it, `d63057aea2f9` = boot #58).
* The last *booted* payload (boot #58):
  **`00696796dbc95d90f4ecbb4266175da83c4bf242cb6cb2580204bd1900af8ead`**;
  boot #59 is not built yet.
* The kernel log is streamed to `/tmp/opencode/phone-kmsg.log` by
  `GPU-WIP/tools/kmsg-host.py` (pid 412793; do **not** kill it).  Boot #N
  starts at the `GFX-STAGE 0/12` line.  Per-boot extracts are in
  `/tmp/opencode/bootNN.log` (ephemeral — re-extract with the sed in §11).
* A boot counts only when the phone re-enumerates as `05ac:4144`; `RUN_EXIT=0`
  proves nothing (the upload can fail with `LIBUSB_ERROR_OTHER` and still
  exit 0 — check `orchard devices` and the log, not the exit code).
* One boot per explicit go; the phone must be in PongoOS first (after a boot
  it is in Linux and has to be restarted by hand).
* The driver is a *diagnostic* driver: it prints everything it reads, and
  each stage is one experiment.  Read
  `drivers/soc/apple/apple-t8015-gfx.c` before changing it — the comments
  record why each step is there.

---

## 10. The project's own driver

`drivers/gpu/drm/imagination/pvr_apple.c` + `pvr_apple_layout.c` are the
project's **A11/G10P** driver (not the A10's): it knows the bring-up
(`pvr_apple_fw_start()` sends `APPLE_MSG_INIT | (win_dma + 0x98000)` on
`APPLE_EP_AGX_INIT` = 0x20 and waits for the firmware's ready flag at
`heap + 0x14188`), the window layout (`WIN_INIT 0x98000`, `WIN_DESC 0x9c000`)
and the init-page fields.  Our diagnostic driver
(`drivers/soc/apple/apple-t8015-gfx.c`) compiles `pvr_apple_layout.c` into
itself (the DRM stack is a module, so its symbols are not linkable from a
built-in driver).

---

## 11. Where the knowledge is

| what | where |
|---|---|
| the boot log of every attempt | `GPU-WIP/probe/STATUS.md` (chronological, with verdicts) |
| the A11 register map we measured | `GPU-WIP/probe/phase2.2/G10P-REGISTERS.md` |
| the GFX bring-up spec | `GPU-WIP/probe/phase2.2/G10P-BRINGUP.md` |
| **the mailbox map and the V4 class (solved)** | `GPU-WIP/probe/phase2.2/A7IOP-MAILBOX.md` |
| the A12 (BadApple/Cascadia) AGX driver as a reference | `GPU-WIP/probe/phase2.2/A12-REFERENCE.md` |
| the offline RE helpers (now in the repo) | `GPU-WIP/tools/` — see `tools/README.md` |
| **the V4 GFX register map (reproducible)** | `GPU-WIP/tools/a7iop-v4-gfx.py` |
| **the PMP disassembly (fixed)** | `GPU-WIP/tools/pmpdis.py` — correct addresses; `pmpdis2.sh` is 12 bytes out |
| the project's own earlier RE (huge) | `Known Good State/firmware/GPU/` — `A11-GPU-FINDINGS.md`, `A11-GPU-G10P-LAYOUT.md`, `A11-GPU-G10P-BOOTCHAIN.md`, `A11-GPU-G10P-STAGE2.md`, the extracted `AGXG10P__*.bin` segments, `agxg10p.asm` |

Re-extracting a boot's log:

```sh
cd /tmp/opencode
L=$(grep -n "GFX-STAGE 0/12" phone-kmsg.log | tail -1 | cut -d: -f1)
sed -n "${L},\$p" phone-kmsg.log | \
  sed 's/^<[0-9]>\[ *\([0-9.]*\)\] /\1 /' > bootNN.log
```

---

## 12. Conventions

* Never read or write GPU/Fender/GFX-IOP registers from userspace or
  `/dev/mem` — only in-kernel driver access.
* Keep `simplefb`/`simpledrm`; never touch the display/panel/adpdrm, Wi-Fi or
  other lanes; no storage writes without a go (the `gpu-diag` init path
  avoids storage writes).
* Keep `powervr` unloaded; never use `apple,t8010-gpu` in the DT.
* Push only to iPhOmarchy `GPU-WIP/`; the KB mirror at
  `/home/doug/Known Good State/` is **not** a git repo.
* No Apple binary blobs (PMP/GFX firmware) in the git repo — publish the
  extraction tools only.
* Do not blind-write new PMGR windows/registers without a prior read-only
  probe boot, and remember that the **PMGR's windows are 32 MiB apart**
  (`0x232000000`, `0x235200000`); reading past a window's end takes an
  SError and reboots the phone.
* One boot per explicit "go"; each rebuild needs approval.


## Session 2026-11-14 — kernelcache RE after boot #80 (see `probe/phase2.2/KF-FIRMWARE-RE.md`)

- Boot #80 result: `0x643` is the **only** accepted type-6 domain state (the
  15-domain x {0x220, 0x20} sweep = 0 words); cmd 1 + dev 149 visibly processed
  (power-state slots -> 0x20, transaction slot holds the message).  bank0 and
  the MU stayed dark -> blind PMP poking saturated.
- Kernelcache RE: independently re-derived the firmware container (AGX kext's
  `__TEXT,__const` at file `0xbfa99f`; loadable image = `__const[9:9+0x5d320]`,
  regenerated as `/tmp/opencode/g10p.img`; tool `tools/kf-img-extract.py`).
  The G10P boot stub is byte-identical to the PMP firmware's.  The AGXG10P
  kext (47 KB at `0x553ca40`) owns the Fender method table and the
  `fenderPhys`/`fenderMap`/`startFender` ADT property names; its code is the
  `__PLK_TEXT_EXEC` cluster `0x6b5abcc..0x6b8d000`.  String xrefs go through
  dyld chained fixups, not raw pointers.
- Next: boot #81 per `KF-FIRMWARE-RE.md` section 4 — PMP gate states on dev
  149 merged with the Fender window copy + `FENDER_RUN` release and an MU poll
  for RTKit HELLO.


## Boot #81 (2026-11-14)

cmd-4 sweep 0..31 on dev 149 (78 words changed) and dev 124 (16 words) — no
bank movement this time, MU dark.  **The window readback is live** (DMA
address + size read back as written; IOP enable took) — the AP-side bring-up
mechanism is verified working end to end, so the blocker is the IOP
reset/clock (PMP gate).  Boot #82: cmd-3 state reads on 149/124/148/123.

## Boot #82 (2026-11-14)

All cmd-3/5 state reads silent.  **`d124 cmd1` pulsed bank[40] ON
(`0x1000230f → 0x1f0f23ff`) and reverted ~1.2 s later** — the PMP power-request
path is live.  Boot #83 kicks the Fender power state (Fender+0x1000) BEFORE
the window copy + run bit, per isPoweredOffWaitingForKicks().

## Boot #83 (2026-11-14)

The Fender kick is accepted and persists (state register 0x1) but the ACK
never sets; kick + cmd-1s silent, bank0 unmoved, no HELLO.  **Found a real
bug**: the IOP window copy was written as 32-bit words at an 8-byte stride,
leaving +0x0c (high half of the 64-bit window address) never written — the
boot ROM has only ever seen the truncated address 0x0c100000.  Boot #84
writes the IOP copy as 64-bit lo/hi pairs.

## Boot #84 (2026-11-14) — reverted

The +0x0c anomaly was an unwritten slot in the 6x32 layout, not a bug; the
pre-#84 IOP window write was already kext-verbatim (FINDINGS 9e).  #84's
64-bit-pair form reverted in #85.  New gaps from 9f: the IOP+0xc00 MU block,
+0x4044 bit 4, Fender +0x1010/+0x1014 — boot #85 programs all of them.

## Boot #86 (2026-11-14) — clg ON path dead end

The clg type-6 messages (mode 3, val 0xfff, ep 0) are silent and move no
banks.  The proven gate-ON path is cmd 1 + dev 151 (boot #70: triple ON).
Boot #87 sends cmd 1 + dev 151 and holds the gates ON through
timebase/window/FENDER_RUN/RTKit.

## Boot #87 (2026-11-14) — d151 works only in the crash-recovery window

cmd 1 + dev 151 on a warm PMP is processed (SRAM slots) but moves no
banks.  #70's triple ON happened ~22 s after a dev-1 crash, in the PMP's
watchdog-recovery window, and held.  Boot #88 isolates that recipe in
power_on_kf() (crash -> 21 s wait -> d151 x2) called in stage 5/12 right
before FENDER_RUN, so the ON state is ms from the release (#82 revert
~1.2 s).

## Boot #88 (2026-11-14) — crash recipe unreproducible; ADT gate decoded

The dev-1 crash + recovery-window d151 did nothing (the crash itself did
not happen).  Decoded: bank[0] = 0x235280000 IS the ADT's gate register
for GFX-KF/SGX/BUSY (psreg 0 -> pmgr1+0x80000+psidx*8), target=ON,
actual=0, auto=1, PMP-writable only.  The 15-op table = the KF bring-up
((6<<52)|0x0095X643, X=0..14, on dev 149); the rail walk advances per
pass.  Boot #89: six full passes, then the KF attempt.

## Boots #89/#90 (2026-11-14) — pass replay: one kernel death, no walk

#89: pass 0 completed (tables rebuilt), pass 1 op 4 killed the kernel
silently.  #90 (3 passes, 5 s settle): survived, all ops silent, bank[0]
never moved in 45 samples; the #74 rail walk did not fire (it is
timing-dependent — #73/#74/#75 are the same tree and differ per boot).
Model: ops stick only inside the PMP's ~110 ms rail-tick windows.
Boot #91: feedback-driven walk (repeat each rail op until a bank moves).

## Boot #91 + the #92 reframe (2026-11-14)

The feedback walk failed like #90 (tick pulses only, bank[0] never
moved).  Reframe from the A13 reference + ADT flags: GFX-KF has
notify_pmp = False — the PMP is not in its power path; bank[0] reads
{auto, actual f, target f} and differs from ACTIVE ps_gfx only in bits
8/9; #58 never tried 64-bit writes or setting in-mask bits 10/11/21.
Boot #92: dump the 8-byte ps entries, then a 64-bit write sweep on
bank[0] (active shape / bit 21 / bits 10+11 / clear bit 6 / 32-bit),
watching CPU_CTRL; the mailbox bring-up stages run right after.

## Boots #92-#94 (2026-11-14) — notify_pmp=False; the A13 reframe; +0x14000 trap

bank[0] = 0x1f0000ff is already the ON shape (A13 semantics; bits 8/9
are auto-PM history); GFX-KF notify_pmp=False — the PMP was the wrong
agent all along.  #92: bank[0] bit 10 AP-writable/self-clearing.
#93: died on the Fender +0x14000 read (SError; A13 warns Fender reads
need GFX on).  #94: same dump minus +0x14000; AGX_PMGR chunked read
(the KF clock candidate) is the goal.

## #95/#96 (2026-11-14) — AGX_PMGR = a bridge port; display flicker; dock-FIFO theory

AGX_PMGR (0x205000000) = the GPU bridge-port registers only (readable
extent 0x7c00, +0x7c00 SError'd).  USER REPORTED display flicker after
#92-#95: bank[0] is shared with the display (DISP0_* map there) — all
AP bank writes disabled from #96 on.  The ADT decode: 123/148/149 are
no_ps VIRTUAL devices (no register); the pmgr = the PMP's dock-FIFO
agent (channel 3); gfx-kf's gates = itself (bank[0] via the 149 entry
decode was misleading).  #96 = a real observed ps_gfx cycle (SRAM
snapshot first) to hand the PMP the transition.

## #96/#97 (2026-11-14) — manual-mode transitions reach the PMP; f->0 kills

The retoggle never worked: with auto=1 the target write is ignored.
Manual (auto=0) + target 0 = accepted -> silent SoC death (PMP GFX-off
handler fragile).  #97 steps f->4->f (state 4 = clock-gated idle per
the A13) with the PMP ps + crashed flag watched.  Display flicker
self-resolved in iOS (user report).

## #97/#98 (2026-11-14) — any accepted GFX transition is fatal; oracle-then-transition

target 4 (clock-gated idle) also killed the SoC silently.  #98: crash
the PMP once (cmd-1-dev-149), recover via reinit/boot/start_ep, then
transition f->4->f on the valid registry.  If the death and the oracle
are the same resolver bug, the transition should now survive and the
PMP should execute the 15-op bring-up.

## #98/#99 (2026-11-14) — oracle works; recovery must wait out the watchdog

#98: crash ✓, but boot -> -62 at 15 s (watchdog = 15-30 s).  #99: wait
30 s + verify the registry re-init, then boot and transition.

## #99/#100 (2026-11-14) — the host RTKit boot never revives the PMP; go raw

#99: boot -> -62 twice after the watchdog window.  #100: 35 s wait +
reinit (crashed flag only) + raw mailbox STARTEP/d149 via
apple_mbox_send, then the transition.

## #100/#101 (2026-11-14) — the PMP is unrevivable; the registry is the lead

The PMP does not self-recover from the dev-149 crash and raw mailbox
sends are not taken (0 words differ).  New lead: the PMP's registry is
EMPTY at boot and iOS registers devices via the dock FIFO (channel 3).
#101 = dump the PMP control block (0x232400000) live, read-only.

## #101/#102 (2026-11-14) — the pwrgate bank is the new lead

The PMP control block = empty/traps at 0x4c00.  The ADT power-gates
lists = pwrgate ENTRY indices (PMP [54,55], gfx-kf [149] at +0x950);
the A13 pwrgate bank = pmgr+0x9c000, 16-byte entries, head word
0x80000000 on iOS (AP-writable).  #102 = read 0x2329c000 (head + the
GPU/PMP entries) + the head-word write test.

# A11 G10P GPU BRING-UP — HANDOFF (rewritten 2026-11-15, boot #113)

Read this file first. Everything essential from boots #1–#113 is here;
the per-boot details live in probe/STATUS.md and the KB files.

## WHERE WE ARE (one paragraph)

The bring-up runs the A10-proven powervr path end to end, and the PMP
war is WON at the protocol level: the "dev-149 crash" = our messages
carrying handle **slot 0** (msg bits 32-47) = the poisoned registry entry
(0xdeadc0de), making the PMP's resolver vsnprintf a garbage format
string. With **slot 1** (the live device-graph object) every message
processes cleanly, cmd-1 (1,dev) REGISTERS the device, the KF bring-up
op plan (15 ops) builds, and op 0 executes. The driver now registers
123/148/149 + sends the rails via slot 1 at probe (#118). What still
fails: ops 1-14 never execute, the banks never move, the Fender ack
never sets, the mailbox stays dark. THE TOP LEAD = the PMP is sending
2-word AKF management messages ({0x4, 0x8000000000000000}) that our
1-word rtkit driver misreads and drops unanswered.

## THE CHAIN (what the bring-up needs, in order)

1. **The PMP raises the GPU rails** — cmd-4 to dev 148/149 on ep 32
   (silent, safe; boot #65 proved the rails = bank[20]/bank[40] toggle).
   The powervr driver now sends these before the Fender state request.
2. **The Fender power state** — `fender+0x1000 = 0x11` (state 1 +
   request). The register accepts it (state reads back 1) but **the ack
   (+0x1010) never sets and the sequencer (+0x1018) never steps** —
   power is never applied.
3. **The mailbox wakes** — CPU_CTRL at fender+0x110 (V4GFX offsets) or
   IOP+0x4000 (V2 style) — both read 0 in every boot. Its own power
   state mirrors at **fender+0x1008/+0x1020 (= ps_gfx_kf)** read 0 and
   reject every ps poke (0x1/0xf/0x11/0x1f, both registers).
4. RTKit boot → HELLO → the G10P layout init (pvr_apple_layout.c).

## THE CURRENT FRONTIER (was: the firmware delivery — SOLVED)

The patched PMP firmware now ships in the **initramfs** (the orchard
stages `rootfs/lib/firmware/apple/*` into it; the PMP probe at 0.65 s
reads it there — the NVMe-root copy never mattered). Firmware v2 = the
three neutered parser walks (0x86a2/0x866c/0x86e2, md5
d21fc51d05bfcfae7e52514563cbe185); NOTE: with slot-1 handles the patches
are probably unnecessary (the crash = the poison slot, not the parser) —
keep them anyway, they are verified live in SRAM.

## THE PATCHED PMP FIRMWARE (the artifact)

- /tmp/opencode/pmp-t8015-patched.bin (md5 4f6d1f26bf1c82c6eaaaa31d11da0424)
- = pmp-t8015.bin with ONE 2-byte change at file offset 0x86a2:
  `ldrb r0,[r5]` (28 78) → `movs r0,#0` (00 20).
- Why: cmd-1-dev-149 (the only crashing message shape) makes the PMP's
  dev-149 resolver strlen-walk a garbage name pointer. The patch ends
  the walk immediately; the PMP survives and its state machine proceeds
  (it had already built the 15-op gate table before crashing).
- The original = /tmp/opencode/pmp-t8015-orig-backup.bin.
- boot #112 (unpatched delivery): the PMP came up in 0.65 s (the built-in
  firmware) and the oracle module crashed it at exactly 0x010086a2 —
  the proof the built-in copy runs.
- The oracle module = /tmp/oracle.ko (the source =
  .orchard-out/apple-16k/output/gfxprobe/oracle.c): sends cmd-1-dev-149
  on the live phone via SSH and reports the PMP's crashed flag + the
  banks + the 15-op table. THE test tool for the patch.

## THE WORKING BOOT/ITERATION SETUP

- Build: `cd /home/doug/orchard && ./bin/orchard build
  /home/doug/omarchy-iphone/d21-desktop-boot --device d21 --kernel-tree
  /home/doug/projects/OrchardLinux/trees/d21-touchgood --pongo
  "/home/doug/Known Good State/loaders/Pongo.bin"`
- Boot: `./bin/orchard run ... --no-build -y` (the phone in PongoOS =
  05ac:4141; a payload boot = re-enumerates as 05ac:4144).
- The new kernel boots to a FULL Arch Linux ARM userspace: **SSH
  root@172.16.42.1, password "alarm"** (the USB network enp13s0f3u3 =
  172.16.42.2/30). dmesg over SSH replaces the old kmsg TCP stream (the
  listener at /tmp/opencode/kmsg-host.log wedges on mid-boot deaths —
  restart it if needed).
- The kernel tree = d21-touchgood (branch gpu/phase2.2); the orchard =
  rebased onto origin/main (the A10 GPU stack is IN). The component
  cache = keyed on the kernel-TREE content only — the orchard-side
  config changes do NOT bust it (touch a source file).
- Out-of-tree modules build via podman (the tree ro at /src, the output
  rw at /out): see the gfxprobe/oracle Makefile pattern in
  .orchard-out/apple-16k/output/gfxprobe/.

## THE KEY FACTS (verified this session)

- **ps_gfx (0x232080338, dev 124)** = 0x1f0003ff = ON (the A13 semantics:
  0x1f0000ff IS the on value; bits 8/9 = auto-PM history). The GFX domain
  is UP — Fender/RGX answer reads.
- **GFX-SGX/KF/BUSY (123/148/149) are no_ps VIRTUAL devices** — no
  register; the PMP must move their gates. gfx-kf's ADT node:
  power-gates = [149], clock-gates = [149]; sgx: [148, 123];
  pmp-sw-interrupt = 1. notify_pmp = False on all GPU devices.
- **The Fender state = the GPU clock/power step** (the pvr driver's
  request_power_state writes FENDER_POWER_REQUEST|state to +0x1000).
  State 1 accepted; ack/sequencer dead.
- **The PMP's registry is empty at boot** — iOS registers devices via
  the dock FIFO (the pmgr = its agent, channel 3). The FIFO is not
  AP-visible (the control block traps at +0x4c00; pmgr1 = mapped, the
  live blocks = +0x0/+0x1000 (config), +0x40000, +0x7c000 (fffffe11),
  **+0x9c000 (80040318 — the pwrgate/dock block, bit 31 set)**, +0xb4000
  (the perf block), +0xb9000 (changes = live)).
- **pmgr0 = 1 MiB only** (0x232000000-0x2320fffff); the A13 offsets
  (+0x9c000, +0xa0000) trap on T8015.
- bank[0] = 0x235280000 shared with the DISPLAY path (DISP0_* map there)
  — **never write it from the AP** (the user reported display flicker
  after #92's writes; all AP bank writes are disabled since #96).
- The AGX_PMGR (0x205000000) = a bridge port, not a ClkGen (readable
  extent 0x7c00).
- The powervr probe failure powers the GPU domain off (the genpd) —
  the IOP registers trap afterwards; only the Fender window stays
  readable.

## THE FILES THAT MATTER

- drivers/gpu/drm/imagination/pvr_apple.c — the A10 flow + the G10P
  additions (the rail requests before the power state, the failure dump
  with the ps pokes). The match = apple,t8015-gpu (pvr_drv.c).
- drivers/gpu/drm/imagination/pvr_apple_layout.c — the G10P firmware
  layout (Henrik's port; compile-validated only).
- arch/arm64/boot/dts/apple/t8015.dtsi — the gpu node (iop = 0x4000 now;
  NO operating-points-v2 yet — the ADT's sgx perf-states are zeroed so
  the m1n1 pstates patch leaves the OPP empty).
- drivers/soc/apple/apple-t8015-gfx.c — the OLD diagnostic, PARKED
  (compatible = apple,t8015-gfx-diag; its self-re-arming work made
  .remove uncancellable — never re-enable without fixing that).
- drivers/soc/apple/pmp_t8015_v1.c — the PMP driver (the firmware load
  = request_firmware; the AKF remap; control=1 start).
- GPU-WIP/kb/A11-GPU-FINDINGS.md, probe/STATUS.md — the history.
- /tmp/opencode/bootNNN.log — the boot extracts (the old kmsg era);
  the new era = SSH dmesg (boot103-full-dmesg.log = the last full one).

## THE NEXT STEPS (concrete)

1. **Answer the PMP's messages** (the top lead): the crashlog's
   "Mailbox history" = {0x4, 0x8000000000000000} ×3 — the PMP's ep-0
   2-word AKF messages, unanswered. Decode type 4 in the firmware (the
   mgmt tbb @0x0100dde8) + fix the driver's rtkit recv for the 2-word
   protocol, then reply.
2. **The op executor**: grep the firmware for 0x01014330 (the op
   table); the walker's precondition = why op 1 never runs.
3. **The dock FIFO** (channel 3): the parked txn slot (0x010166b8),
   the PMP control block 0x232400000 (traps past 0x4c00).
4. If the mailbox wakes: the RTKit boot → HELLO → the G10P layout init
   (pvr_apple_layout.c) → Mesa G10P (GPU-WIP/kb/A11-GPU-G10P-ISA.md).

## THE HARD RULES (learned the hard way)

- NEVER read the Fender window from a module after the probe failed
  (the genpd powers the domain off; the reads = SError; #117's death).
- The powervr probe failure leaves the phone UP (SSH works) — the
  PMP too. All live-phone experiments happen over SSH, no boots.
- oracle*.ko sources = .orchard-out/apple-16k/output/gfxprobe/;
  build = the podman toolchain container (see probe/STATUS.md).
- The phone = root@172.16.42.1, password "alarm"; one boot per "go".

---

## 2026-11-16 addendum — D21 baseline now on v0.3.1; GFX still parked

D21 support was reconciled onto orchard **v0.3.1** (branch `d21-bringup-v031`,
head `b06c83f`). The reconciled kernel tree is the new stable baseline; the
old `OrchardLinux/trees/d21-touchgood` tree is retained only as the proven
reference. Commit `b06c83f` ports the **DT-only** GFX description from the old
tree: `ps_gfx` @ `0x803e0`, `ps_gfx_sgx` @ `0x804a0`, `ps_gfx_kf` @ `0x804a8`,
and `gpu@204000000` + mailbox. This is deliberately inert: v0.3.1 has no
driver matching `apple,t8015-gpu` — powervr binds only `apple,t8010-gpu` /
`apple,s8003-gpu`, and the old `apple-t8015-gfx` driver was parked behind
`apple,t8015-gfx-diag`. So the node/domains describe hardware for a future
deliberate bring-up; no RGX/Fender access occurs, and PMP probe code stays
out of `pmp_t8015_v1.c`.

**Hardware status this session (RAM boots, no GFX):**
- D21 touch-only payload on the new v0.3.1 kernel: touch init completes,
  "iPhone 8 Plus Touchscreen" input device, USB network up, no Wi-Fi,
  stable >7 min. omarchy-a v0.3.1 release RAM recovery also booted on D21.
- Two earlier resets to iOS were traced to a payload-init bug (write to a
  non-existent `/etc/modprobe.d` under `set -e` killed PID 1), NOT a kernel or
  GFX fault. With that fixed, both the old tree and the new v0.3.1 kernel
  boot and stay up. No GFX/T8015 gate experiment was run this session.

**Still open (unchanged):** the GFX-KF gate is PMP-owned; AP cannot assert
gates 124/148/149 on this iBoot/PMP firmware. No device-side gate experiments
without new PMP firmware, an iBoot hand-off leaving GFX on, or a side-band
control. See `GPU-WIP/probe/STATUS.md` for the full probe ledger.
