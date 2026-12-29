# T8015 (A11 / iPhone 8 Plus) Tier 2 `s2idle` Power & D21 Parity Patches

Kernel patches tested live on iPhone 8 Plus (D21, `7.4.0-orchard-s2idle+`, `orchard_apple16k_defconfig`) alongside the Tier 1 userspace power tuning in `desktop/orchard-main/p3/`.

## Patch Series

1. **`0001-pci-apple-h9p-t8015-port-down-and-resume.patch`** (`drivers/pci/controller/pcie-apple-h9p.c`) — Open PR: [OrchardLinux/linux#750](https://github.com/OrchardLinux/linux/pull/750)
   - Adds `apple_t8015_port_down()` (disables port 3 IRQ, asserts `PERST#`, stops LTSSM, clears `T8015_RC_PORT_CTL3/0/1`, sets `PIPE_RESET` + `REFCLK` disable) and wires `.port_down`, `.resume_port`, `.recover_port`, and `.link_settle_ms = 100` into `apple_h9p_hw_t8015`.
   - Treats `-EBUSY` from `apple_dart_reload_configuration()` as non-fatal on resume (matching T8010).
2. **`0002-wifi-brcmfmac-halt-wlan-on-t8015-s2idle.patch`** (`drivers/net/wireless/broadcom/brcm80211/brcmfmac/pcie.c`) — Open PR: [OrchardLinux/linux#750](https://github.com/OrchardLinux/linux/pull/750)
   - Halts BCM4357 WLAN cleanly before `PERST#` asserts during `s2idle` on `apple,t8015`, and reloads firmware in the background on `complete`.
3. **`0003-usb-dwc2-power-off-unplugged-phy-in-s2idle.patch`** (`drivers/usb/dwc2/platform.c`) — Open PR: [OrchardLinux/linux#751](https://github.com/OrchardLinux/linux/pull/751)
   - Requires valid VBUS (`GOTGCTL_BSESVLD`) and, on platforms without a role switch (`!dwc2->role_sw`, where `BSESVLD` is forced high in software), requires an active host (`DWC2_L0`) to retain the USB session over `s2idle`. Unplugged/charger sleeps power off the USB PHY cleanly and re-enumerate on replug.
4. **`0004-asoc-cs42l75-gate-mclk-and-mclk2-during-suspend.patch`** (`sound/soc/codecs/cs42l75.c`) — Open PR: [OrchardLinux/linux#749](https://github.com/OrchardLinux/linux/pull/749)
   - Disables `mclk2` and `mclk` after asserting codec reset in `cs42l75_suspend()`, releasing the `900 MHz` `nco_ref` PLL and AOP `mclk2` during `s2idle`, and re-enables `mclk` before `cs42l75_start()` on resume.
5. **`0005-d21-haptics-home-button-and-fast-touch-wake.patch`** (`t8015-8.dtsi`, `aop-spuapp.c`, `apple-aop-button.c`, `apple_z2_d21.h`) — Taptic Engine PR: [OrchardLinux/linux#748](https://github.com/OrchardLinux/linux/pull/748)
   - Restores D21 Taptic Engine (`apple,arc-config`, TDM slot 14, and `"Haptics"` DAPM switch in `aop-spuapp.c`, submitted upstream in `#748`), plus local D21 paired Touch ID Boot ROM Home button (`force_fd` `0x27`/`0x26` with suspend/resume) and fast D21 touch wake (`d21_settle_ms=250`, `d21_blob_wait_ms=2`).
6. **`0006-cpufreq-apple-soc-preserve-resources-across-cpu-hotplug.patch`** (`drivers/cpufreq/apple-soc-cpufreq.c`) — Open PR: [OrchardLinux/linux#757](https://github.com/OrchardLinux/linux/pull/757)
   - Adds lightweight `.online()` and `.offline()` callbacks to `apple_soc_cpufreq_driver` (preserving `policy->driver_data`, `policy->freq_table`, MMIO mappings, and OPP tables across CPU hotplug) and fixes `->exit()` to remove OPPs on `policy->related_cpus` and clear `policy->driver_data`.
   - Eliminates the `cpufreq_cooling` `get_state_freq()` NULL dereference when offlining the entire A11 Monsoon P-cluster (`cpu4` + `cpu5`) during `s2idle`. Paired with the updated [`a11-cpufreq-sleep`](../../desktop/orchard-main/p3/a11-cpufreq-sleep) hook (`pre`: offlines `cpu1..5`, leaving only `cpu0` at 300 MHz; verified live through full `s2idle` suspend/resume + thermal cooling state toggles).

## Measured 3-Hour Unplugged Soak Results (D21, 81% Health / 8.24 Wh Pack)

- **Reliability:** 5/5 clean `s2idle` sleeps (`0` failures, `0` spurious wakes, `925–981 ms` wake-to-lit, clean Wi-Fi/USB/audio/haptics recovery).
- **Standby drain:** Dropped from **`~537 mW` (`6.5%/h`, `~15.4 h` standby)** baseline down to **`~420–456 mW` (`5.1–5.5%/h`, `~18–20 h` standby)** — saving `~80–115 mW` (`15–22%`).
