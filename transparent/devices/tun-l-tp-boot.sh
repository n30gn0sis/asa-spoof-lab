#!/bin/bash
# Left encryptor CT side: gateway is the WAN upstream (203.0.113.6), NOT the ASA.
set -x
ip addr add 203.0.113.2/29 dev eth1
ip route replace default via 203.0.113.6
command -v swanctl >/dev/null || (apk add strongswan 2>/dev/null || (apt-get update && apt-get install -y strongswan-swanctl)) 2>/dev/null || true
swanctl --load-all 2>/dev/null || true
echo "tun-l ready (203.0.113.2) behind transparent asa-l-tp"
echo "watch: tcpdump -ni eth1 'udp port 500 or esp'"
