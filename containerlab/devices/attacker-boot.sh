#!/bin/bash
set -x
ip addr add 100.64.9.2/30 dev eth1
ip route replace default via 100.64.9.1
echo "attacker ready: run  python3 /spoof_test.py"
