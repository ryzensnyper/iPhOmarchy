# iPhOmarchy

**Linux on the iPhone 8 Plus** (`iPhone10,2`, D21AP, Apple A11 / T8015), built on
[OrchardLinux](https://github.com/OrchardLinux). The phone runs the
[Omarchy-A](https://github.com/OrchardLinux/omarchy-a) desktop from its own storage, next
to an intact iOS. Every working kernel and m1n1 change is in Orchard `main`; this repository holds
the D21 bring-up: the boot recipe, decoded hardware notes, the earlier patches and the
tooling behind them. Fixes go to Orchard as pull requests (kernel work to
[OrchardLinux/linux](https://github.com/OrchardLinux/linux), m1n1 work to
[OrchardLinux/m1n1](https://github.com/OrchardLinux/m1n1)).

> Device: iPhone 8 Plus (Global), `iPhone10,2`, iOS 16.7.16 (identifiers redacted).
> Boot (tethered): checkm8 → PongoOS → Orchard payload (RAM) → Omarchy-A on `nvme0n1p3`.
> iOS stays on `nvme0n1p1`.

## Hardware status

| Piece | State | Where |
|---|---|---|
| Boot: checkm8 → PongoOS → Orchard payload, Omarchy-A installed on `nvme0n1p3` | ✅ tethered; iOS intact | [desktop/orchard-main](desktop/orchard-main/) |
| Omarchy-A desktop (labwc, greetd, lock-screen PIN) | ✅ v0.3.6 | [desktop/orchard-main](desktop/orchard-main/) |
| CPUs, EAS energy model, NVMe, RTC wakealarm, watchdog, reboot | ✅ `453 MHz` lowest-voltage OPP + A11 EAS energy model ([OrchardLinux/linux#723](https://github.com/OrchardLinux/linux/pull/723)), PMIC RTC alarm ([OrchardLinux/linux#725](https://github.com/OrchardLinux/linux/pull/725)) | Orchard `main` |
| USB networking and SSH | ✅ | Orchard `main` |
| Display (`apple-adbe-h10p` 1080×1920), ALS & auto-brightness | ✅ hardware-accelerated KMS + GPU composition; calibrated `CT709` ALS ([OrchardLinux/orchard#1062](https://github.com/OrchardLinux/orchard/pull/1062)) + iOS 8 Plus curve ([OrchardLinux/omarchy-a#590](https://github.com/OrchardLinux/omarchy-a/pull/590)) | Orchard `main` |
| GPU (Apple G10P / PowerVR) | ✅ Vulkan + Mesa GLES 3.2 working on desktop; PRIME mmap fix ([OrchardLinux/linux#625](https://github.com/OrchardLinux/linux/pull/625)) + idle BO eviction shrinker ([OrchardLinux/linux#821](https://github.com/OrchardLinux/linux/pull/821)) | [GPU-WIP/](GPU-WIP/), [patches/t8015-s2idle-power/](patches/t8015-s2idle-power/) |
| Video decode (VXD H.264) | ✅ working with firmware recipe ([OrchardLinux/linux#657](https://github.com/OrchardLinux/linux/pull/657), [OrchardLinux/orchard#1066](https://github.com/OrchardLinux/orchard/pull/1066)) | Orchard PRs |
| Touch: multitouch with pressure and palm rejection, shared `apple_z2` driver | ✅ in Orchard `main` ([OrchardLinux/linux#691](https://github.com/OrchardLinux/linux/pull/691)); `d21_settle_ms=250` fast wake + dark-screen touch grab fix | [docs/touch-bringup.md](docs/touch-bringup.md), [desktop/orchard-main/p3/](desktop/orchard-main/p3/) |
| Power button & Home button + Taptic Engine | ✅ Home press/double-press task switcher + direct `evdev` `xr-taptic-engine` haptics ([OrchardLinux/linux#748](https://github.com/OrchardLinux/linux/pull/748)) | Orchard `main`, [desktop/orchard-main/p3/](desktop/orchard-main/p3/) |
| Wi-Fi (BCM4357 over PCIe) | ✅ | Orchard `main` ([#251](https://github.com/OrchardLinux/orchard/pull/251), [#252](https://github.com/OrchardLinux/orchard/pull/252)) |
| Suspend/resume (`s2idle`) & thermals | ✅ `~370–450 mW` pure `s2idle` (`~18–22 h` standby, `763–791 ms` wake-to-lit) with `453 MHz` sleep floor + `cpu1–5` offline ([OrchardLinux/linux#749](https://github.com/OrchardLinux/linux/pull/749), [#750](https://github.com/OrchardLinux/linux/pull/750), [#757](https://github.com/OrchardLinux/linux/pull/757)); 70°C thermal guard ([#673](https://github.com/OrchardLinux/linux/pull/673)) | [desktop/orchard-main/p3/](desktop/orchard-main/p3/), [patches/t8015-s2idle-power/](patches/t8015-s2idle-power/) |
| Always-On Processor (AOP) | ✅ firmware (from the IPSW, through the recipe) boots and serves the motion sensors and compass | Orchard `main` ([#260](https://github.com/OrchardLinux/orchard/pull/260), [#254](https://github.com/OrchardLinux/orchard/pull/254)) |
| Touch ID sensor | ⚠️ switched off at boot; fingerprint auth parked (needs Secure Enclave) | Orchard `main` ([#257](https://github.com/OrchardLinux/orchard/pull/257)) |
| Battery and charger (level, status, voltage, temperature, health, cycle count) | ✅ `macsmc-power`; byte-swap fixed in [#259](https://github.com/OrchardLinux/orchard/pull/259) | Orchard `main` |
| Volume buttons and ring/silent switch | ✅ `KEY_VOLUMEUP`/`KEY_VOLUMEDOWN`; the ring switch reports `KEY_MUTE` | Orchard `main` |
| Motion sensors (accelerometer, gyro, barometer) | ✅ factory calibration and mount matrices; desktop & task switcher rotate cleanly | Orchard `main` ([#260](https://github.com/OrchardLinux/orchard/pull/260)), [patches/desktop-polish/](patches/desktop-polish/) |
| Compass (magnetometer) | ✅ reads the field in µT on the device's axes, with the factory calibration from the ADT; no heading on the desktop yet (iio-sensor-proxy only takes HID compasses) | Orchard `main` ([#261](https://github.com/OrchardLinux/orchard/pull/261)) |
| Bluetooth (BCM4357, UART) | ✅ pairing & controllers working | Orchard `main` |
| Audio (speakers, 24-bit mic) & voice control | ✅ speakers & 24-bit mic ([OrchardLinux/linux#716](https://github.com/OrchardLinux/linux/pull/716)); Omaracle + Makase fast-path (~2–140 ms) | [desktop/orchard-main/p3/omaracle-makase/](desktop/orchard-main/p3/omaracle-makase/) |
| On-screen keyboard (autocomplete + adaptive emoji) | ✅ opt-in toggles in Settings → Keyboard + Wayland IME UTF-8 emoji fix | [OrchardLinux/omarchy-a#592](https://github.com/OrchardLinux/omarchy-a/pull/592) |
| Cellular (Qualcomm MDM9655 / Mav17 over PCIe + MHI) | ⚠️ PCIe/MHI boot, 12-image Sahara load, 4G LTE attach, ASPM quirk & `rmnet0` IPv4 data working (`28–44 ms` ping, `1.03 MiB` HTTPS); persistent data needs iOS `BSP 0xB00D` activation ticket | [patches/d21-cellular-mav17/](patches/d21-cellular-mav17/) |
| Cameras, NFC | ❌ not started | |

### Touch ID and the Home button

The iPhone 8 Plus Home button is solid-state. The AOP firmware runs its click logic, but only
reports clicks once the Touch ID sensor (Apple calls it Mesa) reports a finished reset.

- The sensor sits on its own SPI bus (spi3) and only answers in **SPI mode 2**. In its boot
  ROM it reports ID `0x3352`.
- Even after iOS's exact power-on reset, the AOP never sees that "reset complete". Most
  likely the sensor first has to run its firmware patch. On iOS that patch comes from the
  **Secure Enclave**, after a session with the sensor is set up. It isn't in the root
  filesystem, and the Secure Enclave firmware is encrypted.

So the Home button most likely needs the Secure Enclave running under Linux, and is parked. In the
meantime, PR #257 switches the sensor off at boot, so it no longer draws power while Linux
runs.

## Repository layout

- [`desktop/orchard-main/`](desktop/orchard-main/): the boot recipe. A RAM payload built
  with `orchard build` hands over to Omarchy-A on `nvme0n1p3`. Also how to install a new
  Omarchy-A release into `p3`, and the suspend/resume changes for the installed system
  (`p3/`).
- [`patches/`](patches/): kernel and desktop patches.
  - [`desktop-polish/`](patches/desktop-polish/): current D21 desktop/compositor/power/thermal
    patches (`labwc` overview orientation & lock-screen minimize fixes, `omarchy-powerd`
    dark-screen touch grab, A11 70°C thermal trips).
  - [`d21-wifi-suspend-aop/`](patches/d21-wifi-suspend-aop/): the bring-up notes and
    patches for DART, Wi-Fi, background touch resume and the AOP. All of it is in Orchard
    `main` now; kept for reference.
  - [`d21-touch-fixes/`](patches/d21-touch-fixes/), [`d21-import-shared/`](patches/d21-import-shared/):
    the touch work that went into Orchard's shared driver.
  - `0001`–`0045`, [`orchard-ref/`](patches/orchard-ref/), `REBUILD-VERMAGIC.md`: the
    earlier Hoolock-based touch bring-up, kept for reference.
- [`docs/`](docs/): dual-boot guide, hardware map, touch bring-up, roadmap.
- [`hardware/`](hardware/): decoded Apple Device Tree extracts for the D21.
- [`tools/`](tools/), [`scripts/`](scripts/): firmware and container tooling, device-side
  helpers.
- [`diamond/`](diamond/): the earlier DIAMOND touch build (Hoolock kernel), superseded by
  the shared driver in Orchard `main`.
- [`GPU-WIP/`](GPU-WIP/): GPU research notes.

## Use

1. Boot the phone into PongoOS with checkm8. `palera1n -p` pwns reliably here; see
   [docs/dual-boot.md](docs/dual-boot.md). Those are older notes from when Linux lived on
   `nvme0n1p2`; the pwn steps still apply.
2. Build the payload from a plain checkout of Orchard `main` (no local patches are needed
   any more) and boot it: [desktop/orchard-main/README.md](desktop/orchard-main/README.md).
3. Firmware comes from your own device and IPSW and is never in this repository:
   - the touch container, built from the device's own `mtprops` and ADT calibration with
     [`tools/`](tools/);
   - the Wi-Fi firmware and NVRAM;
   - the AOP firmware.

**No Apple firmware, per-device calibration, ECIDs or other device identifiers are committed
here.** Device-specific inputs are prepared on your own host from your own device.

## Related projects

- [OrchardLinux](https://github.com/OrchardLinux): the kernel, build tooling and Omarchy-A
  this runs on; D21 fixes go there as pull requests
- [Hoolock Linux](https://github.com/HoolockLinux/linux): the A7–A11 kernel Orchard builds on
- [Pauli1Go/HoolockLinux](https://github.com/Pauli1Go/HoolockLinux): the A10 (iPhone 7
  Plus / D111) bring-up the early touch work started from
- [m1n1](https://github.com/AsahiLinux/m1n1), [pongoOS](https://github.com/checkra1n/pongoOS),
  [palera1n](https://github.com/palera1n/palera1n): the boot chain

## License

See per-file SPDX identifiers and upstream licenses. This repository's own content is
GPL-2.0-only where derived from kernel work, MIT otherwise.
