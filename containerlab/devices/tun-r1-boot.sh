#!/bin/bash
set -x
ip addr add 198.51.100.20/29 dev eth1
ip route replace default via 198.51.100.17
# strongSwan is baked into the asa-spoof/tools image; start charon, then load the config
setsid nohup /usr/lib/strongswan/charon >/var/log/charon.log 2>&1 &
for i in $(seq 1 20); do [ -S /var/run/charon.vici ] && break; sleep 0.5; done
swanctl --load-all
echo "tun-r1 ready (198.51.100.20)"
