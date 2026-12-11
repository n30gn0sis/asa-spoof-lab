#!/bin/bash
set -x
ip addr add 198.51.100.20/29 dev eth1
ip route replace default via 198.51.100.17
command -v swanctl >/dev/null || (apk add strongswan 2>/dev/null || (apt-get update && apt-get install -y strongswan-swanctl)) 2>/dev/null || true
swanctl --load-all 2>/dev/null || true
echo "tun-r1 ready (198.51.100.20) remote peer"
