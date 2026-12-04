#!/bin/sh
# DEBUG (phone side): ring-wrap test with the clean module: JOBS (default 600)
# compute jobs in a row on one context (g10p-ringwrap.py). Arm the watchdog
# and mask sleep first; rmmod afterwards.
T=/run/t
JOBS=${1:-600}
t=$(sh $T/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
if [ -z "$t" ] || [ "$t" -ge 365 ]; then echo "stop: temperature ${t:-?}"; exit 2; fi
sh $T/gpu-load-ko.sh 2>&1 | grep "insmod exit"
mk="gfxkf: ringwrap $JOBS $(cut -d' ' -f1 /proc/uptime)"; echo "$mk" > /dev/kmsg
echo "== $JOBS jobs (battery $t)"
timeout -k 5 $((60 + JOBS / 4)) python3 $T/g10p-ringwrap.py -j "$JOBS"; r=$?
e=$(dmesg | sed -n "/$mk/,\$p" | grep -ciE 'oops|BUG:|SError|Unhandled|Internal error|crashed|did not|timed out|failed')
dmesg | sed -n "/$mk/,\$p" | grep -iE 'powervr|apple' | tail -5
echo "exit $r, kernel errors $e"
timeout 30 rmmod powervr; echo "rmmod $?"
