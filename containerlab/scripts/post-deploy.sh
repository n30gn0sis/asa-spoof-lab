#!/bin/bash
# Run once after `containerlab deploy`: waits for the ASAs to report healthy,
# clears the forced first-login password change so scripted SSH works, then
# brings up the two strongSwan device tunnels from tun-l.
# Needs: expect, sshpass (apt-get install -y expect sshpass)
set -euo pipefail
LAB=${LAB:-asa-spoof}; ASA_USER=${ASA_USER:-admin}; ASA_PASS=${ASA_PASS:-CiscoAsa1!}
here=$(cd "$(dirname "$0")" && pwd)
ASAS="asa-l asa-r1 asa-r2"
echo "waiting for ASAs to become healthy (5-7 min after deploy)..."
for i in $(seq 1 90); do
  ok=0
  for n in $ASAS; do
    [ "$(docker inspect -f '{{.State.Health.Status}}' clab-$LAB-$n 2>/dev/null)" = healthy ] && ok=$((ok+1))
  done
  [ $ok -eq 3 ] && break
  sleep 10
done
[ $ok -eq 3 ] || { echo "ASAs not healthy after 15 min" >&2; exit 1; }
for n in $ASAS; do
  "$here/asa-firstlogin.exp" clab-$LAB-$n "$ASA_USER" "$ASA_PASS" >/dev/null
  printf '%s: ' "$n"; "$here/asa.exp" $n "show version | include Software Version"
done

# Device tunnels A and C ride inside ASA tunnels D and B, so wait for those first.
echo "waiting for ASA tunnels B and D..."
for i in $(seq 1 40); do
  up=$("$here/asa.exp" asa-l "show crypto ikev2 sa | include READY" | grep -c READY)
  [ "$up" -ge 2 ] && break
  sleep 5
done
[ "$up" -ge 2 ] || { echo "ASA tunnels not up after 200s; device tunnels not started" >&2; exit 1; }
for child in a c; do
  if docker exec clab-$LAB-tun-l swanctl --list-sas --child $child 2>/dev/null | grep -q INSTALLED; then
    echo "device tunnel $child: already up"
  elif docker exec clab-$LAB-tun-l swanctl --initiate --child $child --timeout 30 >/dev/null 2>&1; then
    echo "device tunnel $child: up"
  else
    echo "device tunnel $child: FAILED to establish" >&2; rc=1
  fi
done
exit ${rc:-0}
