#!/usr/bin/env bash
set -euo pipefail

LIVE_CAPACITY_BPS="${LIVE_CAPACITY_BPS:-10000000}"
STEPS=(1 2 3 4 5 6 7 8 9 10 11 11)

for idx in "${!STEPS[@]}"; do
    k="${STEPS[$idx]}"
    rate_bps=$(( k * LIVE_CAPACITY_BPS / 10 ))
    step_num=$(( idx + 1 ))
    printf '[%s] step %d/12: k=%s rate=%sbps\n' "$(date -u +"%Y-%m-%dT%H:%M:%SZ")" "${step_num}" "${k}" "${rate_bps}"
    iperf3 -c vnode -u -R -b "${rate_bps}" -t 30
done
