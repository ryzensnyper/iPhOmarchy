#!/bin/sh
# DEBUG (phone side): G10P single-instruction probes (g10p-probe.py), one
# kernel per job, safest first ('ounk' probes are last). Arm the watchdog
# first; mask sleep. Needs /run/t/probes.json (made offline by
# tools/g10p_isa/probe_gen.py; never committed). Stops at the first unsignalled
# fence, a kernel error, or 36.5 C; rmmod afterwards.
T=/run/t
GPU_KO_ARGS="g10p_code_base=0x2c00000000 g10p_vm_switch=1" sh $T/gpu-load-ko.sh 2>&1 | grep "insmod exit"
sh $T/gpu-null-compute.sh 2>&1 | grep "null compute job" | tail -1
nk=$(python3 -c "import json; print(len(json.load(open('$T/probes.json'))['kernels']))")
k=0; rc=0
while [ $k -lt $nk ]; do
	t=$(sh $T/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
	if [ -z "$t" ] || [ "$t" -ge 365 ]; then echo "stop: temperature ${t:-?}"; rc=2; break; fi
	mk="gfxkf: probe $k $(cut -d' ' -f1 /proc/uptime)"; echo "$mk" > /dev/kmsg
	echo "== kernel $k (battery $t)"
	timeout -k 5 30 python3 $T/g10p-probe.py $T/probes.json -k $k; r=$?
	e=$(dmesg | sed -n "/$mk/,\$p" | grep -ciE 'oops|BUG:|SError|Unhandled|Internal error|crashed|did not')
	if [ $r -ne 0 ] || [ "$e" -ne 0 ]; then echo "stop: exit $r, kernel errors $e"; rc=1; break; fi
	k=$((k + 1))
done
timeout 30 rmmod powervr; echo "rmmod $?"
exit $rc
