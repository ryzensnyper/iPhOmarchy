#!/usr/bin/env python3
"""DEBUG (phone side): run many small compute jobs one after another on one
context, so the A11 driver's work and command rings (256 entries) wrap.

    g10p-ringwrap.py [-j JOBS] [-n THREADS] [--wait FILE]

With --wait, it runs half the jobs, then waits (VM and context kept open)
until FILE exists, then runs the rest: e.g. across a system suspend.

Job i stores 0x5a000000 | i to output slot i % 1024 and the host checks that
word after the fence. Stops at the first fence that does not signal, the first
wrong word, or a battery temperature of 37.0 C. Uses g10p-probe.py's job setup
(same as g10p-uapi.py); the clean module, no parameters.
"""
import argparse, glob, importlib.util, os, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location('probe', os.path.join(HERE, 'g10p-probe.py'))
P = importlib.util.module_from_spec(_s); _s.loader.exec_module(P)
U, A = P.U, P.A


def temp():
    for f in glob.glob('/sys/class/power_supply/*/temp'):
        return int(open(f).read())
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-j', type=int, default=600)
    ap.add_argument('-n', type=int, default=32)
    ap.add_argument('--wait')
    a = ap.parse_args()

    dev = U.Dev(U.render_node())
    H = U.heaps(dev)
    usc, gen = H[U.HEAP_USC_CODE][0], H[U.HEAP_GENERAL][0]
    vm = struct.unpack_from('<I', dev.ioctl(U.CREATE_VM_CONTEXT, bytes(8)))[0]
    code = U.BO(dev, vm, usc, U.PAGE)
    stream = U.BO(dev, vm, gen, U.PAGE)
    state = U.BO(dev, vm, gen + 0x4000, U.PAGE)
    out = U.BO(dev, vm, gen + 0x10000, U.PAGE)
    r = dev.ioctl(U.CREATE_CONTEXT, struct.pack('<IIiIQIIQ', U.CTX_TYPE_COMPUTE, 0, 0, 0, 0, 0, vm, 0))
    ctx = struct.unpack_from('<I', r, 12)[0]

    t0, worst = time.monotonic(), 0.0
    for i in range(a.j):
        if a.wait and i == a.j // 2:
            print('waiting for %s after %d jobs' % (a.wait, i), flush=True)
            while not os.path.exists(a.wait):
                time.sleep(0.5)
            print('resumed', flush=True)
        val, slot = 0x5a000000 | i, i % 1024
        body = (A.mov(4, val) + A.mov(8, slot) + A.store32(4, 2, 8) + A.wait(2)).hex()
        ms, err = P.run_kernel(dev, ctx, usc, code, stream, state, out, body, a.n, a.n)
        if ms is None:
            print('job %d: fence not signalled (%s)' % (i, err)); return 1
        worst = max(worst, ms)
        v = struct.unpack_from('<I', out.map, 4 * slot)[0]
        if v != val:
            print('job %d: slot %d = %#010x, expected %#010x' % (i, slot, v, val)); return 1
        if i % 32 == 31 or i in (254, 255, 256, 257):
            t = temp()
            print('job %d ok (%.1f ms, worst %.1f, battery %s)' % (i, ms, worst, t), flush=True)
            if t is None or t >= 370:
                print('stop: temperature %s' % t); return 2
    print('all %d jobs ok in %.1f s, worst %.1f ms' % (a.j, time.monotonic() - t0, worst))
    return 0


if __name__ == '__main__':
    sys.exit(main())
