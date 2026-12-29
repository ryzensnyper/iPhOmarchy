#!/bin/sh
# A11 (D21) Tier 1 power tuning:
# - PCIe ASPM powersupersave (enables L1.1/L1.2 + ClockPM on BCM4357 Wi-Fi)
# - AC vs Battery CPU P-core cap & schedutil rate_limit_us tuning
# - Ensure Wi-Fi power save stays enabled

[ -w /sys/module/pcie_aspm/parameters/policy ] && \
    echo powersupersave > /sys/module/pcie_aspm/parameters/policy 2>/dev/null || true

online=$(cat /sys/class/power_supply/macsmc-ac/online 2>/dev/null || echo 1)
if [ "$online" = "0" ]; then
    p_max=1812000
    e_rate=20000
    p_rate=25000
    usb_wake=disabled
else
    p_max=2304000
    e_rate=10000
    p_rate=10000
    usb_wake=enabled
fi

# Drop USB wakeup while unplugged so GENPD_FLAG_ACTIVE_WAKEUP lets
# ps_usb2dev/ps_usbctlreg/ps_usb power off during s2idle.
[ -w /sys/devices/platform/soc/230000000.bus/230100000.usbdev/power/wakeup ] && \
    echo "$usb_wake" > /sys/devices/platform/soc/230000000.bus/230100000.usbdev/power/wakeup 2>/dev/null || true

for c in 0 1 2 3; do
    f="/sys/devices/system/cpu/cpu${c}/cpufreq/scaling_max_freq"
    [ -w "$f" ] && echo 1572000 > "$f" 2>/dev/null || true
done
for c in 4 5; do
    f="/sys/devices/system/cpu/cpu${c}/cpufreq/scaling_max_freq"
    [ -w "$f" ] && echo "$p_max" > "$f" 2>/dev/null || true
done

[ -w /sys/devices/system/cpu/cpufreq/policy0/schedutil/rate_limit_us ] && \
    echo "$e_rate" > /sys/devices/system/cpu/cpufreq/policy0/schedutil/rate_limit_us 2>/dev/null || true
[ -w /sys/devices/system/cpu/cpufreq/policy4/schedutil/rate_limit_us ] && \
    echo "$p_rate" > /sys/devices/system/cpu/cpufreq/policy4/schedutil/rate_limit_us 2>/dev/null || true

iw dev wld0 set power_save on 2>/dev/null || true
