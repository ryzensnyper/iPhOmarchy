#!/bin/sh
# DEBUG (phone side): the minimal and proper compute paths, safest first.
# Arm the watchdog first; mask sleep. Loads the module twice:
#  1. defaults: apple_g10p_run (minimal path, automatic write-out), then the
#     VM-switch test (kernel VM, second VM, kernel VM);
#  2. g10p_code_base=0x2c00000000 g10p_vm_switch=1: apple_g10p_run at the
#     new code base, then one job through the powervr uAPI (g10p-uapi.py).
# Stops at the first failure, a kernel error or 36.5 C; rmmod after each.
T=/run/t
step() {
	t=$(sh $T/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
	if [ -z "$t" ] || [ "$t" -ge 365 ]; then echo "stop: temperature ${t:-?}"; exit 2; fi
	mk="gfxkf: proper $* $(cut -d' ' -f1 /proc/uptime)"; echo "$mk" > /dev/kmsg
	echo "== $* (battery $t)"
	timeout -k 5 30 "$@"; r=$?
	dmesg | sed -n "/$mk/,\$p" | grep -E 'g10p run|write-out|invalidation|Apple GPU job|did not' | sed 's/.*powervr [^:]*: /   /' | head -6
	e=$(dmesg | sed -n "/$mk/,\$p" | grep -ciE 'oops|BUG:|SError|Unhandled|Internal error|crashed')
	if [ $r -ne 0 ] || [ "$e" -ne 0 ]; then echo "stop: exit $r, kernel errors $e"; exit 1; fi
}
load() {
	GPU_KO_ARGS="$1" sh $T/gpu-load-ko.sh 2>&1 | grep "insmod exit"
	sh $T/gpu-null-compute.sh 2>&1 | grep "null compute job" | tail -1 | sed 's/.*: null/   null/'
}
unload() { timeout 30 rmmod powervr; echo "rmmod $?"; }

load ""
step python3 $T/g10p-run.py -n 32 -t 32
step python3 $T/g10p-run.py -n 4096 -t 64
step python3 $T/g10p-run.py -n 4096 -t 256 --op 1
step python3 $T/g10p-run.py -n 1024 -t 32 --vmtest
unload

load "g10p_code_base=0x2c00000000 g10p_vm_switch=1"
step python3 $T/g10p-run.py -n 1024 -t 32
step python3 $T/g10p-uapi.py -n 1024 -t 32
step python3 $T/g10p-uapi.py -n 4096 -t 64 --op 1
unload
echo "all done"
