#!/bin/sh
# DEBUG (phone side): Phase 1.3 checks, one module load per part.
#  1. idle cycles: 32 jobs, 3 s idle (runtime PM powers the GPU off and the
#     next job boots the firmware again), ten times, at perf state 1
#  2. 2000 jobs at perf state 2 (the A11's fastest)
#  3. two processes at once, each its own VM and context, 2000 jobs each,
#     at perf state 1 (last: the likeliest to hang)
# Arm the watchdog and mask sleep first. Stops on temperature or any error.
T=/run/t
temp() { sh $T/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p'; }
gate() {
	t=$(temp)
	if [ -z "$t" ] || [ "$t" -ge 365 ]; then echo "stop: temperature ${t:-?}"; exit 2; fi
}
errs() {
	dmesg | sed -n "/$mk/,\$p" | grep -v gfxkf |
		grep -ciE 'fault|oops|BUG:|SError|Unhandled|Internal error|crashed|did not|timed out|failed'
}
status() { cat /sys/bus/platform/drivers/powervr/*/power/runtime_status 2>/dev/null; }
load() {
	GPU_KO_ARGS="$1" sh $T/gpu-load-ko.sh 2>&1 | grep "insmod exit"
	mk="gfxkf: p13 $2 $(cut -d' ' -f1 /proc/uptime)"; echo "$mk" > /dev/kmsg
}
unload() { timeout 30 rmmod powervr; echo "rmmod $?"; }

gate; echo "== 1: idle cycles (battery $t)"
load "" idle
for i in 1 2 3 4 5 6 7 8 9 10; do
	timeout -k 5 60 python3 $T/g10p-ringwrap.py -j 32 | tail -1 | sed "s/^/cycle $i: /"
	sleep 3; echo "  after 3 s idle: $(status)"
done
e=$(errs); echo "errors $e"; unload
[ "$e" -eq 0 ] || exit 1

gate; echo "== 2: perf state 2 (battery $t)"
load "apple_perf_state=2" perf2
timeout -k 5 600 python3 $T/g10p-ringwrap.py -j 2000 | tail -2
e=$(errs); echo "errors $e, battery $(temp)"; unload
[ "$e" -eq 0 ] || exit 1

gate; echo "== 3: two processes (battery $t)"
load "" twoproc
timeout -k 5 900 python3 $T/g10p-ringwrap.py -j 2000 > /run/p13a.log 2>&1 &
a=$!
timeout -k 5 900 python3 $T/g10p-ringwrap.py -j 2000 > /run/p13b.log 2>&1 &
b=$!
wait $a; ra=$?; wait $b; rb=$?
echo "A exit $ra: $(tail -1 /run/p13a.log)"; echo "B exit $rb: $(tail -1 /run/p13b.log)"
e=$(errs); echo "errors $e, battery $(temp)"
dmesg | sed -n "/$mk/,\$p" | grep -iE 'powervr|apple' | tail -6
unload
