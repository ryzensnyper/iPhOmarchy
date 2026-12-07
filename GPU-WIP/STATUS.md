# A11 (G10P) GPU — where we are and what's next

*Updated 2026-12-07.* Read this first when resuming. How to run tests:
[RUNBOOK.md](RUNBOOK.md). ISA: [kb/A11-GPU-G10P-ISA.md](kb/A11-GPU-G10P-ISA.md)
(Addenda 13–20 = the device probes). Earlier snapshots are kept below as
history.

## Where we are (2026-12-07)

**Hardware OpenGL ES 3.2 and Honeykrisp Vulkan (Compute + Graphics) are running
on the live iPhone 8 Plus (D21).** Mesa changes live locally on
`OrchardLinux/mesa` branch `a11-g10p` (commit `b74c0fee`, not pushed) over
Phase 3 `powervr.ko` (`pr/t8015-gpu-render` @ `1b3ec232cfd6`) on kernel
`7.3.0-rc1-orchard-apple-16k`.

| area | state |
|---|---|
| OpenGL ES 3.2 (`gles-probe /dev/dri/renderD128 256 256`) | **5/5 PASS** pixel-perfect (clear, RGB triangle 20,808/65,536 px, `sampler2D` quad, alpha blend, depth test), 0 faults/hangs |
| Honeykrisp Vulkan Compute | **256/256 PASS** on SSBO read-modify-write (`data[i]=data[i]*3+7`, `bfeil`, `icmpsel`, `nr_gprs=24`, nested `if_icmp`) and `libagx_fill_uint4` (4,096 threads), 0 faults/hangs |
| Honeykrisp Vulkan Graphics (`vk-probe --gfx --no-copy`) | **PASS** pixel-perfect (5,202/16,384 RGB smooth triangle px, exact match to GLES 3.2), 0 faults/hangs |
| Key G10P compiler/backend fixes | `no_var` (`0x80000141`) before compute `stop`; full 32-bit `r0` exec-counter zeroing + RA reservation (`r0l`+`r0h`); G10P `device_store` (`u1=0, u4=5`); lazy FreeList/MList/WorkBO; `f->isp_oclqry_base = 0` (avoids G10P `regs64[6]` `va=0x1a00000000` fault) |

### Remaining follow-ups (next session)

1. **Vulkan Compute edge case (`vk-probe --comp`):** `if (i < 256) data[i] = data[i]*3 + 7` (where RA allocates `r8:r9` as the `device_load` base inside `if_icmp`) triggers `firmware event 1: 00000004 ... ffffffff` while moving the load before `if` (`r6:r7`) or removing the outer `if` (`r4:r5`) both pass 256/256.
2. **Vulkan `vkCmdCopyImageToBuffer` (`vk-probe --gfx`):** compute copy job crashes firmware (`RTKit: Unknown crashlog section: 43737461`) after render pass; isolate whether it is the copy compute shader (texture read in CDM) or sync chaining in `agx_device_pvr.c`.
3. **Orchard `gpu-probe` (`/usr/lib/orchard/gpu-probe /dev/dri/renderD128 /dev/dri/card0`):** initializes EGL on `Apple A11 (G10P 10)`, imports dmabuf renderbuffer (`GL_FRAMEBUFFER_COMPLETE`), draws with `GL_NO_ERROR`, but readback returns `0,0,0` (check dmabuf import stride/linear layout or sync).
4. **KMSRO on `/dev/dri/card0` (`simple-framebuffer`):** `gbm_create_device` failed in `/run/mesa/lib` (check `simpledrm` KMSRO driver symlink / `LIBGL_DRIVERS_PATH`).

## Where we are (2026-12-04)

**Compute works upstream.** OrchardLinux/linux#119 (driver) and
OrchardLinux/orchard#511 (firmware from each board's IPSW, device data,
kernel lock) are merged. Userspace compute jobs run through the stock
powervr uAPI with correct results on the D21.

| area | state |
|---|---|
| Firmware boot, power, runtime PM | works, merged (#119) |
| Firmware delivery | Orchard recipe from the IPSW, all six A11 boards (#511) |
| Compute jobs (powervr uAPI) | works, merged; results checked |
| More than 256 jobs | **fixed 12-04**: the event ring was never acknowledged; job 257 hung. linux#143 open (600 and 5000 jobs pass) |
| ISA | lengths and operand fields from Apple's encoder tables; 65.7 % of corpus units device-named (ALU, compare/select, exec mask, fp16, conversions, transcendentals); loads/stores/moves known |
| ISA not yet named | uniform moves, memory ops at other widths, texture/sample, interpolation, a1033 family |
| Geometry / fragment jobs | **not in the driver** (refused with -EOPNOTSUPP; the inherited A10-style writers were removed in the #119 merge) |
| Userspace (Mesa) | not started |
| Other A11 boards (D20, D201, D211, D22, D221) | compute not run yet (needs testers) |

## Plan to finish the bring-up

The goal is `gpu_desktop = working` on the A11: labwc rendering through the
GPU, as the A8/A9/A10 boards do (there via Mesa's PowerVR Vulkan driver and
Zink). The A11's shader core is not Rogue: it is Apple's own ISA, an earlier
relative of the one Mesa's Asahi compiler targets. So the A10's userspace
path cannot be reused for shaders.

### Phase 1: make compute solid (kernel; small; one boot per batch)

**Progress 2026-12-04:** 1.1 done (main 56c992e9 + #148 booted: 600 jobs,
fault test, phase13 all OK). 1.2 merged (linux#146; restart-race follow-up
linux#148 open). 1.3 done (idle restarts x10, perf state 2, two processes,
31 s s2idle + button wake with a context held: `device/gpu-phase13.sh`,
`device/gpu-suspend.sh`). 1.4: binding `apple,t8010-gpu.yaml` (both chips)
written and validated locally (branch dt-bindings-a10-a11-gpu, not pushed);
code sharing with t8010 (~150 duplicated lines: RTKit shmem ops, window,
boot/start/stop/idle/restore/kick) not started: it rewrites the A10 path,
which we cannot test.

1. Get linux#143 merged; boot a kernel built from `main` + #143 once and run
   the ring test (`device/gpu-ringwrap.sh 5000`) and the clean compute set
   (`device/gpu-clean.sh`).
2. MMU-fault reporting for T8015 (the RGX `+0x17040`/`+0x11108` registers
   and the firmware's fault record are known), so faults stop looking like
   timeouts. Needed before any render work.
3. Behaviour checks: two processes / two VMs at once, suspend and resume
   with the module loaded, the firmware's idle restarts, higher perf states
   (step up from `apple_perf_state=1` with temperature limits).
4. Upstream follow-ups from the #119 merge: the dt-binding for
   `apple,t8015-gpu` (and `apple,t8010-gpu`); sharing the window/Fender/
   RTKit boot code with `pvr_apple_t8010.c`.
5. Ask owners of the other five A11 boards to run the firmware and one
   compute job, and record it in their `device.toml`.

### Phase 2: render jobs in the kernel (the big kernel piece)

1. Read the G10P geometry (TA) and fragment (3D) commands from the AGXG10P
   kext and the firmware, as was done for compute: command type, the
   microsequence, the register blocks, PM / free-list setup, the
   retirement stamp. Start from the removed writers in the pre-merge
   series (`gpu/t8015-g10p-v3`) and the A10's working ones.
2. A DEBUG harness, as for compute: first a fragment-only job that clears
   a render target to one colour, then a geometry + fragment job drawing
   one triangle with hand-assembled shaders (`g10p_asm` + the Apple
   tables).
3. Define the job interface for userspace (what the powervr geometry and
   fragment job structures carry on G10P), written up like
   `docs/bring-up/gpu/a9-g5p.md` "The job interface for userspace".

### Phase 3: userspace (the biggest piece)

1. Finish the ISA parts a compiler needs: uniforms (harness fills them),
   memory ops at all widths, texture sample, varyings/interpolation.
2. A Mesa G10P compiler backend: NIR to G10P, most likely by adapting
   Mesa's Asahi (AGX) compiler, whose ISA is a later revision of this one,
   with the encodings from Apple's tables. First milestone: a NIR compute
   shader compiled by Mesa runs through the uAPI.
3. A Vulkan driver on the powervr uAPI for the A11 (fixed-function state,
   descriptors, render passes for G10P), then Zink for GL, then labwc:
   `gpu_desktop = working`.

Phase 3 is several times the work of Phases 1 and 2 together and is where
help from Mesa/Asahi people would matter most.

---

# History: status as of 2026-12-01

## Where we are

**Null compute jobs run reliably, and the GPU reads our compute dispatch
record; no shader has visibly run yet.**

| step | state |
|---|---|
| Fender power, RGX identity | works |
| GFX-KF (RTKit v12) firmware boot from RAM, init accepted | works |
| Driver probe (`powervr`, `apple,t8015-gpu`), runtime PM | works |
| Null compute job (terminate-only stream): queued, run, stamp, retired | works (2026-11-29) |
| Several jobs back to back; module reload, then another job | works (2026-11-30) |
| CDM kernel record, as AGXMetalA11 writes it, fetched by the GPU | **works (14e, 2026-12-01)** |
| ESL state program and LoadShader, kernel fetched | **works (14f, 2026-12-01)** |
| Kernel launched by the CDM | **works**: USC CDM SERV counts each kernel (2026-12-02) |
| Kernel store | **doesn't issue**: no write (14c, whole page scanned), no fault on an unmapped target (14g) |
| Fragment/geometry (render) jobs | not started |
| Mesa userspace | not started |

### Shader test results (debugfs `apple_g10p_shader`, modes a–g)

All with one thread, no buffers, the ESL program and kernel in a page mapped
at the G10P code base `0x1100000000`; stream at data `+0x400`.

| test | what it runs | result |
|---|---|---|
| 14a | record → ESL = `stop` | stamp, fault 0 |
| 14b | record → ESL = LoadShader + `stop`; kernel = `stop` | stamp, fault 0 |
| 14c | as 14b, kernel = `mov_imm` ×3 + `device_store i32` + `stop`, target `0x1100000800` | completes, **marker not written** |
| 14d | as 14c plus Apple's closing `00de 0000 0040` | completes, marker not written |
| 14e | as 14b, record word 1 → `0x1108000000` (unmapped) | **job hangs (-110, stamp 0)** ⇒ the CDM reads the record and fetches the ESL |
| 14f | as 14b, LoadShader → kernel at `0x1108000040` (unmapped) | **job hangs (-110, stamp 0)** ⇒ the USC decodes LoadShader and fetches the kernel (2026-12-01) |
| 14g | as 14c, store target `0x1108000000` (unmapped) | **completes, no fault** (2026-12-02) ⇒ the store doesn't issue |

A hang is the useful signal: the driver has no MMU-fault reporting on the A11
yet, so a fault shows up only as a timed-out job. `rmmod` still works after
such a hang ("GPU did not retire its jobs before removal").

### What we learned from AGXMetalA11 (iOS 16.7.16) — details in probe/G10P-CDM-RECORD.md

- **G10P compute has no PDS.** The CDM kernel record (8 words) is
  `{header, esl_addr|flags, grid×tg x/y/z, tg x/y/z}`; word 1 points at an
  **ESL state-load program**, which is USC code: buffer/uniform DMAs, then a
  64-bit **LoadShader** word that starts the kernel, then `stop` (`0x0108`).
- All USC/ESL addresses are 32-bit offsets inside the window at
  `0x1100000000`, the value the AGXG10P kext writes to `P+0x10/+0x18`.
- The stream ends with `0x80000000`, as the null job does.
- The A11's instructions are Mesa/AGX encodings (checked against Apple's
  G10P driver kernels): 32-bit `mov_imm` = `0x62 | bit 8`, `device_store` =
  opcode `0x45` with bit 26 clear (different from the AGX docs).

### Kernel series (local only, never pushed)

Branch **`gpu/t8015-g10p-v3`** in `~/orchard-wt/linux-g10p`: the v2 series
rebased on OrchardLinux/linux `main` `4e780b2384ee` (one conflict: upstream's
`apple_start` debugfs file next to our null-compute trigger, both kept).

```
fff42f5cc2fd DEBUG: … G10P kernel fetch and store tests 14f/14g
f8f8180401dc DEBUG: … G10P record fetch test 14e
d3f4b384158b DEBUG: … G10P store-marker shader tests 14c/14d
a8e6619b750f DEBUG: … debugfs G10P shader tests 14a/14b
2a7b56b218b9 drm/imagination: Give the G10P context state an idle word
a1c9e849e464 drm/imagination: Give each G10P engine one job slot
f6e475eddcf7 drm/imagination: Write G10P compute jobs as the AGXG10P kext does
06c1743771f0 drm/imagination: Give the A11 G10P queues their context lists
b52b461a29a1 drm/imagination: Give the A11 G10P firmware its TLB generations
8aa14278a758 drm/imagination: Use the G10P work-ring entry format
05da42269a13 DEBUG: drm/imagination: apple: debugfs null compute job
7a0ce5a797ff drm/imagination: Queue compute jobs on the A11 (T8015)
a84b8ccafab4 drm/imagination: Give the A11 (T8015) GPU an ID
550d2bed523c arm64: dts: apple: t8015: Add the GPU
989fef43114e drm/imagination: Boot the A11 (T8015) G10P GFX firmware
```

Why v3: the v2 base (`6e58c497`) predates upstream's BCM4357 changes
(`0e6a30d66e9a` OTP/calibration read, `d5aa4bf0bb6b` D3 sleep). With v2,
Wi-Fi failed on every test boot (`FW failed to initialize`); with v3 it
connects. `gpu/t8015-g10p-v2` (the tree tests 12–14d ran) is kept unchanged.
The DEBUG commits never go upstream.

### Known unknowns

- **Why the store-marker kernel writes nothing.** 14f and 14g split it: a
  hang in 14f means LoadShader is decoded and the kernel fetched; a hang in
  14g means the kernel runs and its store issues.
- **Record header and LoadShader fields we assumed:** header `3` (≤ 32
  temps), word 1 flag `4` (one 16-register chunk), LoadShader bits 36–37 = 0
  (from `state+0x348`, not decoded).
- **The real slot counts** (`GTPSlots/FRGSlots/CDMSlots`); one per engine
  works for one job at a time.
- **`ctx+0xc`**, left at 0.
- **Completion IRQ:** the driver polls the stamp; every job goes through a
  runtime-PM resume (`RTKit: Initializing`), and the job sequence restarts at
  1 after each firmware boot (by design).
- **MMU-fault reporting on the A11:** missing in the driver; the firmware's
  own fault registers (RGX `+0x17040`, `+0x11108`) and its fault record in
  X+0xf0 are now known and dumped after each shader test (2026-12-02).
- **SLC:** on the A8X, GPU writes without the page-table SLC-bypass bit were
  invisible to the host until an SLC flush. Our shader page has the Rogue
  bypass bit (PTE bit 3); its meaning on the A11 is unknown.

## Next session: start here

0. **Done 2026-12-02** (`orchard run --no-build --busy-cpu` from DFU worked;
   DEBUG `c70a79ba7dfa`, module `49be6671`): z all zero; 14b and 14c
   complete with CDM SERV = 1, DEBUG_STATUS = 1; 14g completes, SERV = 2, no
   MMU fault (+0x17040 = 0, +0x11108 = 0), firmware fault record zero, marker
   nowhere in the page. Fender control reads 0 on the A11 with the core up, so
   the dump's licence leaves that A9 condition out. The kernel runs; its
   store does nothing. 14h-14j (Apple's endings, `0141 8000`) change
   nothing; 14k (the address in more registers) and 14l (target in the
   data page, outside the code window) don't land either. The instructions
   decode right. Offline (probe/G10P-CDM-RECORD.md, last section): Apple's
   own one-thread store kernel (progress_marker_compute) is dispatched with
   grid 1x1x1 like ours, but Apple's streams carry the CDM barrier
   `0xc0000160` (invalidate+flush+fence) after the dispatch / before the end;
   ours had none. **14m** (store + barrier): completes, CDM takes the
   token, still no write. **14n (loop kernel) hangs: threads execute**;
   CDM DEBUG_STATUS counts ~2.55 M/s while it runs. The store path is the
   problem. The fault register has never shown anything, so writes may be
   refused by the PTE bits or VA region: **14o** swept 8 targets, none
   written. Suspect now: `0x62` isn't the A11's mov_imm (Apple uses a 4-byte
   `0x12` form): **14p/14q** ran, no write with either move. 14n may only
   show code runs, not active lanes: **14r** hung. **14u** (compare should
   fail) hung too; **14w** (jmp_exec_none) completed, so lanes are active and our
   if_icmp is suspect. **14x** (Apple's `52 00…` if, r0 = 1) hung too: only the
   branches act like G13's. Suspect the move/ALU encoding or register
   allocation (LoadShader temp count). Offline: the A11's 32-bit move is
   probably `0xd2` (AGXMetalA11's uniform DMA and Apple's constants), not
   `0x62`: **14B confirmed it** (first working register write); **14A**'s
   store with 0xd2 moves still writes nothing, nor with Apple's endings
   (**14C-14E**), but those `d2` moves were 16-bit. **14H/14I** (32/64-bit
   moves) and **14F/14G** (uniform-base store, ESL uniform load): all complete,
   no write. Repeated with `d2` moves: 14o sweep no write, **14J (unmapped)
   completes**. **14K** (load a non-zero word, check via if/loop) hangs even
   with Apple's load bits: data accesses fail both ways while fetches work.
   Suspect data-path translation/enable (context ID, +0x14020 buffer). Earlier
   plan: the store's encoding or what has to follow it —
   Apple's kernels end `00de 0000 0040`, **`0141 8000`**, `0108` (14d tried
   only the first); then a kernel without the store that changes something
   visible, to show the instructions before it run at all.
1. (was) **Run z, 14c and 14g with the new fault/USC dump** (DEBUG `4ed70a4f5560`,
   payload built 2026-12-02; see
   [probe/ORCHARD-LEADS-2026-12-02.md](probe/ORCHARD-LEADS-2026-12-02.md)).
   One fresh PongoOS boot: control null job, `z` (baseline dump), 14b, 14c,
   then **14g alone, last** (a hang leaves the GPU stuck until reboot;
   `rmmod` works). Boot with `orchard run --no-build --busy-cpu` from DFU
   (our kernel); PongoOS + pongoterm is the fallback. See RUNBOOK §5.
2. Depending on the result:
   - 14f does **not** hang → LoadShader isn't decoded as assumed: re-read
     `ProgramVariantESLState` (`0x209e18214..0x209e182c0`) and
     `setComputeImageBlockData`, and check how the ESL program's first word
     must look (the trivial Apple ESL may need the DMA/`0x58` words).
   - 14f hangs, 14g does **not** → the kernel starts but the store doesn't
     issue or isn't encoded right: compare against more Apple stores, try
     `wait` (`0x0038`) before `stop`, try a uniform-based address.
   - both hang → the store issues; then the write goes somewhere we don't
     read (address translation, cache): read back over a wider range.
3. Add MMU-fault reporting for T8015 (fault banks / firmware fault event), so
   faults stop looking like timeouts.
4. Later: squash for upstream (v3 minus DEBUG), completion IRQ, render jobs,
   Mesa.

Rough estimate: null job path done; a real compute shader about 50 % of the
way; a desktop 5–10 %.

## Other open items from the same sessions (not GPU)

- **Washed-out colours: fixed, PR open.** The loader framebuffer is
  `x2r10g10b10` in Apple's linear extended range, as on the iPhone XR; marking
  it `apple,extended-range-linear` makes simpledrm convert (Henrik's XR fix,
  8f0e5ec65811). In `t8015-8plus.dtsi`:
  [OrchardLinux/linux#39](https://github.com/OrchardLinux/linux/pull/39)
  (branch `pr/t8015-8plus-linear-fb` on the ryzensnyper fork); also carried on
  `gpu/t8015-g10p-v3` as `08d63bbdd713`, so test payloads have it. Tested on
  the D21 on 2026-12-01.
- **Fixed upstream (2026-12-02; the phone now runs the latest Omarchy A, updated
  with the new installer, so no workaround is needed):** the 0.4.2 desktop didn't start (reinstalled 2026-12-01; the
  user is still `tablet`): `/usr/libexec/arch-ipad-first-theme` runs
  `omafox setup`, and omafox 1.1.0 fails with "Omarchy Quattro (version 4) or
  newer is required"; under `set -e` the login session exits before labwc,
  and greetd shows `omarchy-session-failed`. RAM workaround per boot: copy the
  script to `/run/t` with the `if command -v omafox` block disabled,
  `mount --bind` it over the original, `rm /run/greetd.run`,
  `systemctl restart greetd`. To report to omarchy-a. A fresh install also
  has no saved Wi-Fi network.
- 0.4.2's login runs a GPU probe (Zink on powervr) when a powervr render node
  exists. Our G10P module creates none without firmware on disk, so it is
  safe now; keep GPU firmware off the disk until the driver can take that.

- **Lock screen looked black (Omarchy A 0.4.1):** the lock draws the
  wallpaper under a scrim of the theme background at 70 %, darkened further
  on dark themes, which leaves about a third of the wallpaper's brightness.
  Worked around on the D21 with `~/.config/omarchy/shell.toml`
  `[lock] scrim-alpha = 0.35` (user config, not package code). For omarchy-a:
  lighten the default; and `plugins/lock/Service.qml:986` assigns the
  undeclared `displaysBlank` in `woke()`, which throws on every wake and skips
  re-arming the idle-blank timer and resuming the fingerprint reader.
- 0.4.1 still calls `omarchy-greeter-theme-publish`, which isn't installed
  (harmless warning).
