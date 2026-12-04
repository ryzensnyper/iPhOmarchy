#!/usr/bin/env python3
"""DEBUG (phone side): Phase 2.2 step 2, one real geometry (TA) job.

Holds a GPU VM open, runs one checked compute job in it (so the driver
switches the GPU to this VM), then hands the DEBUG module (debugfs
apple_g10p_render, "TAJ1" record) the register values of a geometry job
whose buffers all live in one mapped 1 MiB buffer object:

    +0x00000  VDM control stream: stream terminate (block type 6 << 29)
    +0x10000  PM macrotile list   (PM slot +0xa0)
    +0x20000  PM macrotile array  (PM slot +0xa8)
    +0x30000  PM VHEAP table      (PM slot +0xb0)
    +0x40000  per-unit buffers, 0x8000 apart (cmd +0x88)
    +0x70000  region headers      (regs64[2])
    +0x78000  tail pointers       (regs64[3])

Each buffer has its own offset, so a GPU fault's address names the field.
Reads back the job's result from dmesg (the driver logs it).

    g10p-ta.py [--zero-units] [--dump]
"""
import argparse, importlib.util, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
_s = importlib.util.spec_from_file_location('probe', os.path.join(HERE, 'g10p-probe.py'))
P = importlib.util.module_from_spec(_s); _s.loader.exec_module(P)
U, A = P.U, P.A

BO_OFF = 0x100000          # from the general heap base
BO_SIZE = 0x100000
STREAM, MLIST, MTILE, VHEAP, UNITS, RGN, TAIL = (0x0, 0x10000, 0x20000, 0x30000,
                                                0x40000, 0x70000, 0x78000)
UNIT_STRIDE, UNIT_SIZE = 0x8000, 1
TERMINATE = 6 << 29


def debugfs_file():
    root = '/sys/kernel/debug/dri'
    for d in sorted(os.listdir(root)):
        f = os.path.join(root, d, 'apple_g10p_render')
        if os.path.exists(f):
            return f
    raise SystemExit('no apple_g10p_render (DEBUG module not loaded?)')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--zero-units', action='store_true', help='leave the unit entries 0')
    ap.add_argument('--dump', action='store_true', help='print the buffers\' first words after')
    a = ap.parse_args()

    dev = U.Dev(U.render_node())
    H = U.heaps(dev)
    usc, gen = H[U.HEAP_USC_CODE][0], H[U.HEAP_GENERAL][0]
    vm = struct.unpack_from('<I', dev.ioctl(U.CREATE_VM_CONTEXT, bytes(8)))[0]
    code = U.BO(dev, vm, usc, U.PAGE)
    stream = U.BO(dev, vm, gen, U.PAGE)
    state = U.BO(dev, vm, gen + 0x4000, U.PAGE)
    out = U.BO(dev, vm, gen + 0x10000, U.PAGE)
    buf = U.BO(dev, vm, gen + BO_OFF, BO_SIZE)
    r = dev.ioctl(U.CREATE_CONTEXT, struct.pack('<IIiIQIIQ', U.CTX_TYPE_COMPUTE, 0, 0, 0, 0, 0, vm, 0))
    ctx = struct.unpack_from('<I', r, 12)[0]

    # control job: the VM works and is now the GPU's current one
    ms, err = P.run_kernel(dev, ctx, usc, code, stream, state, out,
                           (A.mov(4, 0x11111111) + A.mov(8, 0) + A.store32(4, 2, 8) + A.wait(2)).hex(),
                           32, 32)
    v = struct.unpack_from('<I', out.map, 0)[0]
    print('control: %s, word %#x' % ('%.1f ms' % ms if ms is not None else err, v), flush=True)
    if v != 0x11111111:
        return 1

    base = buf.addr
    struct.pack_into('<I', buf.map, STREAM, TERMINATE)
    regs32 = [0x20000, 0x88, 2, 0, 0, 0, 0, 0]
    regs64 = [0, 0x1e3ce5081e3ce508, base + RGN, base + TAIL, 0, 0, 0, 0, 1, 0, base + STREAM]
    units = [0, 0, 0] if a.zero_units else \
        [(base + UNITS + i * UNIT_STRIDE) | UNIT_SIZE << 1 | 1 for i in range(3)]
    rec = struct.pack('<II8I11Q3Q3Q', 0x314a4154, 0, *regs32, *regs64, *units,
                      base + MLIST, base + MTILE, base + VHEAP)
    assert len(rec) == 176
    print('geometry job: buffer %#x, stream %#x' % (base, base + STREAM), flush=True)
    f = debugfs_file()
    fd = os.open(f, os.O_WRONLY)
    try:
        os.write(fd, rec)
        print('geometry job: write ok', flush=True)
        res = 0
    except OSError as e:
        print('geometry job: write failed: %s' % e, flush=True)
        res = 1
    finally:
        os.close(fd)
    if a.dump:
        for name, off in (('stream', STREAM), ('mlist', MLIST), ('mtile', MTILE), ('vheap', VHEAP),
                          ('unit0', UNITS), ('regions', RGN), ('tails', TAIL)):
            w = struct.unpack_from('<8I', buf.map, off)
            print('  %-8s %s' % (name, ' '.join('%08x' % x for x in w)))
        nz = [i for i in range(0, BO_SIZE, 0x1000) if any(buf.map[i:i + 0x1000])]
        print('  non-zero 4 KiB pages: %s' % ' '.join('%#x' % i for i in nz[:40]))
    # an after-job compute check runs from the shell script
    return res


if __name__ == '__main__':
    sys.exit(main())
