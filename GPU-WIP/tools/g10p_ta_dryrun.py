#!/usr/bin/env python3
"""Dry-run harness for device/g10p-ta.py (no GPU, no debugfs, no /dev).

Loads g10p-ta.py, replaces the uAPI/debugfs layer with in-memory fakes, runs
main() for a fixed list of option vectors and prints a deterministic digest
of the TAJ1 record(s) it would write and of the 1 MiB buffer object. Use it
to prove that a change to g10p-ta.py leaves every existing option
byte-identical:

    python3 -I tools/g10p_ta_dryrun.py > /tmp/opencode/ta-new.txt
    git show HEAD:GPU-WIP/device/g10p-ta.py > /tmp/opencode/ta-old.py
    python3 -I tools/g10p_ta_dryrun.py --script /tmp/opencode/ta-old.py \\
        > /tmp/opencode/ta-old.txt
    diff -u /tmp/opencode/ta-old.txt /tmp/opencode/ta-new.txt

--r64-check additionally exercises the new register override and checks the
regs64 words in the record.

The harness never opens a device: Dev/BO/heaps/run_kernel/debugfs_file/
parameter_buffer and os.open/os.write are all replaced before main() runs.
"""
import argparse
import hashlib
import os
import struct
import sys
import types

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
]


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


def digest_vector(script, argv):
    mod = load_script(script)
    bos, fake_os = install_fakes(mod)
    saved = sys.argv
    sys.argv = ['g10p-ta.py'] + argv
    try:
        rc = mod.main()
    finally:
        sys.argv = saved
    if rc:
        raise SystemExit('main() returned %r for %r' % (rc, argv))
    buf = [b for b in bos if b.size == mod.BO_SIZE]
    if len(buf) != 1:
        raise SystemExit('expected one %#x-byte BO, got %d' % (mod.BO_SIZE, len(buf)))
    rec = b''.join(fake_os.written)
    return hashlib.sha256(rec).hexdigest(), hashlib.sha256(bytes(buf[0].map)).hexdigest(), rec


def r64_check(script):
    """Check that --r64 changes exactly the intended regs64 words."""
    ok = True

    def words(argv):
        _, _, rec = digest_vector(script, argv)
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
    _, _, r0 = digest_vector(script, base)
    _, _, r1 = digest_vector(script, base + ['--unit-size', '0x4000'])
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--script', default=DEFAULT_SCRIPT,
                    help='g10p-ta.py to load (default: %s)' % DEFAULT_SCRIPT)
    ap.add_argument('--r64-check', action='store_true',
                    help='also check the --r64 and --unit-size overrides')
    a = ap.parse_args()
    if not os.path.exists(a.script):
        raise SystemExit('no such script: %s' % a.script)

    sys.path.insert(0, HERE)       # g10p-uapi.py imports g10p_asm from tools/
    for name, argv in VECTORS:
        rec, buf, _ = digest_vector(a.script, argv)
        print('%-14s record=%s buf=%s' % (name, rec, buf))
    if a.r64_check:
        return r64_check(a.script)
    return 0


if __name__ == '__main__':
    sys.exit(main())
