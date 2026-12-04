#!/usr/bin/env python3
"""DEBUG (phone side): fault-reporting test. One compute job loads from an
unmapped GPU address (it faults and never finishes), then normal jobs check
that the driver reset the GPU and work goes on.

    g10p-faultjob.py [--after N]

Prints how long the faulting job's fence took (a fault caught from the
firmware's record ends it well before the 5 s job timeout) and the result of
N (default 32) checked jobs afterwards. The driver's report is in dmesg.
"""
import argparse, importlib.util, os, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location('probe', os.path.join(HERE, 'g10p-probe.py'))
P = importlib.util.module_from_spec(_s); _s.loader.exec_module(P)
U, A = P.U, P.A
UNMAPPED = 0x100000   # from the general heap base: nothing is mapped there


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--after', type=int, default=32)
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
    ctxs = [struct.unpack_from('<I', r, 12)[0]]

    def job(body):
        return P.run_kernel(dev, ctxs[-1], usc, code, stream, state, out, body.hex(), 32, 32)

    # one control job first: the setup works
    ms, err = job(A.mov(4, 0x11111111) + A.mov(8, 0) + A.store32(4, 2, 8) + A.wait(2))
    v = struct.unpack_from('<I', out.map, 0)[0]
    print('control: %s, word %#x' % ('%.1f ms' % ms if ms is not None else err, v))
    if v != 0x11111111:
        return 1

    va = gen + UNMAPPED
    print('fault job: load from %#x (unmapped)' % va, flush=True)
    t0 = time.monotonic()
    body = A.addr(10, va) + A.mov(8, 0) + A.load32(4, 10, 8) + A.wait(8)
    body += A.store32(4, 2, 8) + A.wait(2)
    ms, err = job(body)
    print('fault job: fence after %.2f s (%s)' % (time.monotonic() - t0, err or 'signalled'), flush=True)

    # The driver resets the GPU and the faulted context is banned (EIO on
    # its next submit): the next jobs go to a new context and must run.
    time.sleep(1)
    r = dev.ioctl(U.CREATE_CONTEXT, struct.pack('<IIiIQIIQ', U.CTX_TYPE_COMPUTE, 0, 0, 0, 0, 0, vm, 0))
    ctxs.append(struct.unpack_from('<I', r, 12)[0])
    bad = 0
    for i in range(a.after):
        val = 0x5b000000 | i
        ms, err = job(A.mov(4, val) + A.mov(8, i) + A.store32(4, 2, 8) + A.wait(2))
        v = struct.unpack_from('<I', out.map, 4 * i)[0]
        if ms is None or v != val:
            print('after job %d: %s, word %#x' % (i, err or 'signalled', v))
            bad += 1
            break
    print('after: %d jobs, %s' % (a.after, 'all ok' if not bad else 'FAILED'))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
