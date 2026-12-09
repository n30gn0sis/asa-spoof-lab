#!/usr/bin/env python3
"""Fire a spoofed IKE/ESP packet from the attacker node toward the Left device.
Run ON the attacker container:  python3 spoof_test.py
Watch on tun-l:  tcpdump -ni eth1 'udp port 500 or esp'
Read on asa-l:   show asp drop | include (rpf|acl)   ;  show access-list
"""
from scapy.all import IP, UDP, ESP, Raw, send

SPOOF_SRC = "198.51.100.20"   # Right-1 device public (the identity we forge)
TARGET    = "203.0.113.2"     # Left device public

# 1) spoofed IKE_SA_INIT-ish probe on UDP/500
send(IP(src=SPOOF_SRC, dst=TARGET)/UDP(sport=500, dport=500)/Raw(b"\x00"*28), verbose=1)

# 2) spoofed ESP (proto 50) with a bogus SPI
send(IP(src=SPOOF_SRC, dst=TARGET, proto=50)/ESP(spi=0xdeadbeef, seq=1)/Raw(b"\x00"*32), verbose=1)

print("sent. check tun-l tcpdump (should be silent on a correct asa-l) "
      "and 'show asp drop' on asa-l.")
