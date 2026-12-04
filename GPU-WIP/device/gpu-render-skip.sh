#!/bin/sh
# DEBUG (phone side): Phase 2.2 step 1, geometry and fragment skip jobs
# through debugfs apple_g10p_render (DEBUG module), each followed by
# compute jobs to check the firmware still runs. Arm the watchdog and mask
# sleep first; rmmod afterwards.
T=/run/t
t=$(sh $T/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
if [ -z "$t" ] || [ "$t" -ge 365 ]; then echo "stop: temperature ${t:-?}"; exit 2; fi
sh $T/gpu-load-ko.sh 2>&1 | grep "insmod exit"
f=$(ls /sys/kernel/debug/dri/*/apple_g10p_render 2>/dev/null | head -1)
[ -n "$f" ] || { echo "no apple_g10p_render"; timeout 30 rmmod powervr; exit 1; }
mk="gfxkf: rskip $(cut -d' ' -f1 /proc/uptime)"; echo "$mk" > /dev/kmsg
echo "== compute before (battery $t)"
timeout -k 5 60 python3 $T/g10p-ringwrap.py -j 32 | tail -1
for e in ${ORDER:-3d ta}; do
	echo "== $e skip job"
	timeout -k 5 15 sh -c "echo $e > $f"; echo "write exit $?"
	dmesg | sed -n "/$mk/,\$p" | grep -E "g10p render: [a-z0-9/]* skip|g10p render: record|r1[0-9]-|r0[0-9]-" | tail -4
	echo "== compute after $e"
	timeout -k 5 60 python3 $T/g10p-ringwrap.py -j 32 | tail -1
done
dmesg | sed -n "/$mk/,\$p" | grep -v gfxkf | grep -iE 'powervr|apple|fault|oops|BUG:|SError' | tail -12
timeout 30 rmmod powervr; echo "rmmod $?"
