# A11 (G10P) GPU — where we are and what's next

*Updated 2026-11-30.* For how to run the tests, see [RUNBOOK.md](RUNBOOK.md). The detailed
firmware and kext evidence is in
[probe/PMP-PROTOCOL-RECONCILED.md](probe/PMP-PROTOCOL-RECONCILED.md).

## Where we are

**Null compute jobs run reliably on the A11 GPU under Linux.** The first one
completed on 2026-11-29 (job 11). On 2026-11-30, with the clean series and on a
fresh Omarchy A 0.4.1 install, these all passed:

```
null compute job 1: 0, stamp 1, fault 0     (test 12: single job)
null compute job 1: 0, stamp 1, fault 0     (test 13: three in a row)
null compute job 2: 0, stamp 2, fault 0
null compute job 3: 0, stamp 3, fault 0
null compute job 1: 0, stamp 1, fault 0     (test 13: after rmmod + insmod)
compute submitted 1 done 1 pending 0
```

- **Firmware crash, oops, MMU fault:** none.
- **Unload:** every `rmmod` was clean.
- **Battery:** 31.1–31.3 °C throughout.
- **Watchdog:** armed for every load and never fired.
- **Ring-12 power request:** not needed. The WIP commit was dropped and the
  ring-12 area stays all zero.

| step | state |
|---|---|
| Fender power, RGX identity | works |
| GFX-KF (RTKit v12) firmware boot from RAM, init accepted | works |
| Driver probe (`powervr`, `apple,t8015-gpu`), runtime PM | works |
| Compute job queued from the host ring into the scheduler pool | works |
| Firmware powers the GPU and runs the microsequence (start → wait → finalize → end) | works |
| Stamp written, job retired, context dropped from the queue | works |
| Several jobs back to back; module reload, then another job | **works (new)** |
| A real shader (PDS/USC) writing memory | not started |
| Fragment/geometry (render) jobs | not started |
| Mesa userspace | not started |

### What got the null job through (values the iOS kext uses)

1. **Each engine had zero job slots, so the GPU was never powered.** The
   firmware copies `P+0x1600/+0x1604/+0x1608` into its engine table
   (fw `0x197c0`, `0xcc80`), and the power-on loop (fw `0x3a80`) only serves
   slots in that mask. The AGXG10P kext writes `(1 << n) - 1` there, where n
   is its GTP, FRG and CDM slot count. We use one slot per engine, as the A10
   does.
2. **The context state's idle pointer was null.** When a job retires,
   fw `0x65f6` walks the queue's context list and reads `*[ctx+0]`. The kext
   sets `+0` to a per-context word, `+4` to a context number and `+8` to 0.

### Kernel series (local branch `gpu/t8015-g10p-v2`, not pushed)

```
06810b8821fe drm/imagination: Give the G10P context state an idle word
022ea709d9fa drm/imagination: Give each G10P engine one job slot
d695e5e6b56f drm/imagination: Write G10P compute jobs as the AGXG10P kext does
60d698e5a898 drm/imagination: Give the A11 G10P queues their context lists
de821bf0665a drm/imagination: Give the A11 G10P firmware its TLB generations
2d00a8de3d83 drm/imagination: Use the G10P work-ring entry format
90ef92156ee4 DEBUG: drm/imagination: apple: debugfs null compute job
6e6d617ae9cd drm/imagination: Queue compute jobs on the A11 (T8015)
035ab29bb167 drm/imagination: Give the A11 (T8015) GPU an ID
4d3180815bbd arm64: dts: apple: t8015: Add the GPU
f2374c12a556 drm/imagination: Boot the A11 (T8015) G10P GFX firmware
```

This is the tested tree: test 12 and 13 ran this code. The base is
OrchardLinux/linux `6e58c497fa30`. Upstream `main` has moved since then: it
now has A8 compute and render, A7 boot, and the A10 settle-time change. The
only commit left that can't go upstream as it is: the DEBUG debugfs trigger.

### Known unknowns

- **The real slot counts.** The kext reads them from its accelerator object
  (`+0x38c/+0x390/+0x394`, printed as `GTPSlots/FRGSlots/CDMSlots`); `+0x378`
  to `+0x384` are TEs, VCEs, GPs and IPF pipes. No code in the AGXG10P kext
  stores to those fields directly, and they aren't in its IOKit personality
  or the ADT, so they are filled some indirect way. One slot per engine works
  for one job at a time; more slots would only matter for jobs running
  concurrently.
- **`ctx+0xc`.** The kext fills it from config (`min(cfg[+0x1900]|[+0x54c],
  cfg[+0x1908])`). We leave it at 0, which marks the context done at once.
- **Completion IRQ.** The driver still waits on the stamp; each job also goes
  through a runtime-PM resume (`RTKit: Initializing` before every job).

## Path forward

In order:

1. **Squash and send upstream.** Rebase `gpu/t8015-g10p-v2` on current
   OrchardLinux/linux `main` (the shared 8 Plus/8 dtsi and a D211 entry), keep
   the debugfs trigger out of the PR, then open a PR through the ryzensnyper
   fork, when asked.
2. **Run a real compute shader.** Start from the A10's first working dispatch
   (OrchardLinux/gpu `a10/COMPUTE.md`, run 66): Apple's CDM record, PDS
   program and an empty USC kernel. Point the stream at it and expect a
   completion with no fault. Then try a store-marker kernel that writes a known
   value to memory. The A11 ISA framing (6-byte quantum) and field layout in
   `kb/` are the encoding reference.
3. **Wire job completion to the firmware's IRQ and event ring,** instead of
   polling the stamp, and keep the GPU powered between close jobs.
4. **Fragment and geometry jobs, then Mesa** (`src/imagination` with a G10P
   variant), and only after that a desktop.

Rough estimate: the null job path is done and solid; a real compute shader is
about 35–45 % of the way; a desktop is about 5–10 %.
