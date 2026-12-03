#!/usr/bin/env python3
"""DEBUG (phone side): run the single-instruction probe kernels made by
tools/g10p_isa/probe_gen.py, one job per kernel, through the powervr uAPI
(same setup as g10p-uapi.py). Each probe stores its result word to slot k
of the output buffer; slots start as 0xeeeeeeee.

    g10p-probe.py PROBES.json [-k FIRST[:LAST]] [-n THREADS]

Output: one line per probe, its operand text, inputs and result, and a JSON
copy of the results next to the manifest (PROBES.results.json). Stops at the
first job whose fence does not signal (that kernel's probes are the suspects).
"""
import argparse, importlib.util, json, os, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
_s = importlib.util.spec_from_file_location('uapi', os.path.join(HERE, 'g10p-uapi.py'))
U = importlib.util.module_from_spec(_s); _s.loader.exec_module(U)
A = U.A
import ctypes  # noqa: E402

MARK = 0xeeeeeeee


def run_kernel(dev, ctx, usc, code, stream, state, out, body, n, tg):
    k = A.addr(2, out.addr) + bytes.fromhex(body) + A.end()
    if 0x40 + len(k) > code.size:
        raise SystemExit('kernel too large (%d B)' % len(k))
    code.map[0x40:0x40 + len(k)] = k
    out.map[:] = struct.pack('<I', MARK) * (out.size // 4)
    chunks = 2
    ls = 0x1001f | ((usc + 0x40) & 0xffffffff) >> 6 << 38
    ls = (ls & ~0xf0) | chunks << 4
    code.map[0:10] = struct.pack('<QH', ls, 0x0108)
    rec = [3, (usc & 0xffffffff) | 4 * chunks, n, 1, 1, tg, 1, 1]
    stream.map[0:36] = struct.pack('<9I', *rec, 0x80000000)
    cmd = bytearray(36)
    struct.pack_into('<II', cmd, 0, 36, 0)
    struct.pack_into('<QQ', cmd, 16, stream.addr, state.addr)
    cmdbuf = ctypes.create_string_buffer(bytes(cmd), len(cmd))
    so = struct.unpack_from('<I', dev.ioctl(U.SYNCOBJ_CREATE, bytes(8)))[0]
    sync = ctypes.create_string_buffer(struct.pack('<IIQ', so, U.SYNC_SIGNAL, 0), 16)
    job = ctypes.create_string_buffer(struct.pack('<IIIIQIIQII', U.JOB_TYPE_COMPUTE, ctx, 0, len(cmd),
                                                  ctypes.addressof(cmdbuf), 16, 1,
                                                  ctypes.addressof(sync), 0, 0), 48)
    t0 = time.monotonic()
    dev.ioctl(U.SUBMIT_JOBS, struct.pack('<IIQ', 48, 1, ctypes.addressof(job)))
    hs = ctypes.c_uint32(so)
    deadline = time.clock_gettime_ns(time.CLOCK_MONOTONIC) + 5_000_000_000
    try:
        dev.ioctl(U.SYNCOBJ_WAIT, struct.pack('<QqIIIIQ', ctypes.addressof(hs), deadline, 1, 0, 0, 0, 0))
    except OSError as e:
        return None, str(e)
    return (time.monotonic() - t0) * 1e3, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('manifest')
    ap.add_argument('-k', default=None, help='kernel index or FIRST:LAST')
    ap.add_argument('-n', type=int, default=32)
    a = ap.parse_args()
    P = json.load(open(a.manifest))
    ks = list(range(len(P['kernels'])))
    if a.k:
        f, _, l = a.k.partition(':')
        ks = list(range(int(f), int(l or f) + 1))

    dev = U.Dev(U.render_node())
    H = U.heaps(dev)
    usc, gen = H[U.HEAP_USC_CODE][0], H[U.HEAP_GENERAL][0]
    try:
        cb = int(open('/sys/module/powervr/parameters/g10p_code_base').read())
    except FileNotFoundError:
        cb = usc
    if cb != usc:
        raise SystemExit('load the module with g10p_code_base=%#x' % usc)
    vm = struct.unpack_from('<I', dev.ioctl(U.CREATE_VM_CONTEXT, bytes(8)))[0]
    code = U.BO(dev, vm, usc, U.PAGE)
    stream = U.BO(dev, vm, gen, U.PAGE)
    state = U.BO(dev, vm, gen + 0x4000, U.PAGE)
    out = U.BO(dev, vm, gen + 0x10000, U.PAGE)
    r = dev.ioctl(U.CREATE_CONTEXT, struct.pack('<IIiIQIIQ', U.CTX_TYPE_COMPUTE, 0, 0, 0, 0, 0, vm, 0))
    ctx = struct.unpack_from('<I', r, 12)[0]

    res = []
    for ki in ks:
        K = P['kernels'][ki]
        ms, err = run_kernel(dev, ctx, usc, code, stream, state, out, K['body'], a.n, a.n)
        if ms is None:
            print('kernel %d: fence not signalled (%s); suspects:' % (ki, err))
            for p in K['probes']:
                print('   ', p['text'])
            json.dump(res, open(a.manifest.replace('.json', '') + '.results.json', 'w'), indent=1)
            return 1
        print('kernel %d: %.1f ms' % (ki, ms))
        for p in K['probes']:
            v = struct.unpack_from('<I', out.map, 4 * p['slot'])[0]
            tag = ' (not written)' if v == MARK else ' (unchanged)' if v == P['sentinel'] else ''
            fv = struct.unpack('<f', struct.pack('<I', v))[0]
            print('  %-6s %s  in %s -> %#010x %g%s' % (p['set'], p['text'], ' '.join(p['inputs']), v, fv, tag))
            res.append(dict(p, kernel=ki, result='%#x' % v))
    json.dump(res, open(a.manifest.replace('.json', '') + '.results.json', 'w'), indent=1)
    print('all done')
    return 0


if __name__ == '__main__':
    sys.exit(main())
