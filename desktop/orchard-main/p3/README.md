# D21 Installed-System Tweaks (`nvme0n1p3`)

Device-side scripts, systemd hooks, and UI/voice configs currently running on the iPhone 8 Plus (D21 / A11) Omarchy-A installation:

- **`a11-cpufreq-sleep`** → `/usr/lib/systemd/system-sleep/a11-cpufreq-sleep`
  Drops all A11 CPUs to `300 MHz` and offlines `cpu5, cpu3, cpu2, cpu1` during `s2idle` while keeping `cpu0` (E-cluster) and `cpu4` (P-cluster) online so neither cpufreq policy is torn down (preventing thermal `get_state_freq()` NULL-deref), then restores all 6 cores synchronously on wake.
- **`a11-thermal-guard.sh` & `a11-thermal-guard.service`** → `/usr/local/bin/` & `/etc/systemd/system/`
  Applies the `70°C` passive thermal trip across `soc*-thermal` and `tcc*-thermal` zones at boot (mirrors [OrchardLinux/linux#673](https://github.com/OrchardLinux/linux/pull/673)).
- **`omarchy-haptic.c`** → compile with `gcc -O2 -Wall -o /usr/local/bin/omarchy-haptic omarchy-haptic.c`
  Fires a crisp 12 ms `FF_RUMBLE` pulse directly via `evdev` on `xr-taptic-engine` (bypasses `feedbackd` coalescing for instant PIN keypad haptics).
- **`brave/compact-toolbar.json`** → `/etc/brave/policies/managed/compact-toolbar.json`
  Hides Rewards/Wallet/AI/VPN toolbar clutter so Brave fits D21's 432 px portrait width and enables Memory Saver (`HighEfficiencyModeState: 1`).
- **`brave/brave-flags.conf`** → `~/.config/brave-flags.conf`
  Wayland IME v3 (fixes supplementary-plane emoji commits), `SmoothScrolling`, and H.264 extension.
- **`shell/shell.json`** → `~/.config/omarchy-ipad/shell.json`
  Compact portrait top bar (`h:mm AP`, clean status cluster).
- **`shell/ui-polish.patch`** → `/usr/share/omarchy/shell/`
  Overshoot home-screen paging (`Home.qml`), snappier `OutQuint` transitions (`SettingsContent.qml`, `ControlCenter.qml`), and Taptic PIN keypad clicks (`LockView.qml`).
- **`omaracle-makase/`** → `~/.config/omarchy/plugins/`
  Fast-path local `.desktop` app launcher + warm `makase session` (`makase_fast.py`, `voice-fast-path.patch`, `makase-timers.patch`) cutting voice-command latency from ~35 s down to ~2–140 ms.
