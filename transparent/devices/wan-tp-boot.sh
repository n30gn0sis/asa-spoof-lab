#!/bin/bash
# WAN core for the transparent variant.
# eth1 sits ON the bridged black-side segment (203.0.113.6) = encryptor's gateway.
# eth2 -> remote peer, eth3 -> external attacker. Routes tie them together.
set -x
sysctl -w net.ipv4.ip_forward=1
sysctl -w net.ipv4.conf.all.rp_filter=0
sysctl -w net.ipv4.conf.default.rp_filter=0

ip addr add 203.0.113.6/29   dev eth1    # upstream gateway on the bridged segment
ip addr add 198.51.100.17/29 dev eth2    # remote peer segment
ip addr add 100.64.9.1/30    dev eth3    # external attacker segment

# reach the Left encryptor across the transparent ASA (same subnet, bridged)
# reach the remote peer directly; attacker reaches 203.0.113.2 via eth1
ip route add 203.0.113.2/32 dev eth1 2>/dev/null || true
