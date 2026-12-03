#!/bin/sh
# DEBUG (phone side): the clean pr/t8015-gpu-compute module (no debugfs
# tests, no parameters): userspace compute jobs through the powervr uAPI.
# Arm the watchdog and mask sleep first; rmmod afterwards.
T=/run/t
sh $T/gpu-load-ko.sh 2>&1 | grep "insmod exit"
for c in "32 32 0" "1024 32 0" "4096 64 1" "4096 1024 0" "4096 256 1"; do
	set -- $c
	t=$(sh $T/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
	if [ -z "$t" ] || [ "$t" -ge 365 ]; then echo "stop: temperature ${t:-?}"; break; fi
	mk="gfxkf: clean $1 $2 $3 $(cut -d' ' -f1 /proc/uptime)"; echo "$mk" > /dev/kmsg
	echo "== n $1 tg $2 op $3 (battery $t)"
	timeout -k 5 30 python3 $T/g10p-uapi.py -n $1 -t $2 --op $3 | grep -v "USC heap"; r=$?
	e=$(dmesg | sed -n "/$mk/,\$p" | grep -ciE 'oops|BUG:|SError|Unhandled|Internal error|crashed|timed out|failed')
	dmesg | sed -n "/$mk/,\$p" | grep -iE 'powervr|apple' | tail -3
	if [ $r -ne 0 ] || [ "$e" -ne 0 ]; then echo "stop: exit $r, kernel errors $e"; break; fi
done
timeout 30 rmmod powervr; echo "rmmod $?"
