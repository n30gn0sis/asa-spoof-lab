#!/bin/bash
# WAN core: four point-to-point links to the ASAs and attacker, plus routes
# pointing each device public subnet at the correct ASA outside IP.
set -x
sysctl -w net.ipv4.ip_forward=1
# rp_filter OFF so the spoofed packet is forwarded to asa-l (device under test)
sysctl -w net.ipv4.conf.all.rp_filter=0
sysctl -w net.ipv4.conf.default.rp_filter=0

ip addr add 100.64.1.2/30 dev eth1    # <-> asa-l outside
ip addr add 100.64.2.2/30 dev eth2    # <-> asa-r1 outside
ip addr add 100.64.3.2/30 dev eth3    # <-> asa-r2 outside
ip addr add 100.64.9.1/30 dev eth4    # <-> attacker

# device publics routed to their ASA's outside IP
ip route add 203.0.113.0/29    via 100.64.1.1
ip route add 198.51.100.16/29  via 100.64.2.1
# (10.3.1.0/24 lives behind asa-r2 inside; not routed on the WAN)
