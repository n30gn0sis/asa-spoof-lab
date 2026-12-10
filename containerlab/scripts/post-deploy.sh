#!/bin/bash
# Run once after `containerlab deploy`: waits for the ASAs to report healthy,
# then clears the forced first-login password change so scripted SSH works.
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
