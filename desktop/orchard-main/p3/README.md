# D21 Installed-System Tweaks (`nvme0n1p3`)

Device-side scripts, systemd hooks, and UI/voice configs currently running on the iPhone 8 Plus (D21 / A11) Omarchy-A installation:

- **`a11-cpufreq-sleep`** → `/usr/lib/systemd/system-sleep/a11-cpufreq-sleep`
  Drops all A11 CPUs to `453 MHz` (`587 mV` — the true lowest voltage OPP after [OrchardLinux/linux#723](https://github.com/OrchardLinux/linux/pull/723); the old `300 MHz` step left the rail stuck at its prior higher voltage) and offlines `cpu5, cpu4, cpu3, cpu2, cpu1` during `s2idle` (using the merged [OrchardLinux/linux#757](https://github.com/OrchardLinux/linux/pull/757) hotplug fix so `cpufreq_cooling` never dereferences a NULL `freq_table`), then restores all 6 cores synchronously on wake and re-applies `a11-power-tune.sh`.
- **`apple-z2-d21.conf`** → `/etc/modprobe.d/apple-z2-d21.conf`
  Sets `options apple_z2 d21_settle_ms=250` on top of upstream [OrchardLinux/linux#691](https://github.com/OrchardLinux/linux/pull/691), trimming `~2.1 s` off post-wake touch readiness (`2.36 s` → `0.27 s` for `late wake`) without requiring a kernel patch.
- **`90-a11-vm.conf`** → `/etc/sysctl.d/90-a11-vm.conf`
  Raises `vm.min_free_kbytes = 32768` and `vm.watermark_scale_factor = 200` so `kswapd` keeps 32+ MiB headroom for 16 KiB `GFP_ATOMIC` Wi-Fi SKBs, CMA display/VXD buffers, and PowerVR jobs.
- **`50-a11-oomd.conf`** → `/etc/systemd/oomd.conf.d/50-a11.conf`
  Tightens `systemd-oomd` (`DefaultMemoryPressureDurationSec=15s`, `SwapUsedLimit=80%`) so heavy browser tabs are reclaimed cleanly before physical RAM or CMA hit zero.
- **`a11-power-tune.sh`, `a11-power-tune.service` & `90-a11-power-tune.rules`** → `/usr/local/bin/`, `/etc/systemd/system/`, `/etc/udev/rules.d/`
  Tier 1 power & thermal tuning: keeps PCIe ASPM on `performance` (avoids BCM4357 / H9P `L1.2` silent fabric hangs while `#750` handles full PCIe power-down in `s2idle`), enforces `iw dev wld0 set power_save on`, and switches CPU + PowerVR GPU caps on AC/battery udev events (on battery: P-cores `1.332 GHz`, GPU `632 MHz`; on AC: P-cores `1.812 GHz`, GPU `888 MHz`).
- **`a11-thermal-guard.sh` & `a11-thermal-guard.service`** → `/usr/local/bin/` & `/etc/systemd/system/`
  Applies a `58°C` passive thermal trip across `soc*-thermal` and `tcc*-thermal` zones at boot (lowered from `70°C` so sustained animated web pages stay ~54–56°C die / ~32°C battery instead of climbing to ~70°C).
- **`omarchy-haptic.c`** → compile with `gcc -O2 -Wall -o /usr/local/bin/omarchy-haptic omarchy-haptic.c`
  Fires a crisp 12 ms `FF_RUMBLE` pulse directly via `evdev` on `xr-taptic-engine` (bypasses `feedbackd` coalescing for instant PIN keypad haptics).
- **`brave/compact-toolbar.json`** → `/etc/brave/policies/managed/compact-toolbar.json`
  Hides Rewards/Wallet/AI/VPN toolbar clutter so Brave fits D21's 432 px portrait width and enables Memory Saver (`HighEfficiencyModeState: 1`).
- **`brave/brave-flags.conf`** → `~/.config/brave-flags.conf`
  Wayland IME v3 (fixes supplementary-plane emoji commits), `SmoothScrolling`, touch swipe back/forward (`--overscroll-history-navigation=1`, `--touch-events=enabled`), GPU rasterization (`--enable-gpu-rasterization`), H.264 extension (`brave-h264`), and `--disable-accelerated-video-decode` (avoids PowerVR Mesa NV12 DMABUF green frames).
- **`shell/shell.json`** → `~/.config/omarchy-ipad/shell.json`
  Compact portrait top bar (`h:mm AP`, clean status cluster).
- **`shell/ui-polish.patch`** → `/usr/share/omarchy/shell/`
  Overshoot home-screen paging (`Home.qml`), snappier `OutQuint` transitions (`SettingsContent.qml`, `ControlCenter.qml`), and Taptic PIN keypad clicks (`LockView.qml`).
- **`omaracle-makase/`** → `~/.config/omarchy/plugins/`
  Fast-path local `.desktop` app launcher + warm `makase session` (`makase_fast.py`, `voice-fast-path.patch`, `makase-timers.patch`) cutting voice-command latency from ~35 s down to ~2–140 ms.
