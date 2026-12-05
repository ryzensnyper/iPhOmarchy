#!/bin/sh
# DEBUG (phone side): Phase 2.2 step 2, one real geometry job with a
# terminate-only control stream (g10p-ta.py), then compute jobs to check the
# firmware. Arm the watchdog and mask sleep first; rmmod afterwards.
T=/run/t
t=$(sh $T/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
if [ -z "$t" ] || [ "$t" -ge 365 ]; then echo "stop: temperature ${t:-?}"; exit 2; fi
sh $T/gpu-load-ko.sh 2>&1 | grep "insmod exit"
mk="gfxkf: ta $(cut -d' ' -f1 /proc/uptime)"; echo "$mk" > /dev/kmsg
echo "== compute before (battery $t)"
timeout -k 5 60 python3 $T/g10p-ringwrap.py -j 32 | tail -1
echo "== geometry job"
timeout -k 5 30 python3 $T/g10p-ta.py --dump $TA_ARGS; echo "ta exit $?"
dmesg | sed -n "/$mk/,\$p" | grep -E "g10p render: ta/5|g10p render: fragment|g10p render: record|g10p render: RGX|g10p render: unit state" | tail -56
echo "== compute after"
timeout -k 5 60 python3 $T/g10p-ringwrap.py -j 32 | tail -1
dmesg | sed -n "/$mk/,\$p" | grep -v "gfxkf\|g10p render: event" | grep -iE 'powervr|fault|oops|BUG:|SError' | tail -8
timeout 30 rmmod powervr; echo "rmmod $?"
