#!/usr/bin/env python3
"""Dry-run harness for device/g10p-ta.py (no GPU, no debugfs, no /dev).

Loads g10p-ta.py, replaces the uAPI/debugfs layer with in-memory fakes, runs
main() for a fixed list of option vectors and prints a deterministic digest
of the TAJ1 record(s) it would write and of the 1 MiB buffer object. Use it
to prove that a change to g10p-ta.py leaves every existing option
byte-identical (against commit 42835b2, the base of the StartTA round):

    python3 -I tools/g10p_ta_dryrun.py > /tmp/opencode/ta-new.txt
    git show 42835b2:GPU-WIP/device/g10p-ta.py > /tmp/opencode/ta-old.py
    python3 -I tools/g10p_ta_dryrun.py --script /tmp/opencode/ta-old.py \\
        > /tmp/opencode/ta-old.txt
    diff -u /tmp/opencode/ta-old.txt /tmp/opencode/ta-new.txt

--r64-check additionally exercises the register override and checks the
regs64 words in the record. --taj2-check exercises --sta/--cmd: the 448-byte
body must stay byte-identical to the same run without them, the magic must
switch to "TAJ2", and the tail must contain exactly the requested pairs.

The harness never opens a device: Dev/BO/heaps/run_kernel/debugfs_file/
parameter_buffer and os.open/os.write are all replaced before main() runs.
"""
import argparse
import contextlib
import hashlib
import io
import os
import re
import shutil
import struct
import sys
import tempfile
import types

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'g10p_isa'))
import disasm as disasm_mod  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEVICE = os.path.join(ROOT, 'device')
DEFAULT_SCRIPT = os.path.join(DEVICE, 'g10p-ta.py')

# option vectors that only use options present before --r64 was added
VECTORS = [
    ('baseline', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x4800c040,2,4', '--ppp', 'apple']),
    ('apple-frag2', [
        '--draw', '3', '--vdm-state', '0x4800c040,2,4', '--ppp', 'apple',
        '--frag-prog', '2']),
    ('bare-stream', ['--bare-stream']),
    ('r32-override', [
        '--draw', '3', '--ppp', 'apple', '--r32', '2=0x2f6']),
    ('ctx-frag', ['--ctx-bufs', '--frag', '--own-slot', '--own-fl']),
    ('geom-eot2', [
        '--frag-regs', '--geom', '--bg-eot', '--progs', '--eot2', '2',
        '--r18', '0x100', '--draw', '3', '--ppp', 'apple']),
    ('split', [
        '--frag-regs', '--geom', '--draw', '3', '--ppp', 'apple',
        '--split', '']),
    ('zero-units', ['--zero-units', '--draw', '3', '--ppp', 'apple']),
    # TAJ2 vectors: --sta/--cmd (added after 42835b2)
    ('sta-override', [
        '--frag-regs', '--geom', '--draw', '3', '--ppp', 'apple',
        '--sta', '0x1c=1,0x24=0x3f']),
    ('cmd-override', [
        '--frag-regs', '--geom', '--draw', '3', '--ppp', 'apple',
        '--cmd', '0x474=1,0x4c0=0x5a5a0000']),
    # fragment-side vectors (fifth session; the addendum baseline with the
    # discard-free VS token and the FS probe on top)
    ('frag-w3-table', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '2',
        '--frag-w3', '-1']),
    ('frag-pres-180', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '2',
        '--frag-pres', '0x180']),
    ('frag-hdr-tib', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '2',
        '--frag-hdr', '0xffff8002']),
    ('osel-bit16', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '2',
        '--ppp', 'apple,outsel=0x10000']),
    ('f64-f32-frag', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '2',
        '--f64', '7=0xc000,8=0x400000000040', '--f32', '9=1,13=1']),
    ('vcounts', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '2',
        '--vcounts', '0,0']),
    ('scissor', [
        '--frag-regs', '--frag-bufs', '4,5', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '2',
        '--scissor', '--vcounts', '0,0']),
    ('dsc-index', [
        '--frag-regs', '--frag-bufs', '4,5', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '2',
        '--scissor', '--ppp', 'apple,dsc=0']),
    # S3D2 vectors (sixth session): fragment-command overrides
    ('s3d-override', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '2',
        '--s3d', '0x748=1,0x850=0x11223344']),
    ('s3d-useq', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '2',
        '--s3d', '0x8000000000000030=0x3f,0x8000000000000088=2']),
    # seventh-session vectors: --rt-apple, --frag-prog 5, --eot-store W
    ('rt-apple-256', [
        '--frag-regs', '--geom', '--rt-apple', '256,256', '--draw', '3',
        '--ppp', 'apple']),
    ('rt-apple-1080', [
        '--frag-regs', '--geom', '--rt-apple', '1080,1920', '--draw', '3',
        '--ppp', 'apple']),
    ('rt-apple-nonmult', [
        '--frag-regs', '--geom', '--rt-apple', '100,64', '--draw', '3',
        '--ppp', 'apple']),
    ('frag-prog-5', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '5',
        '--img', '64,80,81']),
    ('eot-store-img', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple',
        '--eot-store', '64']),
    # eighth-session vectors: --rt-apple2 (the corrected macrotile formulas)
    ('rt-apple2-256', [
        '--frag-regs', '--geom', '--rt-apple2', '256,256', '--draw', '3',
        '--ppp', 'apple']),
    ('rt-apple2-1080', [
        '--frag-regs', '--geom', '--rt-apple2', '1080,1920', '--draw', '3',
        '--ppp', 'apple']),
    ('rt-apple2-override', [
        '--frag-regs', '--geom', '--rt-apple2', '1024,1024',
        '--r32', '7=99', '--f32', '8=0x1234', '--draw', '3', '--ppp', 'apple']),
    # ninth-session vectors: --rt-apple3 (TERMINATE0 + W,H clip/viewport) and
    # --img-big (a size-checked full-frame image BO with a 32-bit store index)
    ('rt-apple3-1080', [
        '--frag-regs', '--geom', '--rt-apple3', '1080,1920', '--draw', '3',
        '--ppp', 'apple']),
    ('rt-apple3-term', [
        '--frag-regs', '--geom', '--rt-apple3', '256,128', '--term', '0x70007',
        '--draw', '3', '--ppp', 'apple']),
    ('img-big-1080', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--frag-prog', '4',
        '--img-big', '1080,1920,80,81', '--img-rowtab']),
    ('img-big-odd', [
        '--frag-regs', '--geom', '--draw', '3', '--ppp', 'apple',
        '--frag-prog', '4', '--img-big', '3,5', '--img-rowtab']),
    # the sixth-round NEXT-TESTS commands (ninth session): every recipe is run
    # here through argparse and the in-memory fakes, so a typo cannot reach
    # the device.  The image BO and fragment program lengths are checked by
    # imgbig_check/rt_apple3_check; these vectors are the exact commands.
    ('ninth-rt128', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-0.8,-0.8;0.8,-0.8;0,0.8', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--f32', '11=0x300',
        '--count', '--rt-apple3', '128,128', '--frag-prog', '4',
        '--img', '128,80,81', '--img-out', '/tmp/opencode/ninth-rt128.bin']),
    ('ninth-rt256', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-0.8,-0.8;0.8,-0.8;0,0.8', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--f32', '11=0x300',
        '--count', '--rt-apple3', '256,256', '--frag-prog', '4',
        '--img', '256,80,81', '--img-out', '/tmp/opencode/ninth-rt256.bin']),
    ('ninth-rt256x128', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-0.8,-0.8;0.8,-0.8;0,0.8', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--f32', '11=0x300',
        '--count', '--rt-apple3', '256,128', '--frag-prog', '4',
        '--img-big', '256,128,80,81', '--img-out', '/tmp/opencode/ninth-256x128.bin']),
    ('ninth-img512', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-0.8,-0.8;0.8,-0.8;0,0.8', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--f32', '11=0x300',
        '--count', '--rt-apple3', '512,512', '--frag-prog', '4',
        '--img-big', '512,512,80,81', '--img-rowtab',
        '--img-out', '/tmp/opencode/ninth-img512.bin']),
    ('ninth-img1080-256', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-0.8,-0.8;0.8,-0.8;0,0.8', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--f32', '11=0x300',
        '--count', '--rt-apple3', '256,256', '--frag-prog', '4',
        '--img-big', '1080,1920,80,81', '--img-rowtab',
        '--img-out', '/tmp/opencode/ninth-img1080-256.bin']),
    ('ninth-1080-full', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--f32', '11=0x300',
        '--count', '--rt-apple3', '1080,1920', '--frag-prog', '4',
        '--img-big', '1080,1920,80,81', '--img-rowtab',
        '--img-out', '/tmp/opencode/ninth-1080-full.bin']),
    # the PBE (fixed-function) route probe (ninth session, D1 4.1): the FS
    # stores nothing, the descriptor sits in fragment block word 1+0x10..+0x18
    # and the EOT reads the descriptor's sr0..5 into buf+0xe0300
    ('pbe-desc', [
        '--frag-regs', '--frag-bufs', '4,5,6,7', '--bg-eot', '--progs',
        '--geom', '--draw', '3', '--vdm-state', '0x48004000,2,4',
        '--ppp', 'apple', '--f32', '11=0x300', '--rt-apple3', '256,256',
        '--frag-prog', '4', '--pbe-desc', '256,256', '--eot-pbe',
        '--img-big', '256,256,80,81']),
    ('pbe-tib', [
        '--frag-regs', '--frag-bufs', '4,5,6,7', '--bg-eot', '--progs',
        '--geom', '--draw', '3', '--vdm-state', '0x48004000,2,4',
        '--ppp', 'apple', '--f32', '11=0x300', '--rt-apple3', '256,256',
        '--frag-prog', '4', '--pbe-desc', '256,256', '--eot-pbe',
        '--ls-or', '0x100211e10', '--img-big', '256,256,80,81']),
    ('tib-desc', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs',
        '--geom', '--draw', '3', '--vdm-state', '0x48004000,2,4',
        '--ppp', 'apple', '--f32', '11=0x300', '--rt-apple3', '512,512',
        '--frag-prog', '4', '--pbe-desc', '512,512', '--eot-pbe',
        '--ls-or', '0x100211e10', '--img-big', '512,512,80,81']),
    ('tenth-eot-colour', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--f32', '11=0x300',
        '--count', '--rt-apple3', '512,512', '--frag-prog', '2',
        '--eot-colour']),
    ('tenth-eot-probe1', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs',
        '--geom', '--r16-mtile', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--f32', '11=0x300',
        '--rt-apple3', '512,512', '--frag-prog', '2', '--eot-pbe', '1']),
    # eleventh-session vectors: the B1-exact EOT shapes, the 12-SR probe and
    # the per-row base table (the full-screen image without a 32-bit index)
    ('eot-probe0', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs',
        '--geom', '--draw', '3', '--vdm-state', '0x48004000,2,4',
        '--ppp', 'apple', '--rt-apple3', '128,128', '--frag-prog', '2',
        '--eot-pbe', '0']),
    ('eot-probe2', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs',
        '--geom', '--draw', '3', '--vdm-state', '0x48004000,2,4',
        '--ppp', 'apple', '--rt-apple3', '128,128', '--frag-prog', '2',
        '--eot-pbe', '2']),
    ('eot-sr12', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs',
        '--geom', '--draw', '3', '--vdm-state', '0x48004000,2,4',
        '--ppp', 'apple', '--rt-apple3', '128,128', '--frag-prog', '2',
        '--eot-sr12']),
    ('img-rowtab-256', [
        '--frag-regs', '--geom', '--draw', '3', '--ppp', 'apple',
        '--frag-prog', '4', '--img-big', '256,256,80,81', '--img-rowtab']),
    ('img-rowtab-1080', [
        '--frag-regs', '--geom', '--draw', '3', '--ppp', 'apple',
        '--frag-prog', '4', '--img-big', '1080,1920,80,81', '--img-rowtab',
        '--img-out', '/tmp/opencode/rowtab-1080.bin']),
    ('ninth-1080-a3', [
        '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
        '--r16-mtile', '--post-compute', '--vs0', '3',
        '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
        '--vdm-state', '0x48004000,2,4', '--ppp', 'apple', '--f32', '11=0x300',
        '--count', '--rt-apple3', '1080,1920', '--frag-prog', '4',
        '--img-big', '1080,1920,80,81', '--img-rowtab',
        '--img-out', '/tmp/opencode/ninth-1080-a3.bin']),
]


# D0 equivalence, from the eleventh session: these vectors intentionally
# differ from the 0d436f6 base script.  Everything else must match in all five
# hash columns (record, main BO, --img-out bytes, every BO, stdout).
INTENTIONAL_DIFFS = {
    'pbe-desc': 'EOT probe is the B1-exact kernel now',
    'pbe-tib': 'EOT probe is the B1-exact kernel now',
    'tib-desc': 'EOT probe is the B1-exact kernel now',
    'tenth-eot-probe1': 'EOT probe is the B1-exact kernel now',
    'eot-probe0': 'B1-exact shape 0 (was the round-9 shape)',
    'eot-probe2': 'B1-exact shape 2 (was the round-9 shape)',
    'img-big-1080': '--img-rowtab added (per-row base table)',
    'img-big-odd': '--img-rowtab added (per-row base table)',
    'ninth-img512': '--img-rowtab added (per-row base table)',
    'ninth-img1080-256': '--img-rowtab added (per-row base table)',
    'ninth-1080-full': '--img-rowtab added (per-row base table)',
    'ninth-1080-a3': '--img-rowtab added (per-row base table)',
    # device session 12-06 (draw64-76): images > 1 MiB are 16 KiB-rounded and
    # split into 1 MiB BOs (compare against 245d565 shows only this one)
    'img-rowtab-1080': 'image BO 16 KiB-rounded + split into 1 MiB BOs (draw67)',
}

# Vectors the 0d436f6 base cannot parse at all (the eleventh-session options).
NEW_IN_BASE = {
    'eot-sr12': 'new --eot-sr12 vector',
    'img-rowtab-256': 'new row-table vector',
    'img-rowtab-1080': 'new row-table vector',
    'img-big-1080': '--img-rowtab (base has no such option)',
    'img-big-odd': '--img-rowtab (base has no such option)',
    'ninth-img512': '--img-rowtab (base has no such option)',
    'ninth-img1080-256': '--img-rowtab (base has no such option)',
    'ninth-1080-full': '--img-rowtab (base has no such option)',
    'ninth-1080-a3': '--img-rowtab (base has no such option)',
}


class FakeBO:
    def __init__(self, addr, size):
        self.addr, self.size = addr, size
        self.map = bytearray(size)


class FakeOS:
    O_WRONLY = os.O_WRONLY
    path = os.path

    def __init__(self):
        self.written = []

    def open(self, path, flags):
        return 42

    def write(self, fd, data):
        self.written.append(bytes(data))
        return len(data)

    def close(self, fd):
        pass


class _FakeFile:
    """The builtin open() replacement for --img-out: keeps the bytes only."""

    def __init__(self, files):
        self.files = files

    def __call__(self, path, mode='r'):
        if 'b' not in mode:
            return open(path, mode)
        rec = bytearray()
        self.files[path] = rec

        class _W:
            def __init__(self, rec):
                self.rec = rec

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def write(self, data):
                self.rec += bytes(data)
                return len(data)

            def close(self):
                pass

        return _W(rec)

    def close(self, fd):
        pass


def load_script(path):
    """Exec g10p-ta.py with its HERE pointed at the real device/ directory."""
    with open(path) as f:
        src = f.read()
    needle = 'HERE = os.path.dirname(os.path.abspath(__file__))'
    if needle not in src:
        raise SystemExit('%s: cannot find the HERE line' % path)
    src = src.replace(needle, 'HERE = %r' % DEVICE, 1)
    mod = types.ModuleType('g10p_ta_under_test')
    mod.__file__ = path
    exec(compile(src, path, 'exec'), mod.__dict__)
    return mod




def install_fakes(mod):
    """Replace the device side of the loaded script with in-memory objects."""
    bos = []

    class FakeDev:
        def __init__(self, path):
            pass

        def ioctl(self, req, buf):
            if req == mod.U.CREATE_VM_CONTEXT:
                return struct.pack('<I', 7)
            if req == mod.U.CREATE_CONTEXT:
                return struct.pack('<III', 0, 0, 0x1234) + bytes(28)
            return bytes(len(buf))

    def fake_heaps(dev):
        h = [(0x8000000000, 0)] * mod.U.HEAP_COUNT
        h[mod.U.HEAP_USC_CODE] = (0x2c00000000, 0)
        return h

    def fake_bo(dev, vm, addr, size):
        b = FakeBO(addr, size)
        bos.append(b)
        return b

    def fake_run_kernel(dev, ctx, usc, code, stream, state, out, body, n, tg):
        word = 0x11111111 if '11111111' in body else 0x22222222
        out.map[0:4] = struct.pack('<I', word)
        # a store of a mov-ed constant (e.g. the --ensure-img-sr2 probe):
        return 1.0, None

    mod.U.Dev = FakeDev
    mod.U.heaps = fake_heaps
    mod.U.BO = fake_bo
    mod.U.render_node = lambda: '/dev/dri/renderD0'
    mod.P.run_kernel = fake_run_kernel
    mod.debugfs_file = lambda: '/tmp/opencode/fake-apple_g10p_render'
    mod.parameter_buffer = lambda f: 0x100000
    fake_os = FakeOS()
    mod.os = fake_os
    return bos, fake_os


def run_vector(script, argv):
    """Run one vector; return (module, BOs, record bytes, main 1 MiB BO,
    the script's stdout as bytes)."""
    mod = load_script(script)
    bos, fake_os = install_fakes(mod)
    saved, saved_open = sys.argv, mod.__dict__.get('open')
    files = {}
    fake_open = _FakeFile(files)
    sys.argv = ['g10p-ta.py'] + argv
    mod.open = fake_open
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            rc = mod.main()
    finally:
        sys.argv = saved
        mod.open = saved_open
    mod.last_files = files
    if rc:
        raise SystemExit('main() returned %r for %r' % (rc, argv))
    # the 1 MiB main buffer is created first; --frag-prog 3/4/5 and
    # --eot-store W add a second image BO at general+0x400000
    buf = [b for b in bos if b.size == mod.BO_SIZE][:1]
    if len(buf) != 1:
        raise SystemExit('expected one %#x-byte BO, got %d' % (mod.BO_SIZE, len(bos)))
    rec = b''.join(fake_os.written)
    return mod, bos, rec, buf[0], out.getvalue().encode()


def bo_digest(bos):
    """sha256 over every BO, address + size + bytes (sorted, deterministic).

    This is what the tenth-session proof was missing: the record and the
    1 MiB buffer did not cover the out BO (the post-render compute's
    result) or the USC code BO (every shader), so a truncated main()
    that dropped the read-back still passed.
    """
    h = hashlib.sha256()
    for b in sorted(bos, key=lambda b: (b.addr, b.size, bytes(b.map)[:64])):
        h.update(b'%016x:%016x:' % (b.addr, b.size))
        h.update(bytes(b.map))
        h.update(b'\n')
    return h.hexdigest()


def digest_vector(script, argv):
    mod, bos, rec, buf, stdout = run_vector(script, argv)
    # the --img-out bytes are part of a vector's result (they are where the
    # device's image would be written), so a recipe switch changes the hash
    outs = b''.join(b'%s:%s' % (k.encode(), bytes(v)) for k, v in sorted(getattr(mod, 'last_files', {}).items()))
    return (hashlib.sha256(rec).hexdigest(), hashlib.sha256(bytes(buf.map)).hexdigest(),
            hashlib.sha256(outs).hexdigest(), bo_digest(bos),
            hashlib.sha256(stdout).hexdigest()), rec


def detail_vector(script, argv):
    """The per-BO and stdout detail behind digest_vector, for evidence."""
    mod, bos, rec, buf, stdout = run_vector(script, argv)
    print('  stdout %s' % hashlib.sha256(stdout).hexdigest())
    for line in stdout.decode('utf-8', 'replace').splitlines():
        print('    | %s' % line)
    for b in sorted(bos, key=lambda b: (b.addr, b.size)):
        print('  BO %#012x size %#x sha256 %s' %
              (b.addr, b.size, hashlib.sha256(bytes(b.map)).hexdigest()))



def compare_check(script, base):
    """Run every vector on the new script and on an older base, name by name.

    Returns 0 only when each vector is either byte-identical in all five
    columns, in the named intentional set, or unparseable by the base for a
    named new option.  Any other difference is printed and fails.
    """
    same = intent = new = bad = 0
    for name, argv in VECTORS:
        try:
            got, _ = digest_vector(script, argv)
        except SystemExit as e:
            print('%-16s NEW-SCRIPT-FAIL %s' % (name, e))
            bad += 1
            continue
        try:
            ref, _ = digest_vector(base, argv)
        except SystemExit as e:
            if name in NEW_IN_BASE:
                print('%-16s new (%s)' % (name, NEW_IN_BASE[name]))
                new += 1
            else:
                print('%-16s UNEXPLAINED-SKIP %s' % (name, e))
                bad += 1
            continue
        if got == ref:
            print('%-16s same' % name)
            same += 1
        elif name in INTENTIONAL_DIFFS:
            print('%-16s intentional (%s)' % (name, INTENTIONAL_DIFFS[name]))
            intent += 1
        else:
            print('%-16s DIFF record %s.. -> %s.., bos %s.. -> %s..'
                  % (name, ref[0][:12], got[0][:12], ref[3][:12], got[3][:12]))
            bad += 1
    print('compare: %d same, %d intentional, %d new, %d unexplained'
          % (same, intent, new, bad))
    return 1 if bad else 0


def r64_check(script):
    """Check that --r64 changes exactly the intended regs64 words."""
    ok = True

    def words(argv):
        _, rec = digest_vector(script, argv)
        if len(rec) < 448:
            raise SystemExit('record too short: %d' % len(rec))
        return struct.unpack_from('<11Q', rec, 40)

    base = ['--geom', '--draw', '3', '--ppp', 'apple']
    w0 = words(base)
    if (w0[4], w0[5]) != (0xa000, 0x88):
        print('FAIL: --geom regs64[4]/[5] = %#x/%#x, expected 0xa000/0x88' % (w0[4], w0[5]))
        ok = False
    w1 = words(base + ['--r64', '4=0x2000,5=0,9=0'])
    if (w1[4], w1[5], w1[9]) != (0x2000, 0, 0):
        print('FAIL: --r64 gave %#x/%#x/%#x, expected 0x2000/0/0' % (w1[4], w1[5], w1[9]))
        ok = False
    # everything else must be untouched
    for i in range(11):
        if i in (4, 5, 9):
            continue
        if w0[i] != w1[i]:
            print('FAIL: --r64 changed regs64[%d]: %#x -> %#x' % (i, w0[i], w1[i]))
            ok = False
    # --unit-size changes only the per-unit entries
    _, r0 = digest_vector(script, base)
    _, r1 = digest_vector(script, base + ['--unit-size', '0x4000'])
    u0 = struct.unpack_from('<3Q', r0, 8 + 32 + 88)
    u1 = struct.unpack_from('<3Q', r1, 8 + 32 + 88)
    if any((a & ~0xffffffff) != (b & ~0xffffffff) for a, b in zip(u0, u1)):
        print('FAIL: --unit-size changed a unit address')
        ok = False
    if any((a & 0xfffffffe) == (b & 0xfffffffe) for a, b in zip(u0, u1)):
        print('FAIL: --unit-size did not change a unit size field')
        ok = False
    print('r64-check: %s (regs64[4]=%#x [5]=%#x [9]=%#x, unit0 %#x -> %#x)'
          % ('ok' if ok else 'FAILED', w1[4], w1[5], w1[9], u0[0], u1[0]))
    return 0 if ok else 1


def taj2_check(script):
    """Check that --sta/--cmd change only the intended bytes of the record."""
    ok = True
    base = ['--geom', '--draw', '3', '--ppp', 'apple']

    def record(argv):
        _, rec = digest_vector(script, argv)
        return rec

    r0 = record(base)
    if len(r0) != 448 or struct.unpack_from('<I', r0, 0)[0] != 0x314a4154:
        print('FAIL: baseline record is not a 448-byte TAJ1')
        ok = False

    # --sta: the 448-byte body must be identical, magic TAJ2, tail = pairs
    sta = [(0x1c | 1 << 63, 1), (0x24 | 1 << 63, 0x3f)]
    r1 = record(base + ['--sta', '0x1c=1,0x24=0x3f'])
    if len(r1) != 448 + 8 + 2 * 16:
        print('FAIL: --sta record length %d, expected %d' % (len(r1), 448 + 8 + 2 * 16))
        ok = False
    elif struct.unpack_from('<I', r1, 0)[0] != 0x324a4154:
        print('FAIL: --sta did not set the TAJ2 magic')
        ok = False
    elif r1[4:448] != r0[4:448]:
        print('FAIL: --sta changed the 448-byte TAJ1 body')
        ok = False
    else:
        n, res = struct.unpack_from('<II', r1, 448)
        tail = struct.unpack_from('<%dQ' % (2 * n), r1, 456)
        if (n, res) != (2, 0) or list(tail) != [w for p in sta for w in p]:
            print('FAIL: --sta tail is %r, expected %r' % (tail, sta))
            ok = False

    # --cmd: same, into the cmd page
    cmd = [(0x474, 1), (0x4c0, 0x5a5a0000)]
    r2 = record(base + ['--cmd', '0x474=1,0x4c0=0x5a5a0000'])
    if len(r2) != 448 + 8 + 2 * 16:
        print('FAIL: --cmd record length %d, expected %d' % (len(r2), 448 + 8 + 2 * 16))
        ok = False
    elif r2[4:448] != r0[4:448]:
        print('FAIL: --cmd changed the 448-byte TAJ1 body')
        ok = False
    else:
        n, res = struct.unpack_from('<II', r2, 448)
        tail = struct.unpack_from('<%dQ' % (2 * n), r2, 456)
        if (n, res) != (2, 0) or list(tail) != [w for p in cmd for w in p]:
            print('FAIL: --cmd tail is %r, expected %r' % (tail, cmd))
            ok = False

    # both at once: two pairs, body still untouched (bar the magic byte)
    r3 = record(base + ['--sta', '0x2c=1', '--cmd', '0x474=1'])
    if len(r3) != 448 + 8 + 2 * 16 or r3[4:448] != r0[4:448]:
        print('FAIL: --sta+--cmd record wrong')
        ok = False

    print('taj2-check: %s (body identical in all three, tails as requested)'
          % ('ok' if ok else 'FAILED'))
    return 0 if ok else 1


def s3d_check(script):
    """Check that --s3d changes only the intended bytes of the record."""
    ok = True
    base = ['--geom', '--draw', '3', '--ppp', 'apple']

    def record(argv):
        _, rec = digest_vector(script, argv)
        return rec

    r0 = record(base)
    # the fragment-command tail: cmd page 0x748 (restore-block word 0) +
    # 0x850 (block +0x108), useq page 0x30 (Start3D +0x2c) and 0x88
    # (Finalize3D +0x10); useq offsets carry bit 63
    pairs = [(0x748, 1), (0x850, 0x11223344), (0x30 | 1 << 63, 0x3f),
             (0x88 | 1 << 63, 2)]
    r1 = record(base + ['--s3d', ','.join('%#x=%#x' % p for p in
                                          [(0x748, 1), (0x850, 0x11223344),
                                           (0x8000000000000030, 0x3f),
                                           (0x8000000000000088, 2)])])
    if len(r1) != 448 + 8 + len(pairs) * 16:
        print('FAIL: --s3d record length %d, expected %d'
              % (len(r1), 448 + 8 + len(pairs) * 16))
        ok = False
    elif struct.unpack_from('<I', r1, 0)[0] != 0x32443353:
        print('FAIL: --s3d did not set the S3D2 magic')
        ok = False
    elif r1[4:448] != r0[4:448]:
        print('FAIL: --s3d changed the 448-byte TAJ1 body')
        ok = False
    else:
        n, res = struct.unpack_from('<II', r1, 448)
        tail = struct.unpack_from('<%dQ' % (2 * n), r1, 456)
        if (n, res) != (len(pairs), 0) or \
                list(tail) != [w for p in pairs for w in p]:
            print('FAIL: --s3d tail is %r, expected %r' % (tail, pairs))
            ok = False

    # --sta and --s3d must refuse to combine
    try:
        record(base + ['--sta', '0x2c=1', '--s3d', '0x748=1'])
        print('FAIL: --sta + --s3d did not assert')
        ok = False
    except AssertionError:
        pass

    print('s3d-check: %s (body identical, magic S3D2, tail as requested)'
          % ('ok' if ok else 'FAILED'))
    return 0 if ok else 1


R32_OFF, F32_OFF, F64_OFF = 8, 208, 272


def _find_block(mod, buf, first, count, lo=0x100, hi=0x500):
    """Find a PPP block (written at STREAM+0x100...) by its first word."""
    for off in range(lo, hi, 4):
        if struct.unpack_from('<I', buf.map, mod.STREAM + off)[0] == first:
            return struct.unpack_from('<%dI' % count, buf.map, mod.STREAM + off)
    return None


def rt_apple3_check(script):
    """Check --rt-apple3's TERMINATE0 and non-square clip/viewport block."""
    ok = True
    base = ['--frag-regs', '--geom', '--draw', '3', '--ppp', 'apple']

    mod, bos, rec, buf, _out = run_vector(script, base + ['--rt-apple3', '1080,1920'])
    r32 = struct.unpack_from('<8I', rec, R32_OFF)
    f32 = struct.unpack_from('<15I', rec, F32_OFF)
    f64 = struct.unpack_from('<19Q', rec, F64_OFF)
    want_ppp = ((1920 - 1) << 16) | (1080 - 1)          # PPP_SCREEN
    if (r32[3], r32[4], f32[8], f64[17]) != (want_ppp, 0x3b021, 0xc0010, 240):
        print('FAIL: --rt-apple3 macrotile regs %#x %#x %#x %#x'
              % (r32[3], r32[4], f32[8], f64[17]))
        ok = False

    want_term = ((1080 + 31) // 32 - 1) << 18 | ((1920 + 31) // 32 - 1)
    term = _find_block(mod, buf, 0x02000000, 3)
    if term != (0x02000000, want_term, 0):
        print('FAIL: --rt-apple3 TERMINATE0 block %r, expected %#x'
              % (term, want_term))
        ok = False

    clip = _find_block(mod, buf, 0xc00, 9)
    # translate X, scale X, translate Y, scale Y (Asahi cmdbuf.xml): the
    # 0d436f6 device fix; the old check still expected the pre-fix order
    exp = (0xc00, 33, 59, 540.0, 540.0, 960.0, -960.0, 0.0, 1.0)
    if clip is None or tuple(clip[:3]) != exp[:3] or \
            struct.unpack('<6f', struct.pack('<6I', *clip[3:])) != exp[3:]:
        print('FAIL: --rt-apple3 clip/viewport block %r' % (clip,))
        ok = False

    # --rt-apple2 alone must keep its old square clip and default TERMINATE0
    mod2, _, _, buf2, _ = run_vector(script, base + ['--rt-apple2', '1080,1920'])
    term2 = _find_block(mod2, buf2, 0x02000000, 3)
    clip2 = _find_block(mod2, buf2, 0xc00, 9)
    if term2 is None or term2[1] != 0x00040001:
        print('FAIL: --rt-apple2 TERMINATE0 changed: %r' % (term2,))
        ok = False
    if clip2 is None or tuple(clip2[:3]) != (0xc00, 1, 1):
        print('FAIL: --rt-apple2 clip changed: %r' % (clip2,))
        ok = False

    # an explicit --term wins over --rt-apple3
    mod3, _, _, buf3, _ = run_vector(script, base + ['--rt-apple3', '1080,1920',
                                                  '--term', '0x12345'])
    term3 = _find_block(mod3, buf3, 0x02000000, 3)
    if term3 is None or term3[1] != 0x12345:
        print('FAIL: --term did not win over --rt-apple3: %r' % (term3,))
        ok = False

    # the draw53 recipe `--rt W --rt-apple2 W,H` must also accept a W that is
    # not a multiple of 32 when an apple option derives the geometry
    try:
        mod4, _, _, buf4, _ = run_vector(script, base + ['--rt', '1080',
                                                      '--rt-apple3', '1080,1920'])
    except AssertionError as e:
        print('FAIL: --rt 1080 + --rt-apple3 asserted: %s' % (e,))
        ok = False
    else:
        clip4 = _find_block(mod4, buf4, 0xc00, 9)
        if clip4 is None or tuple(clip4[:3]) != (0xc00, 33, 59):
            print('FAIL: --rt 1080 --rt-apple3 clip %r' % (clip4,))
            ok = False

    print('rt-apple3-check: %s (TERM %s, clip 33x59, --rt-apple2 untouched)'
          % ('ok' if ok else 'FAILED', '%#x' % term[1] if term else '-'))
    return 0 if ok else 1


def imgbig_check(script):
    """Check --img-big's size-checked BO, the row-table FS and the plain --img path."""
    ok = True
    base = ['--frag-regs', '--geom', '--draw', '3', '--ppp', 'apple',
            '--frag-prog', '4']

    mod, bos, rec, buf, _out = run_vector(script, base + ['--img-big', '1080,1920', '--img-rowtab'])
    # 16 KiB pages; > 1 MiB is split into 1 MiB BOs at consecutive VAs
    # (draw67: one big BO faulted past its first 1 MiB)
    isz = (1080 * 1920 * 4 + 0x3fff) & ~0x3fff
    img0 = 0x8000400000
    big = sorted((b for b in bos if img0 <= b.addr < img0 + isz), key=lambda b: b.addr)
    want = [(img0 + o, min(0x100000, isz - o)) for o in range(0, isz, 0x100000)]
    if [(b.addr, b.size) for b in big] != want:
        print('FAIL: --img-big BOs %r' % ([(hex(b.addr), hex(b.size)) for b in bos],))
        ok = False
    elif (img0 & 0xffffffff) + 1080 * 1920 * 4 > 0x100000000:
        print('FAIL: --img-big base low word + offset carries')
        ok = False

    # the row table is in the main BO at +0x58000: H 32-bit low words, entry y
    # = IMG + y*W*4 (the full-screen FS never sees a >65 535 index)
    tab = struct.unpack_from('<4I', buf.map, 0x58000)
    if tab != (0x00400000, 0x00400000 + 1080 * 4, 0x00400000 + 2 * 1080 * 4,
               0x00400000 + 3 * 1080 * 4):
        print('FAIL: row table %r' % (tab,))
        ok = False

    # the old --img path must still get exactly one extra 1 MiB image BO
    _, bos2, _, _, _ = run_vector(script, base + ['--img', '64,80,81'])
    if len([b for b in bos2 if b.size == 0x100000]) != 2:
        print('FAIL: plain --img image BO changed (%d 1 MiB BOs)'
              % len([b for b in bos2 if b.size == 0x100000]))
        ok = False

    # the full-screen FS: one proven register-index store, base in r6:r7 (the
    # row base loaded from the table + the constant high word), data r3 and
    # index r0 = x; never a register above r7
    code = [b for b in bos if b.addr == 0x2c00000000][0].map
    lines, _ = disasm_mod.disassemble(bytes(code[0x2840:0x2840 + 0x7c0]))
    sts = [a for _, _, a in lines if a.split()[:1] == ['store']]
    if not (len(sts) == 1 and 'dr6' in sts[0] and 'r3' in sts[0]
            and 'r0.sx' in sts[0]):
        print('FAIL: --img-rowtab stores %r' % (sts,))
        ok = False
    if not any(a.startswith('load') and 'dr4' in a and 'r1' in a for _, _, a in lines):
        print('FAIL: --img-rowtab has no row-table load from dr4 index r1')
        ok = False
    if not any(a.startswith('mov') and a.endswith(', 128') for _, _, a in lines):
        print('FAIL: --img-rowtab has no mov r7, 0x80 high base word')
        ok = False
    regs = set()
    for _, _, a in lines:
        regs |= set(int(n) for n in re.findall(r'\br(\d+)\b', a))
    if regs and max(regs) > 7:
        print('FAIL: --img-rowtab uses r%d (the proven launch word allocates r0..r7)' % max(regs))
        ok = False
    for name, argv in VECTORS:
        if name.startswith('img-big') or name.startswith('ninth-img') or name == 'ninth-1080-a3':
            modv, bosv, recv, _, _ = run_vector(script, argv)
            cod = [b for b in bosv if b.addr == 0x2c00000000][0].map
            linesv, _ = disasm_mod.disassemble(bytes(cod[0x2840:0x2840 + 0x7c0]))
            sv = [a for _, _, a in linesv if a.split()[:1] == ['store']]
            if not (len(sv) == 1 and 'dr6' in sv[0] and 'r3' in sv[0]):
                print('FAIL: %s stores %r' % (name, sv))
                ok = False
    print('imgbig-check: %s (%#x B image in 1 MiB BOs at %#x, row table at buf+0x58000, one '
          'store %s, plain --img untouched)'
          % ('ok' if ok else 'FAILED', isz, 0x8000400000,
             sts[0] if sts else '-'))
    return 0 if ok else 1


def rt_apple2_check(script):
    """Check --rt-apple2's macrotile values against the kext 0x43f60 table."""
    ok = True

    def regs(argv):
        _, rec = digest_vector(script, argv)
        r32 = struct.unpack_from('<8I', rec, R32_OFF)
        f32 = struct.unpack_from('<15I', rec, F32_OFF)
        f64 = struct.unpack_from('<19Q', rec, F64_OFF)
        return r32, f32, f64

    base = ['--frag-regs', '--geom', '--draw', '3', '--ppp', 'apple']
    # (W, H, PPP_SCREEN, TE_SCREEN, TE_MTILE1, TE_MTILE2, stride, f32[8], f64[17])
    table = [
        (64, 64, 0x3f003f, 0x1001, 0x10100c, 0x10100c, 16, 0x40004, 20),
        (128, 128, 0x7f007f, 0x3003, 0x10100c, 0x10100c, 16, 0x40004, 20),
        (256, 256, 0xff00ff, 0x7007, 0x10100c, 0x10100c, 16, 0x40004, 20),
        (512, 512, 0x1ff01ff, 0xf00f, 0x10100c, 0x10100c, 16, 0x40004, 20),
        (1024, 1024, 0x3ff03ff, 0x1f01f, 0x202018, 0x202018, 64, 0x80008, 80),
        (1080, 1920, 0x77f0437, 0x3b021, 0x303024, 0x404030, 192, 0xc0010, 240),
    ]
    for W, H, ppp, te, mt1, mt2, stride, msz, rgn in table:
        r32, f32, f64 = regs(base + ['--rt-apple2', '%d,%d' % (W, H)])
        got = (r32[3], r32[4], r32[5], r32[6], r32[7], f32[8], f64[17])
        exp = (ppp, te, mt1, mt2, stride, msz, rgn)
        if got != exp:
            print('FAIL: --rt-apple2 %dx%d = %s, expected %s'
                  % (W, H, ' '.join('%#x' % v for v in got),
                     ' '.join('%#x' % v for v in exp)))
            ok = False
    # --r32/--f32 win over --rt-apple2 (applied later)
    r32, f32, f64 = regs(base + ['--rt-apple2', '1024,1024',
                                 '--r32', '7=99', '--f32', '8=0x1234'])
    if (r32[7], f32[8]) != (99, 0x1234):
        print('FAIL: overrides did not win over --rt-apple2: %#x/%#x'
              % (r32[7], f32[8]))
        ok = False
    print('rt-apple2-check: %s (6 sizes match kext 0x43f60, overrides win)'
          % ('ok' if ok else 'FAILED'))
    return 0 if ok else 1


def retired_check(script):
    """The retired probes must refuse loudly instead of looking usable (D3)."""
    ok = True
    base = ['--frag-regs', '--geom', '--draw', '3', '--ppp', 'apple',
            '--frag-prog', '4', '--img-big', '1024,768']
    cases = [
        ('--img-imm', base + ['--img-imm'], 'retired'),
        ('--img-ds 2', base + ['--img-ds', '2'], 'retired'),
        ('--img-da', base + ['--img-da'], 'retired'),
        ('large --img-big without --img-rowtab', base, '--img-rowtab'),
        ('--eot-pbe 3', ['--frag-regs', '--geom', '--draw', '3', '--ppp', 'apple',
                         '--frag-prog', '2', '--eot-pbe', '3'], 'retired'),
    ]
    for name, argv, want in cases:
        try:
            run_vector(script, argv)
        except (SystemExit, AssertionError) as e:
            msg = str(e)
            if want not in msg:
                print('FAIL: %s errored without %r: %s' % (name, want, msg[:100]))
                ok = False
        else:
            print('FAIL: %s ran instead of refusing' % name)
            ok = False
    print('retired-check: %s (%d retired probes refuse with a reason)'
          % ('ok' if ok else 'FAILED', len(cases)))
    return 0 if ok else 1


def trunc_check(script):
    """Self-test: main() cut after --dump must fail the new columns.

    The tenth round's damage was a main() that ended after the --dump loop:
    the record and the 1 MiB BO were unchanged, so the record/buf hashes
    passed while the post-render compute, the free-list check and every
    readback were gone.  With every BO hashed (the out BO carries the
    post-render compute's word) and stdout hashed, a truncated copy must
    differ.  The copy goes to a temp directory; the tracked file is never
    touched.
    """
    src = open(script).read()
    marker = "    if a.eot_store == 'flag':\n        print('EOT store word:"
    if marker not in src:
        print('trunc-check: FAILED (cannot find the --dump boundary in %s)' % script)
        return 1
    cut = src.index(marker)
    trunc = src[:cut] + ("    return res\n\n\n"
                         "if __name__ == '__main__':\n"
                         "    sys.exit(main())\n")
    tmpdir = tempfile.mkdtemp(prefix='g10p-trunc-', dir='/tmp/opencode')
    tpath = os.path.join(tmpdir, 'g10p-ta-trunc.py')
    try:
        with open(tpath, 'w') as f:
            f.write(trunc)
        name, argv = ('baseline', [
            '--frag-regs', '--frag-bufs', '16', '--bg-eot', '--progs', '--geom',
            '--r16-mtile', '--post-compute', '--vs0', '3',
            '--vs-pos', '-1.0,-1.0;1.0,-1.0;-1.0,1.0', '--draw', '3',
            '--vdm-state', '0x4800c040,2,4', '--ppp', 'apple'])
        full, _ = digest_vector(script, argv)
        cut_, _ = digest_vector(tpath, argv)
        same = [i for i in range(5) if full[i] == cut_[i]]
        diff = [i for i in range(5) if full[i] != cut_[i]]
        # record (0) and the 1 MiB main BO (1) are expected to stay equal;
        # every BO digest (3) and stdout (4) must catch the truncation.
        ok = 1 in same and 3 in diff and 4 in diff
        print('trunc-check: %s (%s; record/buf unchanged=%s, bos/stdout differ=%s)'
              % ('ok' if ok else 'FAILED', name,
                 all(i in same for i in (0, 1)),
                 all(i in diff for i in (3, 4))))
        if not ok:
            print('  full   %s' % (full,))
            print('  trunc  %s' % (cut_,))
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--script', default=DEFAULT_SCRIPT,
                    help='g10p-ta.py to load (default: %s)' % DEFAULT_SCRIPT)
    ap.add_argument('--r64-check', action='store_true',
                    help='also check the --r64 and --unit-size overrides')
    ap.add_argument('--taj2-check', action='store_true',
                    help='also check the --sta/--cmd (TAJ2) overrides')
    ap.add_argument('--s3d-check', action='store_true',
                    help='also check the --s3d (S3D2, fragment-command) overrides')
    ap.add_argument('--rt-apple2-check', action='store_true',
                    help='also check --rt-apple2 against the kext 0x43f60 table')
    ap.add_argument('--rt-apple3-check', action='store_true',
                    help='also check --rt-apple3 TERMINATE0 and its clip/viewport')
    ap.add_argument('--imgbig-check', action='store_true',
                    help='also check --img-big BO size/address and the old --img path')
    ap.add_argument('--retired-check', action='store_true',
                    help='also check that the retired probes (--img-imm, --img-ds 2, '\
                         '--img-da, --eot-pbe 3, a large --img-big without '\
                         '--img-rowtab) refuse with a reason')
    ap.add_argument('--bo-detail', action='store_true',
                    help='after each vector, print every BO (address, size, sha256) '
                         'and the captured stdout lines')
    ap.add_argument('--compare-base', default='',
                    help='D0 equivalence proof: also run every vector on this older '
                         'g10p-ta.py and require identical hashes except the named '
                         'intentional vectors (e.g. the 0d436f6 script)')
    ap.add_argument('--trunc-check', action='store_true',
                    help='self-test: a temp copy of --script whose main() ends after '
                         '--dump must differ in the bos/stdout columns (run it on the '
                         'reference file, never on the tracked script)')
    a = ap.parse_args()
    if not os.path.exists(a.script):
        raise SystemExit('no such script: %s' % a.script)

    sys.path.insert(0, HERE)       # g10p-uapi.py imports g10p_asm from tools/
    for name, argv in VECTORS:
        try:
            (rec, buf, outh, bosh, stdh), _ = digest_vector(a.script, argv)
            print('%-14s record=%s buf=%s out=%s bos=%s stdout=%s'
                  % (name, rec, buf, outh, bosh, stdh))
            if a.bo_detail:
                detail_vector(a.script, argv)
        except SystemExit as e:
            # vectors newer than the script under test (equivalence diffs
            # against an older base): report and keep going
            print('%-14s SKIP (%s)' % (name, str(e).strip()[:60] or 'option unknown'))
            if a.script == DEFAULT_SCRIPT:
                raise
    rc = 0
    if a.compare_base:
        rc |= compare_check(a.script, a.compare_base)

    if a.trunc_check:
        rc |= trunc_check(a.script)

    if a.r64_check:
        rc |= r64_check(a.script)
    if a.taj2_check:
        rc |= taj2_check(a.script)
    if a.s3d_check:
        rc |= s3d_check(a.script)
    if a.rt_apple2_check:
        rc |= rt_apple2_check(a.script)
    if a.rt_apple3_check:
        rc |= rt_apple3_check(a.script)
    if a.imgbig_check:
        rc |= imgbig_check(a.script)
    if a.retired_check:
        rc |= retired_check(a.script)
    return rc


if __name__ == '__main__':
    sys.exit(main())