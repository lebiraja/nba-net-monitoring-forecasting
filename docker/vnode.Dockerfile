FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      snmpd snmp softflowd iperf3 iproute2 procps \
    && rm -rf /var/lib/apt/lists/*
