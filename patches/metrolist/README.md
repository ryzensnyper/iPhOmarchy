# Metrolist Desktop (`v14.2.1` linux-arm64) on Omarchy A

Setup and optimization kit for running [Metrolist Desktop](https://github.com/MetrolistGroup/Metrolist) `v14.2.1` natively on Wayland on portrait ARM64 Omarchy A phones (tested on iPhone 8 Plus / D21, 3 GB RAM, `labwc`).

## What this fixes & optimizes

1. **Omarchy ARM64 startup & compact phone layout (`patch-v14.2.1.py`):**
   - Patches `DesktopPlatformSupportKt.isOmarchy()` to return `false` in-place (same-length bytecode).
   - Shrinks the 3 hardcoded `800dp` minimum-width sites (`MainKt` + `MainKt$runDesktopApp$12$14$4$1`) to `360dp` so the compact (`<600dp`) phone UI activates on a 1080px portrait screen.
   - Caps JVM heap to `-Xmx320m` alongside `v14.2.1`'s built-in `SerialGC`, `32m` Skiko GPU cache, `64m` direct memory, and `12m` code cache (settled idle CPU ~`0.5%`).
2. **Pure native Wayland without `Xwayland` (`metrolist` launcher):**
   - Pre-populates `XCURSOR_THEME` & `XCURSOR_SIZE` and unsets `DISPLAY` so Metrolist's inner launcher skips `xrdb -query` (which otherwise wakes `labwc`'s on-demand `Xwayland :0` server) and skips cursor probe timeouts.
   - Sets `MALLOC_ARENA_MAX=2` and only rewrites `settings.properties` when window geometry keys differ.
3. **Home screen icon app-switching (`Metrolist.desktop`):**
   - Sets `StartupWMClass=com.metrolist.desktop` to match Metrolist's actual Wayland `xdg_toplevel.set_app_id`, so tapping the Home icon unminimizes and focuses the already-running window instead of doing nothing.
4. **Stop 30-second `DesktopCredentials` retry loop (`gnome-keyring`):**
   - Providing an unlocked `org.freedesktop.secrets` keyring stops Metrolist from logging `Credential load failed type=IllegalStateException` every 30 seconds (and also backs Brave's `--password-store=gnome-libsecret`).

## Install steps (on device)

```bash
# 1. Download, verify, and extract Metrolist v14.2.1 ARM64 AppImage
mkdir -p /tmp/metrolist-14.2.1 && cd /tmp/metrolist-14.2.1
curl -fLO https://github.com/MetrolistGroup/Metrolist/releases/download/v14.2.1/metrolist-desktop-linux-arm64-14.2.1.AppImage
echo "a7b3474affa9ef5ba5409e8d809a142cca2667bd027ca501da68f9edb496dc91  metrolist-desktop-linux-arm64-14.2.1.AppImage" | sha256sum -c -
chmod +x metrolist-desktop-linux-arm64-14.2.1.AppImage
./metrolist-desktop-linux-arm64-14.2.1.AppImage --appimage-extract
mkdir -p ~/.local/opt
mv squashfs-root ~/.local/opt/metrolist
rm -rf /tmp/metrolist-14.2.1 ~/.cache/metrolist/*.jsa

# 2. Patch bytecode + JVM heap cap
python3 patch-v14.2.1.py ~/.local/opt/metrolist

# 3. Install launcher & desktop entry
install -Dm755 metrolist ~/.local/bin/metrolist
install -Dm644 Metrolist.desktop ~/.local/share/applications/Metrolist.desktop
update-desktop-database ~/.local/share/applications

# 4. Enable Secret Service with an unlocked default keyring (for autologin)
sudo pacman -S --needed gnome-keyring
systemctl --user enable --now gnome-keyring-daemon.socket
mkdir -p ~/.local/share/keyrings
cat <<'EOF' > ~/.local/share/keyrings/Default_keyring.keyring
[keyring]
display-name=Default keyring
ctime=0
mtime=0
lock-on-idle=false
lock-after=false
EOF
printf 'Default_keyring' > ~/.local/share/keyrings/default
chmod 600 ~/.local/share/keyrings/Default_keyring.keyring
```
