#!/usr/bin/env bash
set -euo pipefail

SNMP_COMMUNITY="${SNMP_COMMUNITY:-public}"
LIVE_CAPACITY_BPS="${LIVE_CAPACITY_BPS:-10000000}"

cat > /tmp/snmpd.conf <<EOF
rocommunity ${SNMP_COMMUNITY}
agentAddress udp:161
EOF

tc qdisc replace dev eth0 root tbf rate "${LIVE_CAPACITY_BPS}bit" burst 32kbit latency 100ms

xenoeye_ip=""
for _ in $(seq 1 30); do
    xenoeye_ip="$(getent ahostsv4 xenoeye 2>/dev/null | awk 'NR==1 {print $1}')" || true
    if [ -n "${xenoeye_ip}" ]; then
        break
    fi
    sleep 1
done
if [ -z "${xenoeye_ip}" ]; then
    echo "Failed to resolve xenoeye host" >&2
    exit 1
fi

pids=()
cleanup() {
    for pid in "${pids[@]:-}"; do
        kill "${pid}" 2>/dev/null || true
    done
}
trap cleanup EXIT INT TERM

snmpd -f -C -c /tmp/snmpd.conf &
pids+=("$!")

iperf3 -s &
pids+=("$!")

softflowd -d -i eth0 -v 5 -n "${xenoeye_ip}:2055" -t maxlife=15 'not udp port 2055' &
pids+=("$!")

wait -n
exit 1
