#!/bin/bash
set -x
ip addr add 203.0.113.2/29 dev eth1
ip route replace default via 203.0.113.1
# strongSwan: install + load if available
command -v swanctl >/dev/null || (apk add strongswan 2>/dev/null || apt-get update && apt-get install -y strongswan-swanctl 2>/dev/null) || true
swanctl --load-all 2>/dev/null || true
echo "tun-l ready (203.0.113.2). watch: tcpdump -ni eth1 'udp port 500 or esp'"
