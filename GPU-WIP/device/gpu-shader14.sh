#!/bin/sh
# DEBUG (phone side): G10P shader test 14a/14b through debugfs. Usage: gpu-shader14.sh a|b
D=/sys/kernel/debug/dri/1
mount | grep -q debugfs || mount -t debugfs none /sys/kernel/debug
echo "gfxkf: shader 14$1" > /dev/kmsg
mk="gfxkf: shader 14$1 run $$ $(cut -d" " -f1 /proc/uptime)"; echo "$mk" > /dev/kmsg
timeout 20 sh -c "echo $1 > $D/apple_g10p_shader"; echo "trigger exit $?"
dmesg | sed -n "/gfxkf: shader 14$1/,\$p" | grep -vE 'wlan|brcmf' | tail -40
grep -E '^(compute|fault|fw_irq|runtime)' $D/apple_jobs
# count kernel errors since this run only (a firmware crash earlier in the
# boot, e.g. after a recovered hang, must not stop every later test)
echo "oops: $(dmesg | sed -n "/$mk/,\$p" | grep -ciE 'oops|BUG:|SError|Unhandled|Internal error|crashed')"
