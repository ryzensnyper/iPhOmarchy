# T8015 (A11 / iPhone 8 Plus) Tier 2 `s2idle` Power & D21 Parity Patches

Kernel patches tested live on iPhone 8 Plus (D21, `7.4.0-orchard-s2idle+`, `orchard_apple16k_defconfig`) alongside the Tier 1 userspace power tuning in `desktop/orchard-main/p3/`.

## Patch Series

1. **`0001-pci-apple-h9p-t8015-port-down-and-resume.patch`** (`drivers/pci/controller/pcie-apple-h9p.c`) — **MERGED:** [OrchardLinux/linux#750](https://github.com/OrchardLinux/linux/pull/750)
   - Adds `apple_t8015_port_down()` (disables port 3 IRQ, asserts `PERST#`, stops LTSSM, clears `T8015_RC_PORT_CTL3/0/1`, sets `PIPE_RESET` + `REFCLK` disable) and wires `.port_down`, `.resume_port`, `.recover_port`, and `.link_settle_ms = 100` into `apple_h9p_hw_t8015`.
   - Treats `-EBUSY` from `apple_dart_reload_configuration()` as non-fatal on resume (matching T8010).
2. **`0002-wifi-brcmfmac-halt-wlan-on-t8015-s2idle.patch`** (`drivers/net/wireless/broadcom/brcm80211/brcmfmac/pcie.c`) — **MERGED:** [OrchardLinux/linux#750](https://github.com/OrchardLinux/linux/pull/750)
   - Halts BCM4357 WLAN cleanly before `PERST#` asserts during `s2idle` on `apple,t8015`, and reloads firmware in the background on `complete`.
3. **`0003-usb-dwc2-power-off-unplugged-phy-in-s2idle.patch`** (`drivers/usb/dwc2/params.c`) — **MERGED:** [OrchardLinux/linux#751](https://github.com/OrchardLinux/linux/pull/751)
   - Adds `"apple,t8015"` to `dwc2_wake_on_unplug[]` so `p->s2idle_keep_session = false` for the A11 iPhones (T8015), where there is no USB role-switch driver yet and `ausb_phy_usb2_power_on()` (`drivers/phy/apple/ausb.c:262`) sets `AUSB_SIG_VBUSDET_FORCE_EN`, leaving an unplugged cable in `L2` with `GOTGCTL_BSESVLD=1`. Unplugged/charger sleeps take DWC2's normal disconnect and PHY power-off path and re-enumerate cleanly on replug, without affecting other Apple boards.
4. **`0004-asoc-cs42l75-gate-mclk-and-mclk2-during-suspend.patch`** (`sound/soc/codecs/cs42l75.c`) — **MERGED:** [OrchardLinux/linux#749](https://github.com/OrchardLinux/linux/pull/749)
   - Disables `mclk2` and `mclk` after asserting codec reset in `cs42l75_suspend()`, releasing the `900 MHz` `nco_ref` PLL and AOP `mclk2` during `s2idle`, and re-enables `mclk` before `cs42l75_start()` on resume.
5. **`0005-d21-haptics-home-button-and-fast-touch-wake.patch`** (`t8015-8.dtsi`, `aop-spuapp.c`, `apple-aop-button.c`, `apple_z2_d21.h`) — Taptic Engine **MERGED:** [OrchardLinux/linux#748](https://github.com/OrchardLinux/linux/pull/748)
   - Restores D21 Taptic Engine (`apple,arc-config`, TDM slot 14, and `"Haptics"` DAPM switch in `aop-spuapp.c`, merged in `#748`), plus local D21 paired Touch ID Boot ROM Home button (`force_fd` `0x27`/`0x26` with suspend/resume). Fast touch wake is now applied cleanly via [`apple-z2-d21.conf`](../../desktop/orchard-main/p3/apple-z2-d21.conf) (`d21_settle_ms=250`) on top of upstream [OrchardLinux/linux#691](https://github.com/OrchardLinux/linux/pull/691).
6. **`0006-cpufreq-apple-soc-preserve-resources-across-cpu-hotplug.patch`** (`drivers/cpufreq/apple-soc-cpufreq.c`) — **MERGED:** [OrchardLinux/linux#757](https://github.com/OrchardLinux/linux/pull/757)
   - Adds lightweight `.online()` and `.offline()` callbacks to `apple_soc_cpufreq_driver` (preserving `policy->driver_data`, `policy->freq_table`, MMIO mappings, and OPP tables across CPU hotplug) and fixes `->exit()` to remove OPPs on `policy->related_cpus` and clear `policy->driver_data`.
   - Eliminates the `cpufreq_cooling` `get_state_freq()` NULL dereference when offlining the entire A11 Monsoon P-cluster (`cpu4` + `cpu5`) during `s2idle`. Paired with [`a11-cpufreq-sleep`](../../desktop/orchard-main/p3/a11-cpufreq-sleep) (`pre`: drops `cpu0..5` to `453 MHz` and offlines `cpu5..1`).
7. **`0007-drm-imagination-t8015-allow-evicting-idle-gpu-bos.patch`** (`drivers/gpu/drm/imagination/pvr_apple_t8015.c`) — **MERGED:** [OrchardLinux/linux#821](https://github.com/OrchardLinux/linux/pull/821) (`a829d77cc1a4`) + two-scenes follow-up [OrchardLinux/linux#838](https://github.com/OrchardLinux/linux/pull/838)
   - Implements `pvr_apple_t8015_vm_evictable()` so the PowerVR shrinker can evict idle A11 GPU buffer objects to zram under memory pressure instead of permanently pinning `550–620 MiB` of `Unevictable` shmem until RAM/CMA exhaustion (and returns `PVR_APPLE_EVICT_NONE` on the bound VM when opt-in `g10p_joint=1 g10p_scenes=1` two-scenes mode is active).
   - Paired with [`90-a11-vm.conf`](../../desktop/orchard-main/p3/90-a11-vm.conf) (`vm.min_free_kbytes = 32768`, `vm.watermark_scale_factor = 200`) and [`50-a11-oomd.conf`](../../desktop/orchard-main/p3/50-a11-oomd.conf).
8. **`0008-drm-adbe-h10p-add-drm-panic-support.patch`** (`drivers/gpu/drm/adbe/adbe_h10p.c`) — **PR:** [OrchardLinux/linux#861](https://github.com/OrchardLinux/linux/pull/861)
   - Implements `get_scanout_buffer` and lockless `panic_flush` for `adbe_h10p` using the always-mapped WC boot framebuffer (`h10p->boot_va`, `DRM_FORMAT_XRGB2101010`), so kernel panics render on screen (`CONFIG_DRM_PANIC=y`, `CONFIG_DRM_PANIC_SCREEN="kmsg"`) even while `labwc` is displaying imported PowerVR PRIME buffers.
9. **`0009-wifi-brcmfmac-abort-msgbuf-dcmd-on-bus-down.patch`** (`drivers/net/wireless/broadcom/brcm80211/brcmfmac/{proto.h,core.c,msgbuf.c}`) — **PR:** [OrchardLinux/linux#863](https://github.com/OrchardLinux/linux/pull/863)
   - Wakes `msgbuf->ioctl_resp_wait` and returns `-EIO` immediately when `brcmf_bus_change_state()` transitions to `BRCMF_BUS_DOWN`, eliminating the `1.44 s` `wiphy_resume` `rtnl_lock` stall on T8015 `s2idle` wakes (`1,439,412 µs` → `5 µs`).
10. **`0010-input-apple-z2-d21-skip-masked-irq-blob-wait.patch`** (`drivers/input/touchscreen/apple_z2_d21.h`) — **PR:** [OrchardLinux/linux#864](https://github.com/OrchardLinux/linux/pull/864)
    - Skips the per-blob `20 ms` `boot_irq` timeout while `z2->upload_irq_masked` is set (mirroring upstream `64862c33a300` for J171a), cutting D21 firmware upload by `~530 ms` (`32–39 ms` → `10 ms` per blob, `36 ms` → `4.6 ms` per poke) with 0 SPI ACK errors.
11. **`0011-input-apple-z2-d21-mask-boot-irq-on-first-edge.patch`** (`drivers/input/touchscreen/apple_z2_d21.h`) — **PR:** [OrchardLinux/linux#866](https://github.com/OrchardLinux/linux/pull/866)
    - Masks D21's level-low `apple-z2-irq` immediately after signalling `boot_irq` while `!z2->booted` (re-arming in `apple_z2_d21_wait_firmware_irq()`), eliminating the `51,477`-IRQ RT spin that starved single-core `cpu0` for `950 ms` (`sched_rt_runtime_us`) on `s2idle` resume (`boot preamble → post-boot preamble` `956 ms` → `7.0 ms`, `CPU1..5` online `+1,143 ms` → `+239 ms`, Wi-Fi firmware `+1,603 ms` → `+582 ms`, touch ready `+2,240 ms` → `+1,222 ms`).

## Measured Unplugged Soak Results (D21, 81% Health / ~8.24 Wh Pack)

### Dec 31 Soak (with `OrchardLinux/linux#821` PowerVR BO Eviction + VM/oomd Headroom)
- **9h 01m uptime / 6h 57m unplugged (`12:47 → 19:44`):** `94% → 51%` across 3 clean `s2idle` cycles (`6h 43m` sleep + `~13 min` active use), **0** crashes, **0** spurious wakes, `786–798 ms` wake-to-lit.
- **Standby drain:** Cleanest pure sleep (`12:49 → 15:36`, `2h 47m 40s`) measured **`4.29%/h` (`~354 mW`, `~23.3 h` standby pace)**; whole-session pure `s2idle` avg **`~452 mW` (`~5.5%/h`, `~18–23 h` standby)**.
- **PowerVR BO eviction (`gem_evict`):** `scan=725`, **`evict=4830` (`285.9 MiB` evicted)**, **`restore=3019`**, `restore-fail=0`, `range_pin_fail=0`, `range_unpin_leak=0`, **`0` GPU MMU faults**, `MemAvailable=1.15 GiB`, `CmaFree=82.5 MiB`.

### Dec 30 Rebase (`OrchardLinux/linux` `main` `9f150f524ca2` + `#751` + `apple-aop-button`)
Includes upstream `#723` (drops 300 MHz voltage-trap OPP, lowest step now `453 MHz` @ `587 mV` + A11 EAS CPU energy model), `#691` (8 Plus touch calibration + lost taps), `#716` (24-bit mic), `#725` (D2422 PMIC RTC wakealarm), and all 5 of our merged PRs (`#748`, `#749`, `#750`, `#757`, `#758`), paired with `a11-cpufreq-sleep` (`453000`) and `apple-z2-d21.conf` (`d21_settle_ms=250`).

- **4h 15m mixed unplugged soak (`15:11 → 19:27`):** `100% → ~71.5%` (`~2.33 Wh` used across `3h 51m` sleep + `24.7 min` active screen-on use at `1.3–4.2 W`).
- **Reliability:** 9/9 clean `s2idle` sleeps (longest uninterrupted: `1h 20m 17s`), `0` crashes, `0` spurious wakes, `0` touch watchdog resets, **`763–791 ms`** wake-to-lit (down from `931–950 ms`), cool thermals (`27.3°C` battery / `39.3°C` SoC).
- **Pure `s2idle` standby drain:** **`~370–450 mW`** (`~4.5–5.5%/h`, **`~18–22 h`** pure standby / **`~14–15 h`** mixed light use) — down **~15–28%** from the earlier `#7` overnight `~517–532 mW` baseline (where forcing `300 MHz` trapped `cpu0` at its pre-sleep high voltage).

## A11 Deep-Sleep Hardware Notes (`AppleT8015PMGR`)
- **Why full S2R (`SLP_S2R`) is not viable under checkm8:** Powering down the AP wakes through immutable SecureROM (`0x100000000`) → signed iBoot, which reboots into iOS without re-applying checkm8.
- **PMGR SoC/DDR perf-state registers (`0x232068000` / `0x23206c000`):** Decoded from iOS 16.7.16 `AppleT8015PMGR::setPerfState`. A11 splits `soc-ps` (`0x232068000`: `0xc` high / `0xd` low) and `dcs-ps` (`0x23206c000`: `2` high / `3` boot mid / `4` low). Testing `apple-pmgr-misc` on `0x23206c000` showed that raising `dcs-ps` to `2` or writing `0x23206c000` without iOS's display/MCC handshaking (`_DISPFastGating` / `soc-tvm`) causes display corruption and memory-controller lockups, so `0x23206c000` is intentionally left at iBoot's stable default (`3`).
