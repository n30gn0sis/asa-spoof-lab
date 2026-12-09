#!/bin/bash
set -x
ip addr add 100.64.9.2/30 dev eth1
ip route replace default via 100.64.9.1
# install scapy if the image lacks it
command -v python3 >/dev/null && pip3 install --break-system-packages scapy 2>/dev/null || true
echo "attacker ready: run  python3 /spoof_test.py"
