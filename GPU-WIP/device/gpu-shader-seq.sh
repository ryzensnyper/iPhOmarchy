#!/bin/sh
# DEBUG (phone side): run G10P shader modes in order, stopping at the first
# job that doesn't complete or when the battery reaches 37.0 C.
# Usage: gpu-shader-seq.sh [-r] W1 X Y
#   -r: after a job that doesn't complete (a hang), try gpu-recover.sh
#       (reload, which PMGR-resets the GPU; null job; fault register; the
#       known-good 14L6) and go on with the next mode only if it prints
#       RECOVERED; at most 2 recoveries per run. Without -r, a hang stops
#       the run (the GPU stays stuck until a reload or reboot).
# Arm the watchdog and load the module first; rmmod afterwards.
rec=0; left=0
if [ "$1" = "-r" ]; then rec=1; left=2; shift; fi
for m in "$@"; do
	t=$(sh /run/t/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
	echo "== 14$m (battery ${t:-?} x0.1 C)"
	if [ -z "$t" ] || [ "$t" -ge 370 ]; then echo "stop: temperature"; exit 2; fi
	c=$(echo "$m" | cut -c1)	# the driver prints the mode letter alone
	sh /run/t/gpu-shader14.sh "$m" > "/run/t/14$m.out" 2>&1
	grep -E "shader $c job|data page target|shader $c[0-9]*: va|dump $c: (fault|mmu|serv)" "/run/t/14$m.out" | cut -c15-250
	grep "^oops" "/run/t/14$m.out"
	if ! grep -q "^oops: 0" "/run/t/14$m.out"; then echo "stop: errors"; exit 1; fi
	if ! grep -q "shader $c job [0-9]*: 0," "/run/t/14$m.out"; then
		if [ "$rec" = 0 ] || [ "$left" = 0 ]; then echo "stop: 14$m did not complete"; exit 1; fi
		echo "14$m did not complete: recovering"
		left=$((left - 1))
		if ! sh /run/t/gpu-recover.sh; then echo "stop: recovery failed after 14$m"; exit 1; fi
	fi
done
echo "all done"
