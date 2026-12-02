#!/bin/sh
# DEBUG (phone side): try to recover a hung GPU without a reboot.
#
# Every firmware boot (each insmod) pulses the PMGR reset of the GFX power
# domain (pvr_apple_t8015_reset()) and hands the firmware fresh init data,
# and rmmod works after a hung job. So unload, load again, and prove the GPU
# healthy before trusting it:
#   1. rmmod (must exit 0);
#   2. insmod at the lowest power state (must print "GFX firmware initialized");
#   3. a null compute job (must be "0, stamp 1, fault 0");
#   4. mode z: the MMU fault register must read 0;
#   5. shader 14b (a kernel that is only stop; it has passed on every boot.
#      14B/14B2, move + if + loop, hang even on a fresh boot: no
#      memory access) must complete. (14L6 was dropped: its one success
#      didn't reproduce after a reload on 12-03.)
# Prints "RECOVERED" and exits 0 only if every step passes; otherwise
# "NOT RECOVERED: <step>" and exits 1: then reboot as before.
# The watchdog stays armed throughout; arm it before the first load.
D=/sys/kernel/debug/dri/1
fail() { echo "NOT RECOVERED: $1"; exit 1; }
oops0=$(dmesg | grep -ciE 'oops|BUG:|SError|Unhandled|Internal error|crashed')
t=$(sh /run/t/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
echo "recover: battery ${t:-?} x0.1 C"
[ -n "$t" ] && [ "$t" -lt 370 ] || fail "temperature"

echo "gfxkf: recover" > /dev/kmsg
timeout 30 rmmod powervr; r=$?
echo "recover: rmmod exit $r"
[ "$r" = 0 ] || fail "rmmod"
sh /run/t/gpu-load-ko.sh > /run/t/recover-load.out 2>&1
grep -q "insmod exit 0" /run/t/recover-load.out || fail "insmod"
dmesg | sed -n '/gfxkf: recover/,$p' | grep -q "GFX firmware initialized" || fail "firmware init"
echo "recover: firmware initialized"

sh /run/t/gpu-null-compute.sh > /run/t/recover-null.out 2>&1
grep "null compute job" /run/t/recover-null.out | tail -1 | cut -c15-200
grep -q "null compute job 1: 0, stamp 1, fault 0" /run/t/recover-null.out || fail "null job"

sh /run/t/gpu-shader14.sh z > /run/t/recover-z.out 2>&1
grep "dump z: mmu" /run/t/recover-z.out | cut -c15-200
grep -q "dump z: mmu fault 0x0," /run/t/recover-z.out || fail "MMU fault register"

sh /run/t/gpu-shader14.sh b > /run/t/recover-B.out 2>&1
grep "shader b job" /run/t/recover-B.out | cut -c15-200
grep -q "shader b job [0-9]*: 0," /run/t/recover-B.out || fail "shader 14b"

oops1=$(dmesg | grep -ciE 'oops|BUG:|SError|Unhandled|Internal error|crashed')
[ "$oops1" = "$oops0" ] || fail "kernel errors during recovery"
echo "RECOVERED"
