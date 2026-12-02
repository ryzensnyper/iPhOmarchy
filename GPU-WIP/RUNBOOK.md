# A11 (G10P) GPU — test runbook

How the GPU tests on the iPhone 8 Plus (D21, T8015) are set up and run: the
null compute job (passing since 2026-11-29) and the shader tests 14a–14g.
For the current state and next steps, see [STATUS.md](STATUS.md).

## 1. What you need

| item | where it comes from | in git? |
|---|---|---|
| Kernel tree with the G10P driver | branch `gpu/t8015-g10p-v3` of a local OrchardLinux/linux worktree (`~/orchard-wt/linux-g10p`) (driver: `drivers/gpu/drm/imagination/pvr_apple_t8015.c`, `pvr_apple_g10p_layout.c`) | not pushed yet |
| Orchard build tool | a plain checkout of OrchardLinux/orchard `main` | — |
| GFX firmware `apple/gfx-t8015.bin` | extracted from the iOS 16.7.x `iPhone10,2` kernelcache (`AGXFirmwareKextG10PRTBuddy` image, sha256 `bd7b98e2…`), see `tools/kc_fwscan.py` | **never**: it goes onto the phone in RAM only |
| Phone-side scripts | [`device/`](device/) | yes |
| SSH to the phone | the Orchard RAM-boot key, USB network `172.16.42.1` | key is private |
| Boot sender | `pongoterm` from a checkm8 kit (`linux-kit/pongoterm`) | — |
| Installed system | Omarchy A on `nvme0n1p3` (tested with 0.4.1); the test payload boots our kernel in RAM, then switches to it | — |

## 2. Build

```sh
cd <orchard checkout>
./bin/orchard build <omarchy-iphone>/d21-desktop-main --device d21 \
  --kernel <linux worktree on gpu/t8015-g10p-v3> --pongo <Pongo.bin>
```

The module lands at
`<linux worktree>/.orchard-out/apple-16k/output/drivers/gpu/drm/imagination/powervr.ko`.
Check `modinfo -F vermagic powervr.ko` = `7.3.0-rc1-orchard-apple-16k`, the
same as the booted kernel. You only need a new boot when the kernel itself
changes. Driver-only changes are tested by reloading the module.

Build only through `orchard build` (orchard's AGENTS.md): no `make` by hand in
the kernel tree, not even for a quick compile check.

## 3. Boot (only when the kernel changes)

1. Put the phone in PongoOS yourself (USB `05ac:4141`).
2. Send the built payload into PongoOS and boot it:

   ```sh
   cd <checkm8 kit>
   printf '/send <omarchy-iphone>/d21-desktop-main/out/apple-16k/linux.bin\nbootm\n' \
     | timeout 120 ./linux-kit/pongoterm
   ```

   `Uploaded … bytes` then `LIBUSB_ERROR_NO_DEVICE` is normal: PongoOS
   leaves USB as Linux starts. (Don't use `orchard run` here: it starts from
   DFU mode through an exploit, which is much less reliable on this setup.)
3. The payload's init mounts the installed root, then puts two things on
   RAM-only tmpfs mounts so nothing is written to the install: our kernel's
   module tree (`/usr/lib/modules/<release>`) and the RAM-boot key as root's
   `/root/.ssh/authorized_keys` (a fresh Omarchy A install has no root key and
   its `sudo` asks for a password). `/run/d21-desktop.log` shows each step.
4. Wait until systemd is up, then about 60 s more: the first SSH answer can
   come from the busybox initramfs, and the network restarts around 40–45 s
   of uptime, which drops an open SSH session, then copy over the scripts and the firmware (RAM only). The phone has no
   scp/sftp, so pipe files over ssh:

```sh
O=(-i <key> -o IdentitiesOnly=yes -o ConnectTimeout=5 \
   -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null)
P=root@172.16.42.1
ssh $O $P 'mkdir -p /run/t /run/gfxfw/apple'
for f in device/*; do ssh $O $P "cat > /run/t/${f##*/}" < $f; done
ssh $O $P 'cat > /run/gfxfw/apple/gfx-t8015.bin' < gfx-t8015.bin
```

## 4. One test run (always this sequence)

Always bound every command with `timeout`. If the phone doesn't answer, it is
usually asleep: wake it, then retry.

```sh
# 0. stop the phone from sleeping during the test
ssh $O $P '/bin/systemctl mask --runtime sleep.target suspend.target'
# 1. temperature before (battery, 0.1 °C)
ssh $O $P 'sh /run/t/gpu-temp.sh'
# 2. push the module and check its hash
ssh $O $P 'cat > /run/powervr.ko' < powervr.ko
ssh $O $P 'sha256sum /run/powervr.ko'
# 3. arm the SoC watchdog: a hang resets the phone within 30 s
#    (Omarchy A 0.4.1 has no nohup: use plain setsid, and check it runs)
ssh $O $P 'rm -f /run/wdt.stop; setsid python3 /run/t/wdt.py arm 30 \
           > /run/t/wdt.log 2>&1 < /dev/null & sleep 4; cat /run/t/wdt.log; \
           pgrep -af wdt.py'
# 4. load at the lowest perf state (this first removes the powervr the
#    installed system autoloaded at boot), run ONE null job, dump the heap
ssh $O $P 'sh /run/t/gpu-load-ko.sh; sh /run/t/gpu-null-compute.sh; \
           python3 /run/t/gpu-heapstate.py'
# 5. unload (powers the GPU off), disarm the watchdog, temperature after
ssh $O $P 'timeout 30 rmmod powervr; touch /run/wdt.stop; sleep 7; \
           tail -1 /run/t/wdt.log; sh /run/t/gpu-temp.sh'
# 6. let the phone sleep again
ssh $O $P '/bin/systemctl unmask --runtime sleep.target suspend.target'
```

**Repeat and reload test** (once the single job passes): with the watchdog
armed, run `gpu-null-compute.sh` several times in a row and stop at the first
result that isn't `0, stamp N, fault 0`. Then `rmmod powervr`, run
`gpu-load-ko.sh` again, and run one more job: its count and stamp restart at 1.

**Shader tests** (`device/gpu-shader14.sh <mode>`, debugfs
`apple_g10p_shader`, modes a–g, see STATUS.md): after a passing control null
job, run each mode once. Modes **e, f and g point at unmapped memory on
purpose and hang the GPU**: run only one of them per boot, last, then `rmmod`
(it works after a hang) and reboot for the next one. Modes c, d and g print
the kernel bytes and the target word: `target 0xc0ffee14` means the shader
stored its marker, and `marker at page +0x…` that it landed elsewhere in the
page. Every mode then prints three `g10p dump` lines (fault record, fault
registers, USC status); mode `z` prints only those, for a baseline. See
probe/ORCHARD-LEADS-2026-12-02.md for what each field means.

**Recovering a hung GPU without a reboot (2026-12-03, not yet tried on the
device).** Every `insmod` boots the firmware through a PMGR reset of the GFX
power domain, and `rmmod` works after a hang, so a reload should give a clean
GPU. `device/gpu-recover.sh` does it and proves it: `rmmod`, `insmod`, a null
job (`0, stamp 1, fault 0`), mode `z` (MMU fault register 0), then the
known-good 14L6. It prints `RECOVERED` only if all pass; otherwise reboot.
`gpu-shader-seq.sh -r` uses it after a hang and goes on (at most 2 per run).
First time: run without `-r`, then `gpu-recover.sh` by hand and read every
step; use `-r` only once a manual recovery has passed.

### Reading the result

| output | meaning |
|---|---|
| `null compute job N: 0, stamp N, fault 0` and `done N` | **pass**: the firmware ran job N and wrote its stamp |
| `insmod: … File exists` | an older powervr is still loaded; `gpu-load-ko.sh` removes it first |
| `-110, stamp 0` | timeout: the job was never run, or never finished. For shader modes e/f/g this is the expected sign that the GPU touched the unmapped address (no MMU-fault reporting on the A11 yet) |
| `g10p shader c: … target 0x00000000` | the job completed but the kernel's store didn't land |
| `GPU did not retire its jobs before removal` | `rmmod` after a hung job: expected, the unload still completes |
| `RTKit: co-processor has crashed` + crashlog | firmware panic. The PC is in `r15` of the exception dump; look it up in the firmware disassembly |
| `stamp` line of `gpu-heapstate.py` | `+0 = 1` means the end of the microsequence ran |
| `pool +0` | scheduling-pool entry state: 1 = queued, 3 = finished |

## 5. Safety rules (after a red-screen scare on 2026-11-29)

- Load powervr with `apple_perf_state=1`, the lowest power state.
- Arm the watchdog before every load.
- Check the battery temperature before and after (25–31 °C so far).
- Run one job per test, then `rmmod`. Repeat runs only once a single job
  passes, and stop at the first failure.
- Stop at the first oddity and don't retry blind.
- Never fake GPU power state or firmware fields from the host.
- `brcmf_fw_crashed` early in boot is the Wi-Fi firmware, not the GPU (it
  happened on every boot of the old v2 kernel base; v3 fixes it).
- If a hung test leaves a red screen, reboot. It took two reboots to get back
  to normal iOS.
- Firmware, kernelcache bytes, `.ko` files and device-specific data never go
  into git.
