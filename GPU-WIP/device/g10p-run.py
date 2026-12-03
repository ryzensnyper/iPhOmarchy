#!/usr/bin/env python3
"""DEBUG (phone side): run a G10P compute kernel through the driver's
minimal submit interface (debugfs apple_g10p_run) and check the result.

    g10p-run.py [-n THREADS] [-t TG] [--op 0|1] [--vm] [--vmtest]

--vm runs on the driver's second VM (flag 1) instead of the kernel VM;
--vmtest runs kernel VM, second VM, kernel VM with different inputs at the
same addresses: every run correct means the VM switch and its TLB
invalidation work.

Builds the add kernel with g10p_asm.py (next to this script): in[] at
buffer +0, out[] at +N*4 rounded to 16 KiB, copy[] after it; in[i] distinct
per word. Writes header + code + buffer, reads the buffer back, and checks
copy == in and out == in + 1 (op 0) or 3 * in + 5 (op 1).
Load the module and arm the watchdog first.
"""
import argparse, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import g10p_asm as A

RUN = '/sys/kernel/debug/dri/1/apple_g10p_run'
MAGIC, BUF_VA = 0x52303147, 0x1130000000


def run(code, buf, grid, tg, chunks=2, timeout_ms=2000, flags=0):
    hdr = struct.pack('<4I3I3I3I', MAGIC, 1, len(code), len(buf), *grid, *tg, chunks, timeout_ms,
                      flags)
    fd = os.open(RUN, os.O_RDWR)
    try:
        os.write(fd, hdr + code + buf)          # raises OSError on -ETIMEDOUT etc.
        os.lseek(fd, 0, os.SEEK_SET)
        out = b''
        while len(out) < len(buf):
            chunk = os.read(fd, len(buf) - len(out))
            if not chunk:
                break
            out += chunk
        return out
    finally:
        os.close(fd)


def one(n, tg, op, vm, seed):
    region = (n * 4 + 0x3fff) & ~0x3fff
    inp = [((i * 0x9e3779b1) ^ seed) & 0xffffffff for i in range(n)]
    buf = struct.pack('<%dI' % n, *inp) + bytes(region - 4 * n)
    buf += b'\xee' * (2 * region)
    code = A.add_kernel(BUF_VA, BUF_VA + region, BUF_VA + 2 * region, op)
    out = run(code, buf, (n, 1, 1), (tg, 1, 1), flags=1 if vm else 0)
    o = struct.unpack_from('<%dI' % n, out, region)
    c = struct.unpack_from('<%dI' % n, out, 2 * region)
    want = [((3 * x + 5) if op else (x + 1)) & 0xffffffff for x in inp]
    bad = [i for i in range(n) if o[i] != want[i] or c[i] != inp[i]]
    beyond = sum(1 for i in range(n, region // 4)
                 if struct.unpack_from('<I', out, region + 4 * i)[0] != 0xeeeeeeee)
    print('g10p-run: %s VM, %d threads, tg %d, op %d, %d bytes of code: %d correct, %d wrong, %d stray'
          % ('second' if vm else 'kernel', n, tg, op, len(code), n - len(bad), len(bad), beyond))
    for i in bad[:5]:
        print('  word %d: in %#010x out %#010x (want %#010x) copy %#010x' % (i, inp[i], o[i], want[i], c[i]))
    return not bad and not beyond


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-n', type=int, default=4096)
    ap.add_argument('-t', type=int, default=64)
    ap.add_argument('--op', type=int, default=0, choices=(0, 1))
    ap.add_argument('--vm', action='store_true')
    ap.add_argument('--vmtest', action='store_true')
    a = ap.parse_args()
    if not a.vmtest:
        return 0 if one(a.n, a.t, a.op, a.vm, 0x2468ace0) else 1
    for vm, seed in ((False, 0x11111111), (True, 0x22222222), (False, 0x33333333)):
        if not one(a.n, a.t, a.op, vm, seed):
            return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
