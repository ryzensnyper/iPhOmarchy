#!/bin/sh
# DEBUG (phone side): run G10P shader modes in order, stopping at the first
# job that doesn't complete (a hang leaves the GPU stuck until reboot) or
# when the battery reaches 37.0 C. Usage: gpu-shader-seq.sh W1 X Y
# Arm the watchdog and load the module first; rmmod afterwards.
for m in "$@"; do
	t=$(sh /run/t/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
	echo "== 14$m (battery ${t:-?} x0.1 C)"
	if [ -z "$t" ] || [ "$t" -ge 370 ]; then echo "stop: temperature"; exit 2; fi
	c=$(echo "$m" | cut -c1)	# the driver prints the mode letter alone
	sh /run/t/gpu-shader14.sh "$m" > "/run/t/14$m.out" 2>&1
	grep -E "shader $c job|data page target|dump $c: (fault|mmu|serv)" "/run/t/14$m.out" | cut -c15-250
	grep "^oops" "/run/t/14$m.out"
	if ! grep -q "shader $c job [0-9]*: 0," "/run/t/14$m.out"; then echo "stop: 14$m did not complete"; exit 1; fi
	if ! grep -q "^oops: 0" "/run/t/14$m.out"; then echo "stop: errors"; exit 1; fi
done
echo "all completed"
