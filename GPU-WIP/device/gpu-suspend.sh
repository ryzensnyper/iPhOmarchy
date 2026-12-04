#!/bin/sh
# DEBUG (phone side): system suspend (s2idle) with the GPU module loaded and
# a process holding a VM and context: 300 jobs, suspend, wake by the side
# button, 300 more jobs on the same context. Run detached (nohup); the log
# is /run/t/susp.log. This image has no Wi-Fi sleep unit and no powerd
# button-wake patch: unload brcmfmac and stop powerd around the sleep.
T=/run/t
t=$(sh $T/gpu-temp.sh | sed -n 's/.*temp \([0-9]*\).*/\1/p')
if [ -z "$t" ] || [ "$t" -ge 365 ]; then echo "stop: temperature ${t:-?}"; exit 2; fi
# the watchdog may keep counting through s2idle: off for this test
touch /run/wdt.stop; sleep 6
rm -f $T/resumed
sh $T/gpu-load-ko.sh 2>&1 | grep "insmod exit"
python3 $T/g10p-ringwrap.py -j 600 --wait $T/resumed > $T/susp-jobs.log 2>&1 &
p=$!
i=0; until grep -q waiting $T/susp-jobs.log || [ $i -ge 60 ]; do sleep 1; i=$((i+1)); done
tail -2 $T/susp-jobs.log
echo "runtime status before: $(cat /sys/bus/platform/drivers/powervr/*/power/runtime_status)"
systemctl stop omarchy-powerd
timeout 30 modprobe -r brcmfmac_wcc brcmfmac; echo "brcmfmac unload $?"
mk="gfxkf: suspend $(cut -d' ' -f1 /proc/uptime)"; echo "$mk" > /dev/kmsg
sync
echo "suspending at $(date +%T) (battery $t)"
w=/sys/devices/platform/soc/236000100.smc/macsmc-input/power/wakeup_count
echo "button wakeups before: $(cat $w)"
# powerd arms the wakeup-event check with its own saved count: re-arm it
# with the current one, or an event since then fails the write (EBUSY)
cat /sys/power/wakeup_count > /sys/power/wakeup_count
echo mem > /sys/power/state; echo "state write $? at $(date +%T)"
echo "button wakeups after: $(cat $w)"
touch $T/resumed
timeout -k 5 300 sh -c "while kill -0 $p 2>/dev/null; do sleep 1; done"
wait $p; echo "jobs exit $?"; tail -2 $T/susp-jobs.log
e=$(dmesg | sed -n "/$mk/,\$p" | grep -E 'powervr|pvr|apple-gpu' |
	grep -ciE 'fault|oops|BUG:|SError|timed out|failed|error|hang')
echo "gpu error lines $e"
dmesg | sed -n "/$mk/,\$p" | grep -E 'PM: suspend|powervr' | tail -8
dmesg | sed -n "/$mk/,\$p" | grep -iE 'oops|BUG:|SError|Internal error' | head -3
timeout 30 rmmod powervr; echo "rmmod $?"
timeout 30 modprobe brcmfmac; echo "brcmfmac load $?"
systemctl start omarchy-powerd; echo "powerd $(systemctl is-active omarchy-powerd)"
echo done
