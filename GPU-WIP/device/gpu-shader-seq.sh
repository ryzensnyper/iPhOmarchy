#!/bin/sh
# DEBUG (phone side): run G10P shader modes in order, stopping at the first
# job that doesn't complete or when the battery reaches 37.0 C.
# Usage: gpu-shader-seq.sh [-c] [-p CMD] [-f CMD] [-n] [-r] W1 X Y
#   -p CMD: the driver writes cache command CMD to RGX +0x18030 before each
#       job (module param g10p_host_preflush, e.g. 0x27); off at the end.
#   -c: give each job a zeroed, mapped CDM context buffer for RGX +0x14020
#       (module param g10p_cdm_ctx); the driver prints what landed there.
#   -f CMD: after each job the driver writes GPU cache command CMD to RGX
#       +0x18030 (module param g10p_host_flush, e.g. 0x17); off at the end.
#   -n: no-fault address space (module param g10p_nofault=1): unmapped GPU
#       VAs read/write a dummy page instead of faulting; the driver prints
#       what landed there ("dummy page ..."). Turned off again at the end.
#   -r: after a job that doesn't complete (a hang), try gpu-recover.sh
#       (reload, which PMGR-resets the GPU; null job; fault register; the
#       known-good 14B) and go on with the next mode only if it prints
#       RECOVERED; at most 2 recoveries per run. Without -r, a hang stops
#       the run (the GPU stays stuck until a reload or reboot).
# Arm the watchdog and load the module first; rmmod afterwards.
rec=0; left=0; nofault=0; nf=/sys/module/powervr/parameters/g10p_nofault
hf=/sys/module/powervr/parameters/g10p_host_flush; flush=0
cc=/sys/module/powervr/parameters/g10p_cdm_ctx; cdm=0
pf=/sys/module/powervr/parameters/g10p_host_preflush; pre=0
if [ "$1" = "-c" ]; then cdm=1; echo 1 > $cc || exit 1; echo "CDM context buffer on"; shift; fi
if [ "$1" = "-p" ]; then pre=$(($2)); echo $pre > $pf || exit 1; echo "host preflush $2 on"; shift 2; fi
if [ "$1" = "-f" ]; then flush=$(($2)); echo $flush > $hf || exit 1; echo "host flush $2 on"; shift 2; fi
if [ "$1" = "-n" ]; then nofault=1; echo 1 > $nf || exit 1; echo "no-fault address space on"; shift; fi
if [ "$1" = "-r" ]; then rec=1; left=2; shift; fi
trap 'echo 0 > $nf 2>/dev/null; echo 0 > $hf 2>/dev/null; echo 0 > $cc 2>/dev/null; echo 0 > $pf 2>/dev/null' EXIT
for m in "$@"; do
	t=$(sh /run/t/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
	echo "== 14$m (battery ${t:-?} x0.1 C)"
	if [ -z "$t" ] || [ "$t" -ge 370 ]; then echo "stop: temperature"; exit 2; fi
	c=$(echo "$m" | cut -c1)	# the driver prints the mode letter alone
	sh /run/t/gpu-shader14.sh "$m" > "/run/t/14$m.out" 2>&1
	grep -E "shader $c job|data page target|shader $c[0-9]*: va|dump $c: (fault|mmu|serv)|shader $c: dummy page|host flush $c|host preflush $c|shader $c: CDM context" "/run/t/14$m.out" | cut -c15-250
	grep "^oops" "/run/t/14$m.out"
	if ! grep -q "^oops: 0" "/run/t/14$m.out"; then echo "stop: errors"; exit 1; fi
	# the log tail overlaps earlier jobs: judge this mode by its last job line
	if ! grep "shader $c job [0-9]*:" "/run/t/14$m.out" | tail -1 | grep -q ": 0,"; then
		if [ "$rec" = 0 ] || [ "$left" = 0 ]; then echo "stop: 14$m did not complete"; exit 1; fi
		echo "14$m did not complete: recovering"
		left=$((left - 1))
		if ! sh /run/t/gpu-recover.sh; then echo "stop: recovery failed after 14$m"; exit 1; fi
		# the reload resets module parameters
		if [ "$nofault" = 1 ]; then echo 1 > $nf || exit 1; echo "no-fault address space on again"; fi
		if [ "$cdm" = 1 ]; then echo 1 > $cc || exit 1; echo "CDM context buffer on again"; fi
		if [ "$pre" != 0 ]; then echo $pre > $pf || exit 1; echo "host preflush on again"; fi
		if [ "$flush" != 0 ]; then echo $flush > $hf || exit 1; echo "host flush on again"; fi
	fi
done
echo "all done"
