#!/bin/bash
# Misconfig-matrix driver for the ASA spoof lab.
#
# For every (group-1, group-2, tunnel-D state) case it:
#   applies the snippet pair to asa-l -> fires the spoof from the attacker ->
#   captures on tun-l -> reads asa-l drop counters -> rolls back ->
#   logs REACHES/DROP against the expected matrix (misconfigs/README.md).
#
# Run on the lab server, after deploy + post-deploy.sh:
#   containerlab/scripts/matrix.sh            # the 8 README rows x D up/down (16 cases)
#   containerlab/scripts/matrix.sh --full     # every g1 x g2 combination   (40 cases)
#   containerlab/scripts/matrix.sh --only leftover-passthru:no-urpf   # one pair, both D states
#   containerlab/scripts/matrix.sh --d up     # restrict to one tunnel-D state
#
# Results: containerlab/results/<timestamp>/{results.md,results.csv,cases/*.log}
# Exit code: 0 if every case matched its expectation, 1 otherwise.
#
# Tunnel D "down" is modelled by shutting Tunnel1 on asa-l (removes the vti-r1
# route without touching tunnel B). The driver restores it and checks that
# asa-l's running-config is identical before and after the run.
set -uo pipefail

LAB=${LAB:-asa-spoof}
here=$(cd "$(dirname "$0")" && pwd)
MISDIR=${MISDIR:-$here/../misconfigs}
OUTROOT=${OUTROOT:-$here/../results}
SPOOF_SRC=198.51.100.20
TARGET=203.0.113.2
TUNL=clab-$LAB-tun-l
ATTACKER=clab-$LAB-attacker
# matches only what spoof_test.py sends (legit tunnel traffic shares the source IP)
CAP_FILTER='(esp and ip[20:4]=0xdeadbeef) or (udp port 500 and udp[8:4]=0)'

G1_ALL="leftover-passthru broad-permit global-acl seclevel"
G2_ALL="no-urpf leftover-hostroute no-null0"
README_PAIRS="none:none leftover-passthru:none none:no-urpf leftover-passthru:no-urpf
leftover-passthru:leftover-hostroute leftover-passthru:no-null0 broad-permit:no-urpf seclevel:no-urpf"

mode=readme; only=""; dstates="up down"
while [ $# -gt 0 ]; do
  case $1 in
    --full) mode=full ;;
    --only) only=$2; shift ;;
    --d)    dstates=$2; shift ;;
    -h|--help) sed -n '2,22p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

if [ -n "$only" ]; then pairs=$only
elif [ $mode = full ]; then
  pairs=""
  for a in none $G1_ALL; do for b in none $G2_ALL; do pairs="$pairs $a:$b"; done; done
else pairs=$README_PAIRS
fi

asa() { "$here/asa.exp" asa-l "$@"; }

# --- snippet parsing --------------------------------------------------------
# apply  = non-comment lines above "! rollback:"
# revert = the "!   <command>" lines below it
snippet_file() { echo "$MISDIR/g$1-$2.cfg"; }
apply_cmds()  { sed '/^! rollback:/,$d' "$1" | grep -vE '^\s*(!|$)' | sed 's/^ *//'; }
revert_cmds() { sed -n '/^! rollback:/,$p' "$1" | tail -n +2 | grep -E '^!' | sed -E 's/^! *//' | grep -v '^$'; }

config_push() {  # config_push <label> cmd...   -> output to stdout, ERROR lines flagged
  local label=$1; shift
  [ $# -eq 0 ] && return 0
  echo "--- $label"
  asa "configure terminal" "$@" "end"
}

# --- expectation ------------------------------------------------------------
# REACHES only when a group-1 hole AND an effective group-2 failure coexist.
# no-null0 and leftover-hostroute are only effective while tunnel D is down
# (with D up the vti-r1 host route still owns the spoofed source).
expected() {  # g1 g2 d
  local g1=$1 g2=$2 d=$3
  [ "$g1" = none ] && { echo DROP; return; }
  case $g2 in
    no-urpf) echo REACHES ;;
    leftover-hostroute|no-null0) [ "$d" = down ] && echo REACHES || echo DROP ;;
    *) echo DROP ;;
  esac
}

# --- tunnel D state ---------------------------------------------------------
route_now() { asa "show route $SPOOF_SRC" | grep -E '^\s*\*|% ' | tr -s ' ' | sed 's/^ //' | paste -sd';' -; }
set_d() {
  local want=$1 i
  if [ "$want" = down ]; then
    config_push "tunnel D down" "interface Tunnel1" "shutdown" >/dev/null
    for i in $(seq 1 10); do route_now | grep -q vti-r1 || return 0; sleep 2; done
    echo "tunnel D did not go down" >&2; return 1
  else
    config_push "tunnel D up" "interface Tunnel1" "no shutdown" >/dev/null
    for i in $(seq 1 60); do route_now | grep -q vti-r1 && return 0; sleep 3; done
    echo "tunnel D did not come back within 3 min" >&2; return 1
  fi
}

# --- one case ---------------------------------------------------------------
cur_g1=none; cur_g2=none
rollback_current() {
  local f cmds=()
  for spec in "2:$cur_g2" "1:$cur_g1"; do
    [ "${spec#*:}" = none ] && continue
    f=$(snippet_file "${spec%%:*}" "${spec#*:}")
    mapfile -t cmds < <(revert_cmds "$f")
    config_push "rollback $(basename "$f")" "${cmds[@]}"
  done
  cur_g1=none; cur_g2=none
  # drop any connection the spoof created, so it cannot carry into the next case
  asa "clear conn address $TARGET" >/dev/null
}

fire_and_capture() {  # -> sets seen_udp seen_esp
  local cap
  docker exec "$TUNL" pkill tcpdump 2>/dev/null
  cap=$(mktemp)
  docker exec "$TUNL" tcpdump -l -ni eth1 "$CAP_FILTER" >"$cap" 2>/dev/null &
  local cpid=$!
  sleep 1.5
  docker exec "$ATTACKER" python3 /spoof_test.py >/dev/null 2>&1
  sleep 1.5
  docker exec "$TUNL" pkill tcpdump 2>/dev/null
  wait $cpid 2>/dev/null
  seen_esp=$(grep -c 'ESP' "$cap"); seen_udp=$(grep -c '\.500 >' "$cap")
  cat "$cap"; rm -f "$cap"
}

run_case() {  # n g1 g2 d
  local n=$1 g1=$2 g2=$3 d=$4 f cmds=() log exp act verdict drops route errs
  log="$OUT/cases/$(printf '%02d' "$n")-$g1+$g2+D$d.log"
  exp=$(expected "$g1" "$g2" "$d")
  {
    echo "case $n: g1=$g1 g2=$g2 D=$d expected=$exp"
    cur_g1=$g1; cur_g2=$g2
    for spec in "1:$g1" "2:$g2"; do
      [ "${spec#*:}" = none ] && continue
      f=$(snippet_file "${spec%%:*}" "${spec#*:}")
      mapfile -t cmds < <(apply_cmds "$f")
      config_push "apply $(basename "$f")" "${cmds[@]}"
    done
    asa "clear asp drop" >/dev/null
    echo "--- tun-l capture"
    fire_and_capture
    echo "--- asa-l after fire"
    asa "show asp drop" "show route $SPOOF_SRC" "show conn address $TARGET"
    rollback_current
  } >"$log" 2>&1

  seen_udp=$(sed -n '/^--- tun-l capture/,/^--- asa-l after fire/p' "$log" | grep -c '\.500 >')
  seen_esp=$(sed -n '/^--- tun-l capture/,/^--- asa-l after fire/p' "$log" | grep -c 'ESP')
  [ $((seen_udp + seen_esp)) -gt 0 ] && act=REACHES || act=DROP
  [ "$act" = "$exp" ] && verdict=PASS || verdict=FAIL
  drops=$(sed -n '/# show asp drop/,/^Flow drop/p' "$log" | grep -E '\([a-z0-9-]+\) +[0-9]+' \
          | sed -E 's/.*\(([a-z0-9-]+)\) +([0-9]+).*/\1=\2/' | paste -sd' ' -)
  route=$(sed -n "/# show route $SPOOF_SRC/,/# show conn/p" "$log" | grep -E '^\s*\*|% ' | tr -s ' ' | sed 's/^ //' | paste -sd';' -)
  errs=$(grep -c '^ERROR' "$log")
  [ $verdict = FAIL ] && fails=$((fails + 1))
  printf '%-3s %-18s %-19s %-5s %-8s %-8s %-5s udp=%s esp=%s  %s\n' \
    "$n" "$g1" "$g2" "$d" "$exp" "$act" "$verdict" "$seen_udp" "$seen_esp" "${drops:--}"
  echo "$n,$g1,$g2,$d,$exp,$act,$verdict,$seen_udp,$seen_esp,\"${drops}\",\"${route}\",$errs" >>"$OUT/results.csv"
  echo "| $n | $g1 | $g2 | $d | $exp | $act | **$verdict** | $seen_udp / $seen_esp | ${drops:--} | ${route:--} | $errs |" >>"$OUT/results.md"
}

# --- run --------------------------------------------------------------------
norm_run() { asa "show running-config" | grep -vE '^(: |Cryptochecksum|### )' ; }

OUT=$OUTROOT/$(date +%Y%m%d-%H%M%S)
mkdir -p "$OUT/cases"
fails=0; d_now=up

cleanup() {
  trap - INT TERM
  echo "interrupted: rolling back" >&2
  rollback_current >/dev/null 2>&1
  set_d up
  exit 130
}
trap cleanup INT TERM

for s in $pairs; do
  for g in "1:${s%%:*}" "2:${s#*:}"; do
    [ "${g#*:}" = none ] || [ -f "$(snippet_file "${g%%:*}" "${g#*:}")" ] || { echo "no snippet for $s" >&2; exit 2; }
  done
done

echo "preflight: asa-l reachable, tunnel D up, baseline config snapshot"
asa "show version | include Software Version" >/dev/null || { echo "cannot reach asa-l (run post-deploy.sh?)" >&2; exit 2; }
route_now | grep -q vti-r1 || { echo "tunnel D is not up (no vti-r1 route for $SPOOF_SRC)" >&2; exit 2; }
norm_run >"$OUT/running-config.before"

echo "n,g1,g2,tunnel_d,expected,actual,verdict,udp_seen,esp_seen,asp_drops,route_to_spoof_src,config_errors" >"$OUT/results.csv"
{
  echo "# Misconfig matrix results - $(date -u '+%Y-%m-%d %H:%M UTC')"
  echo
  echo "Spoof: src $SPOOF_SRC -> dst $TARGET, fired from attacker, captured on tun-l eth1."
  echo
  echo "| # | Group 1 | Group 2 | D | Expected | Actual | Verdict | udp / esp seen | asa-l asp drops | Route to spoof src | Config errors |"
  echo "|---|---------|---------|---|----------|--------|---------|----------------|-----------------|--------------------|---------------|"
} >"$OUT/results.md"

printf '%-3s %-18s %-19s %-5s %-8s %-8s %-5s %s\n' "#" "group-1" "group-2" "D" "expected" "actual" "" "seen on tun-l / asa-l drops"
n=0
for d in $dstates; do
  if [ "$d" != "$d_now" ]; then set_d "$d" || { set_d up; exit 2; }; d_now=$d; fi
  for s in $pairs; do
    n=$((n + 1))
    run_case "$n" "${s%%:*}" "${s#*:}" "$d"
  done
done

[ "$d_now" = up ] || set_d up
norm_run >"$OUT/running-config.after"
if diff -u "$OUT/running-config.before" "$OUT/running-config.after" >"$OUT/running-config.diff"; then
  restored="asa-l running-config identical before and after the run"
  rm -f "$OUT/running-config.diff"
else
  restored="WARNING: asa-l running-config differs after the run, see running-config.diff"
  fails=$((fails + 1))
fi
{ echo; echo "$n cases, $fails not as expected. $restored."; } | tee -a "$OUT/results.md"
echo "results: $OUT"
[ $fails -eq 0 ]
