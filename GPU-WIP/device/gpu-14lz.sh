#!/bin/sh
# DEBUG (phone side): 14Lz configurations, safest first. Load the module and
# arm the watchdog first; rmmod afterwards. Each line: threads, threadgroup
# size, op (0: out = in + 1, 1: out = 3 * in + 5). Stops at the first job
# that doesn't complete (gpu-shader-seq.sh -r recovers it) or at 36.5 C.
M=/sys/module/powervr/parameters
trap 'echo 1024 > $M/g10p_big_n; echo 32 > $M/g10p_big_tg; echo 0 > $M/g10p_add_op' EXIT
for c in "32 32 0" "1024 32 0" "4096 32 0" "4096 64 0" "4096 256 0" "4096 64 1" "4096 1024 0"; do
	set -- $c
	t=$(sh /run/t/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
	if [ -z "$t" ] || [ "$t" -ge 365 ]; then echo "stop: temperature ${t:-?}"; exit 2; fi
	echo $1 > $M/g10p_big_n; echo $2 > $M/g10p_big_tg; echo $3 > $M/g10p_add_op
	echo "gfxkf: 14Lz $1 $2 $3" > /dev/kmsg
	sh /run/t/gpu-shader-seq.sh -f 0x40 -r Lz > /run/t/lz.out 2>&1
	echo "== n $1 tg $2 op $3 (battery $t): $(dmesg | sed -n "/gfxkf: 14Lz $1 $2 $3\$/,\$p" | grep -E 'shader L job|Lz: [0-9]+ of' | sed 's/.*g10p shader //' | tr '\n' ' ')"
	dmesg | sed -n "/gfxkf: 14Lz $1 $2 $3\$/,\$p" | grep 'Lz: word' | sed 's/.*g10p shader /   /' | head -3
	if grep -qE '^stop|did not' /run/t/lz.out; then grep -E '^stop|did not|RECOVER' /run/t/lz.out; exit 1; fi
done
echo "all done"
