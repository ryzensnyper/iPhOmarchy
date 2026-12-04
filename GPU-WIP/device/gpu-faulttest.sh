#!/bin/sh
# DEBUG (phone side): MMU-fault reporting. 5000 checked jobs first (no false
# fault may show), then the faulting job and 32 jobs after it (last: it
# faults on purpose). Arm the watchdog and mask sleep first; rmmod afterwards.
T=/run/t
t=$(sh $T/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
if [ -z "$t" ] || [ "$t" -ge 365 ]; then echo "stop: temperature ${t:-?}"; exit 2; fi
sh $T/gpu-load-ko.sh 2>&1 | grep "insmod exit"
mk="gfxkf: ftest $(cut -d' ' -f1 /proc/uptime)"; echo "$mk" > /dev/kmsg
echo "== 5000 jobs (battery $t)"
timeout -k 5 1400 python3 $T/g10p-ringwrap.py -j 5000 | tail -2; r=$?
e=$(dmesg | sed -n "/$mk/,\$p" | grep -v gfxkf | grep -ciE 'fault|oops|BUG:|SError|timed out|failed')
echo "ring exit $r, fault/error lines $e"
if [ "$e" -eq 0 ]; then
	echo "== fault job"
	timeout -k 5 120 python3 $T/g10p-faultjob.py; echo "fault exit $?"
fi
dmesg | sed -n "/$mk/,\$p" | grep -iE 'powervr|apple' | tail -14
timeout 30 rmmod powervr; echo "rmmod $?"
