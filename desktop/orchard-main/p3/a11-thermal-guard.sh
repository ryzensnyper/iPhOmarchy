#!/bin/sh
# Skin-friendly A11 thermal guard: start passive CPU/GPU step-down at 58C die
# instead of 70C so sustained video/animations stay comfortable in the hand.
for z in /sys/class/thermal/thermal_zone*; do
    t=$(cat "$z/type" 2>/dev/null)
    case "$t" in
        soc*-thermal|tcc*-thermal)
            [ -w "$z/trip_point_0_temp" ] && echo 58000 > "$z/trip_point_0_temp" 2>/dev/null || true
            ;;
    esac
done
