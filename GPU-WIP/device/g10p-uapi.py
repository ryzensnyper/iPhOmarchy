#!/usr/bin/env python3
"""DEBUG (phone side): a G10P compute job through the powervr uAPI only,
the way Mesa would submit it: its own VM, buffers in powervr's heaps, a
compute context, DRM_IOCTL_PVR_SUBMIT_JOBS and a syncobj fence.

    g10p-uapi.py [-n THREADS] [-t TG] [--op 0|1] [--cmd-len N]

The clean driver (pr/t8015-gpu-compute) needs nothing more; the DEBUG one
needs g10p_code_base=0x2c00000000 and g10p_vm_switch=1.

USC heap +0x0:      ESL program (LoadShader of +0x40, stop)
         +0x40:     the add kernel (g10p_asm.add_kernel)
general  +0x0:      CDM record + end
         +0x4000:   context state (unused by the G10P firmware)
         +0x10000:  in[], out[], copy[]
"""
import argparse, ctypes, fcntl, mmap, os, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import g10p_asm as A

PAGE = 0x4000


def IOC(d, nr, size):
    return d << 30 | size << 16 | ord('d') << 8 | nr


IOW, IOWR = 1, 3
PVR = 0x40
DEV_QUERY = IOWR, PVR + 0x00, 16
CREATE_BO = IOWR, PVR + 0x01, 24
GET_BO_MMAP_OFFSET = IOWR, PVR + 0x02, 16
CREATE_VM_CONTEXT = IOWR, PVR + 0x03, 8
VM_MAP = IOW, PVR + 0x05, 40
CREATE_CONTEXT = IOWR, PVR + 0x07, 40
SUBMIT_JOBS = IOW, PVR + 0x0d, 16
SYNCOBJ_CREATE = IOWR, 0xbf, 8
SYNCOBJ_WAIT = IOWR, 0xc3, 40

BO_BYPASS_DEVICE_CACHE, BO_ALLOW_CPU_USERSPACE_ACCESS = 1 << 0, 1 << 2
HEAP_GENERAL, HEAP_USC_CODE, HEAP_COUNT = 0, 2, 6
QUERY_HEAP_INFO = 4
CTX_TYPE_COMPUTE, JOB_TYPE_COMPUTE = 1, 2
SYNC_SIGNAL = 1 << 31


class Dev:
    def __init__(self, path):
        self.fd = os.open(path, os.O_RDWR)

    def ioctl(self, req, buf):
        b = bytearray(buf)
        fcntl.ioctl(self.fd, IOC(req[0], req[1], req[2]), b, True)
        return bytes(b)


def render_node():
    for n in sorted(os.listdir('/sys/class/drm')):
        if n.startswith('renderD'):
            drv = os.path.realpath('/sys/class/drm/%s/device/driver' % n)
            if drv.endswith('/powervr'):
                return '/dev/dri/' + n
    raise SystemExit('no powervr render node')


def heaps(dev):
    arr = ctypes.create_string_buffer(24 * HEAP_COUNT)
    info = struct.pack('<IIQ', 24, HEAP_COUNT, ctypes.addressof(arr))
    ibuf = ctypes.create_string_buffer(info, len(info))
    dev.ioctl(DEV_QUERY, struct.pack('<IIQ', QUERY_HEAP_INFO, len(info), ctypes.addressof(ibuf)))
    return [struct.unpack_from('<QQII', arr.raw, 24 * i)[:2] for i in range(HEAP_COUNT)]


class BO:
    def __init__(self, dev, vm, addr, size):
        r = dev.ioctl(CREATE_BO, struct.pack('<QIIQ', size, 0, 0,
                                             BO_ALLOW_CPU_USERSPACE_ACCESS | BO_BYPASS_DEVICE_CACHE))
        self.handle = struct.unpack_from('<I', r, 8)[0]
        r = dev.ioctl(GET_BO_MMAP_OFFSET, struct.pack('<IIQ', self.handle, 0, 0))
        off = struct.unpack_from('<Q', r, 8)[0]
        self.map = mmap.mmap(dev.fd, size, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE,
                             offset=off)
        self.map[:] = bytes(size)
        dev.ioctl(VM_MAP, struct.pack('<IIQIIQQ', vm, 0, addr, self.handle, 0, 0, size))
        self.addr, self.size = addr, size


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('-n', type=int, default=4096)
    ap.add_argument('-t', type=int, default=64)
    ap.add_argument('--op', type=int, default=0, choices=(0, 1))
    ap.add_argument('--cmd-len', type=int, default=36,
                    help='compute command stream length (36 on the A10 feature set)')
    a = ap.parse_args()
    n, chunks = a.n, 2

    dev = Dev(render_node())
    H = heaps(dev)
    usc, gen = H[HEAP_USC_CODE][0], H[HEAP_GENERAL][0]
    try:    # the DEBUG driver's parameter; the clean driver fixes it at the USC heap
        cb = int(open('/sys/module/powervr/parameters/g10p_code_base').read())
    except FileNotFoundError:
        cb = usc
    print('g10p-uapi: USC heap %#x, general %#x, g10p_code_base %#x' % (usc, gen, cb))
    if cb != usc:
        raise SystemExit('load the module with g10p_code_base=%#x' % usc)

    vm = struct.unpack_from('<I', dev.ioctl(CREATE_VM_CONTEXT, bytes(8)))[0]
    code = BO(dev, vm, usc, PAGE)
    stream = BO(dev, vm, gen, PAGE)
    state = BO(dev, vm, gen + 0x4000, PAGE)
    region = (n * 4 + 0x3fff) & ~0x3fff
    data = BO(dev, vm, gen + 0x10000, 3 * region)

    inp = [((i * 0x9e3779b1) ^ 0x5a5a1234) & 0xffffffff for i in range(n)]
    data.map[0:4 * n] = struct.pack('<%dI' % n, *inp)
    data.map[region:3 * region] = b'\xee' * (2 * region)
    kva = data.addr
    k = A.add_kernel(kva, kva + region, kva + 2 * region, a.op)
    ls = 0x1001f | ((usc + 0x40) & 0xffffffff) >> 6 << 38
    ls = (ls & ~0xf0) | chunks << 4
    code.map[0:10] = struct.pack('<QH', ls, 0x0108)
    code.map[0x40:0x40 + len(k)] = k

    rec = [3, (usc & 0xffffffff) | 4 * chunks, n, 1, 1, a.t, 1, 1]
    stream.map[0:36] = struct.pack('<9I', *rec, 0x80000000)

    r = dev.ioctl(CREATE_CONTEXT, struct.pack('<IIiIQIIQ', CTX_TYPE_COMPUTE, 0, 0, 0, 0, 0, vm, 0))
    ctx = struct.unpack_from('<I', r, 12)[0]

    cmd = bytearray(a.cmd_len)
    struct.pack_into('<II', cmd, 0, a.cmd_len, 0)
    struct.pack_into('<QQ', cmd, 16, stream.addr, state.addr)
    cmdbuf = ctypes.create_string_buffer(bytes(cmd), len(cmd))
    so = struct.unpack_from('<I', dev.ioctl(SYNCOBJ_CREATE, bytes(8)))[0]
    sync = ctypes.create_string_buffer(struct.pack('<IIQ', so, SYNC_SIGNAL, 0), 16)
    job = ctypes.create_string_buffer(struct.pack('<IIIIQIIQII', JOB_TYPE_COMPUTE, ctx, 0, len(cmd),
                                                  ctypes.addressof(cmdbuf), 16, 1,
                                                  ctypes.addressof(sync), 0, 0), 48)
    t0 = time.monotonic()
    dev.ioctl(SUBMIT_JOBS, struct.pack('<IIQ', 48, 1, ctypes.addressof(job)))
    hs = ctypes.c_uint32(so)
    deadline = time.clock_gettime_ns(time.CLOCK_MONOTONIC) + 5_000_000_000
    try:
        dev.ioctl(SYNCOBJ_WAIT, struct.pack('<QqIIIIQ', ctypes.addressof(hs), deadline, 1, 0, 0, 0, 0))
        print('fence signalled after %.1f ms' % ((time.monotonic() - t0) * 1e3))
    except OSError as e:
        print('fence: not signalled (%s)' % e)

    o = struct.unpack_from('<%dI' % n, data.map, region)
    c = struct.unpack_from('<%dI' % n, data.map, 2 * region)
    want = [((3 * x + 5) if a.op else (x + 1)) & 0xffffffff for x in inp]
    bad = [i for i in range(n) if o[i] != want[i] or c[i] != inp[i]]
    beyond = sum(1 for i in range(n, region // 4)
                 if struct.unpack_from('<I', data.map, region + 4 * i)[0] != 0xeeeeeeee)
    print('g10p-uapi: %d threads, tg %d, op %d: %d correct, %d wrong, %d stray'
          % (n, a.t, a.op, n - len(bad), len(bad), beyond))
    for i in bad[:5]:
        print('  word %d: in %#010x out %#010x (want %#010x) copy %#010x' % (i, inp[i], o[i], want[i], c[i]))
    return 0 if not bad and not beyond else 1


if __name__ == '__main__':
    sys.exit(main())
