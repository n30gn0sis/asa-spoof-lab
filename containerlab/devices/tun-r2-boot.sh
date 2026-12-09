#!/bin/bash
set -x
ip addr add 10.3.1.10/24 dev eth1
ip route replace default via 10.3.1.1
command -v swanctl >/dev/null || (apk add strongswan 2>/dev/null || apt-get update && apt-get install -y strongswan-swanctl 2>/dev/null) || true
swanctl --load-all 2>/dev/null || true
echo "tun-r2 ready (10.3.1.10)"
