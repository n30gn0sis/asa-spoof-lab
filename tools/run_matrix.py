#!/usr/bin/env python3
"""
run_matrix.py — drive the ASA spoof-test matrix for the routed or transparent lab.

For each case in the matrix it:
  1. applies the case's misconfig snippet(s) to asa-l over SSH   (netmiko)
  2. (routed only) optionally brings tunnel D down
  3. fires the spoof from the attacker container                (docker exec -> scapy)
  4. captures on the encryptor for a few seconds                (docker exec -> tcpdump)
  5. records REACHES / DROP and compares to the expected result
  6. rolls the snippet(s) back and restores tunnel D
Finally prints a PASS/FAIL table (did observed == expected?).

Snippet apply/rollback are parsed from the .cfg files themselves:
  - apply   = every non-comment line
  - rollback = the lines under the '! rollback:' marker, de-commented
so the snippets stay the single source of truth; the matrix YAML only names
files and the expected outcome.

PREREQS
  - lab deployed (containerlab) and ASAv healthy
  - SSH reachable on asa-l mgmt (see tools/bootstrap-ssh.cfg) ; creds via --user/--password or env
  - python deps: pip install -r tools/requirements.txt   (netmiko, pyyaml)
  - run on the lab host (needs docker + reachability to the ASA mgmt IP)

USAGE
  python3 run_matrix.py --matrix matrix_routed.yaml --asa 172.20.20.11 \
      --lab asa-spoof --user admin --password admin
  python3 run_matrix.py --matrix matrix_transparent.yaml --asa 172.20.20.11 \
      --lab transparent-asa-spoof
  add --dry-run to print the plan without touching anything.
"""
import argparse, os, subprocess, sys, time
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit("pyyaml missing: pip install -r requirements.txt")


def parse_snippet(path: Path):
    """Return (apply_lines, rollback_lines) from a misconfig .cfg."""
    apply_lines, rollback_lines, in_rollback = [], [], False
    for raw in path.read_text().splitlines():
        line = raw.rstrip()
        if line.strip().lower().startswith("! rollback"):
            in_rollback = True
            continue
        if in_rollback:
            # rollback lines are commented like '!   no access-group ...'
            s = line.lstrip("!").strip()
            if s:
                rollback_lines.append(s)
        else:
            if line.strip() and not line.strip().startswith("!"):
                apply_lines.append(line.strip())
    return apply_lines, rollback_lines


def asa_connect(host, user, password, secret):
    from netmiko import ConnectHandler
    conn = ConnectHandler(device_type="cisco_asa", host=host,
                          username=user, password=password, secret=secret or password)
    conn.enable()
    return conn


def asa_config(conn, lines):
    if lines:
        conn.send_config_set(lines)


def asa_show(conn, cmd):
    return conn.send_command(cmd)


def fire_and_capture(lab, cap_node, cap_iface, atk_node, seconds=6):
    """tcpdump on the encryptor for `seconds`, fire the spoof, return True if a packet was seen."""
    cap_cont = f"clab-{lab}-{cap_node}"
    atk_cont = f"clab-{lab}-{atk_node}"
    # start a bounded capture in the background
    cap = subprocess.Popen(
        ["docker", "exec", cap_cont, "timeout", str(seconds),
         "tcpdump", "-ni", cap_iface, "-c", "1", "udp port 500 or esp"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    time.sleep(1)  # let tcpdump bind
    subprocess.run(["docker", "exec", atk_cont, "python3", "/spoof_test.py"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    out, _ = cap.communicate(timeout=seconds + 4)
    # tcpdump prints "1 packet captured" and the packet line when it saw one
    return ("1 packet captured" in out) or ("ESP" in out) or ("isakmp" in out) or ("500:" in out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--matrix", required=True)
    ap.add_argument("--asa", help="asa-l mgmt IP (SSH)")
    ap.add_argument("--lab", required=True, help="clab lab name (topology 'name:')")
    ap.add_argument("--user", default=os.getenv("ASA_USER", "admin"))
    ap.add_argument("--password", default=os.getenv("ASA_PASS", "admin"))
    ap.add_argument("--secret", default=os.getenv("ASA_SECRET", ""))
    ap.add_argument("--cap-node", default="tun-l")
    ap.add_argument("--cap-iface", default="eth1")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    base = Path(__file__).resolve().parent.parent
    m = yaml.safe_load(Path(args.matrix).read_text())
    snip_dir = base / m["snippet_dir"]
    d_down_cmd = m.get("tunnel_down", [])
    d_up_cmd = m.get("tunnel_up", [])

    conn = None
    if not args.dry_run:
        if not args.asa:
            sys.exit("--asa required unless --dry-run")
        conn = asa_connect(args.asa, args.user, args.password, args.secret)

    results = []
    for case in m["cases"]:
        name = case["name"]
        files = case.get("apply", [])            # list of snippet filenames
        d_down = case.get("tunnel_d_down", False)
        atk = case.get("attacker", "attacker")
        expect_reach = case["expect"] == "reach"

        apply_all, rollback_all = [], []
        for f in files:
            a, r = parse_snippet(snip_dir / f)
            apply_all += a
            rollback_all += r  # rollback in reverse at the end

        print(f"\n=== {name}  (expect {'REACH' if expect_reach else 'DROP'}) ===")
        print(f"    apply: {files or '[baseline]'}"
              + (f"  + tunnel D down" if d_down else "")
              + f"   attacker={atk}")
        if args.dry_run:
            for l in apply_all:
                print(f"      > {l}")
            results.append((name, None, expect_reach))
            continue

        try:
            asa_config(conn, apply_all)
            if d_down and d_down_cmd:
                asa_config(conn, d_down_cmd)
            time.sleep(2)
            reached = fire_and_capture(args.lab, args.cap_node, args.cap_iface, atk)
            drop = asa_show(conn, "show asp drop")
            verdict = "REACH" if reached else "DROP"
            ok = (reached == expect_reach)
            print(f"    observed: {verdict}   -> {'PASS' if ok else 'FAIL vs expected'}")
            # a couple of asp-drop lines as evidence
            for ln in drop.splitlines():
                if any(k in ln.lower() for k in ("rpf", "acl", "security")):
                    print(f"      asp: {ln.strip()}")
            results.append((name, reached, expect_reach))
        finally:
            # always roll back, newest first, and restore D
            if d_down and d_up_cmd:
                asa_config(conn, d_up_cmd)
            asa_config(conn, list(reversed(rollback_all)))

    # summary
    print("\n================ SUMMARY ================")
    print(f"{'case':38} {'observed':9} {'expected':9} result")
    for name, reached, expect_reach in results:
        obs = "-" if reached is None else ("REACH" if reached else "DROP")
        exp = "REACH" if expect_reach else "DROP"
        res = "dry-run" if reached is None else ("PASS" if reached == expect_reach else "FAIL")
        print(f"{name:38} {obs:9} {exp:9} {res}")
    if conn:
        conn.disconnect()


if __name__ == "__main__":
    main()
