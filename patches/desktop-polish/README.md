# Desktop, Compositor & Thermal Patches

Unified patches currently running and verified live on D21 (iPhone 8 Plus / A11):

| Patch | Target Repo | Status | Summary |
|---|---|---|---|
| `labwc-0026-session-lock-skip-minimized.patch` | `OrchardLinux/packages` (`labwc`) | Merged ([OrchardLinux/packages#137](https://github.com/OrchardLinux/packages/pull/137)) | Do not unminimize minimized views on session unlock (fixes wake-to-app instead of Home screen). |
| `labwc-0027-overview-minimized-orientation.patch` | `OrchardLinux/packages` (`labwc`) | Open PR ([OrchardLinux/packages#152](https://github.com/OrchardLinux/packages/pull/152)) | Keep minimized windows synced to the current output orientation via bounded frame callbacks on rotation and allow `overview_tick()` to re-measure/relayout minimized cards so task-switcher previews match the current screen orientation. |
| `labwc-0029-unlock-reapply-layout.patch` | `OrchardLinux/packages` (`labwc`) | Merged ([OrchardLinux/packages#151](https://github.com/OrchardLinux/packages/pull/151)) | Re-apply `view_adjust_for_layout_change()` for mapped non-floating views on session unlock and re-send `wlr_xdg_toplevel_set_size()` when a prior configure timed out while occluded, fixing half-display landscape windows after waking/unlocking in portrait. |
| `omarchy-a-home-stay-on-home-page.patch` | `OrchardLinux/omarchy-a` (`Home.qml`) | Merged ([OrchardLinux/omarchy-a#627](https://github.com/OrchardLinux/omarchy-a/pull/627)) | Track `userOnToday` instead of latching `moved = true` so portrait/landscape rotation recounts no longer reset the Home `ListView` to the left-hand Today pane (`index 0`). |
| `omarchy-a-powerd-grab-touch-when-dark.patch` | `OrchardLinux/omarchy-a` (`powerd.c`) | Merged ([OrchardLinux/omarchy-a#628](https://github.com/OrchardLinux/omarchy-a/pull/628)) | Keep touchscreen grabbed (`dim_held`) while the screen is dark (`ST_DARK`/`ST_SETTLING`/`ST_SUSPENDING`, preserving `ST_GRACE` tap-to-wake) so pocket/dark touches cannot trigger ghost PIN errors before suspend. |
| `pkeys-input-method-utf8-emoji.patch` | `andrew-terekhov/pkeys` (`src/emoji.rs`, `src/main.rs`) | Merged in `v0.3.1` ([andrew-terekhov/pkeys#1](https://github.com/andrew-terekhov/pkeys/pull/1)) | Bind `zwp_input_method_v2` unconditionally, track committed active state and `Done` serials, and commit emoji/non-BMP characters as UTF-8 via `commit_string()` when a `text-input-v3` field is active, fixing emoji boxes in Chromium/Brave while keeping the XKB fallback for non-IME clients. |
| `linux-t8015-thermal-trips.patch` | `OrchardLinux/linux` (`t8015.dtsi`) | Merged ([OrchardLinux/linux#673](https://github.com/OrchardLinux/linux/pull/673)) | Lower A11 passive thermal trips from 80°C/15°C hyst to 70°C/5°C hyst and align critical to 105°C. |

### Other Related Upstream PRs
- On-screen keyboard autocomplete + adaptive 280-emoji layer + Settings toggles + Wayland IME UTF-8 commit fix: [OrchardLinux/omarchy-a#592](https://github.com/OrchardLinux/omarchy-a/pull/592)
- PowerVR G10P PRIME mmap fix: [OrchardLinux/linux#625](https://github.com/OrchardLinux/linux/pull/625)
- A11 VXD H.264 hardware decode & firmware recipe: [OrchardLinux/linux#657](https://github.com/OrchardLinux/linux/pull/657), [OrchardLinux/orchard#1066](https://github.com/OrchardLinux/orchard/pull/1066)
