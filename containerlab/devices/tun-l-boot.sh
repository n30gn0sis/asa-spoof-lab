#!/bin/bash
set -x
ip addr add 203.0.113.2/29 dev eth1
ip route replace default via 203.0.113.1
# strongSwan is baked into the asa-spoof/tools image; start charon, then load the config
setsid nohup /usr/lib/strongswan/charon >/var/log/charon.log 2>&1 &
for i in $(seq 1 20); do [ -S /var/run/charon.vici ] && break; sleep 0.5; done
swanctl --load-all
echo "tun-l ready (203.0.113.2). watch: tcpdump -ni eth1 'udp port 500 or esp'"
