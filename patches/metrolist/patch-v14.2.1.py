#!/usr/bin/env python3
"""Patch Metrolist Desktop v14.2.1 (linux-arm64) for Omarchy A portrait phones.

Changes (in-place, same-length JVM bytecode edits; StackMapTables stay valid):
1. DesktopPlatformSupportKt.isOmarchy() -> false
   Bypasses the upstream Omarchy block on linux-arm64.
2. Shrink hardcoded 800dp minimum window width -> 360dp
   On a 1080px portrait phone at 2.5x scale, 800dp overflows the screen and
   locks the desktop sidebar layout. At 360dp the compact (<600dp) phone layout
   activates cleanly.
3. Tighten -Xmx384m -> -Xmx320m in Metrolist*.cfg for 3 GB RAM phones.

Usage:
    python3 patch-v14.2.1.py [path/to/extracted-metrolist-dir]
"""
import glob
import os
import shutil
import sys
import zipfile


def main():
    root = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/.local/opt/metrolist")
    jars = glob.glob(os.path.join(root, "lib", "app", "desktopApp-jvm-14.2.1-*.jar"))
    if len(jars) != 1:
        raise SystemExit(f"Expected 1 desktopApp-jvm-14.2.1-*.jar under {root}/lib/app, found {jars}")
    jar = jars[0]

    zin = zipfile.ZipFile(jar)
    patched = {}

    # 1. DesktopPlatformSupportKt.isOmarchy() -> false
    target = "com/metrolist/desktop/utils/DesktopPlatformSupportKt.class"
    data = bytearray(zin.read(target))
    assert data[4493:4496] == bytes.fromhex("b80041"), "osReleaseMatches call not at expected offset"
    assert data[4569:4572] == bytes.fromhex("b6005b"), "File.isFile call not at expected offset"
    data[4493:4496] = bytes.fromhex("575703")  # pop, pop, iconst_0
    data[4569:4572] = bytes.fromhex("570300")  # pop, iconst_0, nop
    patched[target] = bytes(data)
    print("patched isOmarchy:", target)

    # 2. Shrink 800dp -> 360dp (sipush 800 -> sipush 360)
    old_800, new_360 = bytes.fromhex("110320"), bytes.fromhex("110168")
    for cls, offs in [
        ("com/metrolist/desktop/MainKt.class", [180748, 183005]),
        ("com/metrolist/desktop/MainKt$runDesktopApp$12$14$4$1.class", [2932]),
    ]:
        d = bytearray(zin.read(cls))
        for off in offs:
            assert d[off:off + 3] == old_800, f"sipush 800 not at {cls}:{off}"
            d[off:off + 3] = new_360
        patched[cls] = bytes(d)
        print("patched minsize:", cls, offs)

    tmp = jar + ".new"
    with zipfile.ZipFile(tmp, "w") as zout:
        for item in zin.infolist():
            content = patched.get(item.filename) or zin.read(item.filename)
            zi = zipfile.ZipInfo(item.filename, date_time=item.date_time)
            zi.compress_type = item.compress_type
            zi.external_attr = item.external_attr
            zi.internal_attr = item.internal_attr
            zi.create_system = item.create_system
            zout.writestr(zi, content)
    zin.close()
    shutil.move(tmp, jar)
    print("jar patched:", jar)

    # 3. Cap JVM max heap to 320m for 3 GB RAM phones (v14.2.1 already uses SerialGC + 32m Skiko cache)
    for dirpath, _, filenames in os.walk(root):
        for fn in filenames:
            if fn.endswith(".cfg"):
                p = os.path.join(dirpath, fn)
                with open(p, "r", encoding="utf-8") as f:
                    txt = f.read()
                if "-Xmx384m" in txt:
                    with open(p, "w", encoding="utf-8") as f:
                        f.write(txt.replace("-Xmx384m", "-Xmx320m"))
                    print("tuned cfg:", p)


if __name__ == "__main__":
    main()
