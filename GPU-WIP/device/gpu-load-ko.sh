#!/bin/sh
# DEBUG (phone side): load the pushed /run/powervr.ko at the lowest power state.
echo -n /run/gfxfw > /sys/module/firmware_class/parameters/path
echo "gfxkf: setup" > /dev/kmsg
# The installed system autoloads its own powervr at boot; without the RAM-only
# firmware its probe fails (-ENOENT) and it binds nothing, but it blocks insmod.
if grep -q '^powervr ' /proc/modules; then
    timeout 30 rmmod powervr; echo "rmmod old powervr exit $?"
fi
timeout 30 modprobe -a drm_gpuvm drm_exec gpu_sched
# GPU_KO_ARGS: extra DEBUG module parameters, e.g. "g10p_pte_clear=8" (map
# without SLC bypass); export it so gpu-recover.sh's reload keeps it.
# shellcheck disable=SC2086
timeout 60 insmod /run/powervr.ko apple_perf_state=1 $GPU_KO_ARGS; echo "insmod exit $? (args: ${GPU_KO_ARGS:-none})"
sleep 2
dmesg | sed -n '/gfxkf: setup/,$p' | grep -E 'powervr|drm' | tail -3
