#!/bin/sh
# DEBUG (phone side): G10P single-instruction probes (g10p-probe.py), one
# kernel per job, safest first ('ounk' probes are last). Arm the watchdog
# first; mask sleep. Needs /run/t/probes.json (made offline by
# tools/g10p_isa/probe_gen.py; never committed). Stops at the first unsignalled
# fence, a kernel error, or 36.5 C; rmmod afterwards.
T=/run/t
sh $T/gpu-load-ko.sh 2>&1 | grep "insmod exit"
nk=$(python3 -c "import json; print(len(json.load(open('$T/probes.json'))['kernels']))")
k=0; rc=0
while [ $k -lt $nk ]; do
	t=$(sh $T/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
	if [ -z "$t" ] || [ "$t" -ge 365 ]; then echo "stop: temperature ${t:-?}"; rc=2; break; fi
	mk="gfxkf: probe $k $(cut -d' ' -f1 /proc/uptime)"; echo "$mk" > /dev/kmsg
	echo "== kernel $k (battery $t)"
	timeout -k 5 30 python3 $T/g10p-probe.py $T/probes.json -k $k; r=$?
	e=$(dmesg | sed -n "/$mk/,\$p" | grep -ciE 'oops|BUG:|SError|Unhandled|Internal error|crashed|did not|timed out|failed')
	if [ $r -ne 0 ] || [ "$e" -ne 0 ]; then echo "stop: exit $r, kernel errors $e"; rc=1; break; fi
	k=$((k + 1))
done
timeout 30 rmmod powervr; echo "rmmod $?"
exit $rc
