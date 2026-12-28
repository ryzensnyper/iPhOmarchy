#!/bin/sh
# Match upstream t8015.dtsi thermal PR (70C passive trip, full 2.304 GHz boost)
for z in /sys/class/thermal/thermal_zone*; do
    t=$(cat "$z/type" 2>/dev/null)
    case "$t" in
        soc*-thermal|tcc*-thermal)
            [ -w "$z/trip_point_0_temp" ] && echo 70000 > "$z/trip_point_0_temp" 2>/dev/null || true
            ;;
    esac
done
