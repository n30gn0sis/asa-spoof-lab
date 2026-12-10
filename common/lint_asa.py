#!/usr/bin/env python3
"""Static check for the spoof lab: flags the misconfigurations straight from an
ASA config, without booting anything. Pure text analysis, no dependencies.

  lint_asa.py containerlab/configs/asa-l.cfg
      lint one config; exit 1 if it has findings

  lint_asa.py containerlab/configs/asa-l.cfg --apply containerlab/misconfigs/g1-broad-permit.cfg \\
                                             --apply containerlab/misconfigs/g2-no-urpf.cfg
      lint the config with misconfig snippets applied on top

  lint_asa.py containerlab/configs/asa-l.cfg --matrix containerlab/misconfigs [--compare results.csv]
      predict REACHES/DROP for every g1 x g2 pair with tunnel D up and down;
      --compare checks the predictions against a matrix.sh results.csv

It answers two questions about a packet src -> dst arriving on the outside
interface (defaults: the lab's spoof, 198.51.100.20 -> 203.0.113.2):
  layer 1  does outside filtering permit it toward the DMZ device?
  layer 2  is the source valid on outside for unicast RPF (or is uRPF off)?
The spoof reaches the device only when both layers fail.
"""
import argparse, csv, ipaddress, re, sys
from pathlib import Path

PORTS = {"isakmp": 500}


# --- config model -----------------------------------------------------------
class Config:
    """Top-level lines plus 'interface'/'object' sections, enough to apply snippets."""

    def __init__(self, text=""):
        self.top = []          # top-level lines, in order
        self.sections = {}     # header line -> [sub lines]
        self.apply(text)

    def apply(self, text):
        section = None
        for raw in text.splitlines():
            if not raw.strip() or raw.lstrip().startswith(("!", ":")):
                continue
            line = " ".join(raw.split())
            if raw[0] == " " and section is not None:
                self._apply_sub(section, line)
                continue
            section = None
            if line.startswith("no "):
                self._remove(line[3:])
            elif line.startswith("clear configure access-list "):
                name = line.split()[-1]
                self.top = [l for l in self.top if not l.startswith(f"access-list {name} ")]
            elif re.match(r"(interface|object network|crypto ikev2 policy|crypto ipsec|tunnel-group \S+ ipsec-attributes)\b", line):
                section = line
                self.sections.setdefault(line, [])
            elif line not in self.top:
                self.top.append(line)

    def _apply_sub(self, section, line):
        subs = self.sections[section]
        if line.startswith("no "):
            subs[:] = [s for s in subs if s != line[3:]]
            return
        key = line.split()[0]
        if key in ("security-level", "nameif", "ip"):          # single-valued settings
            subs[:] = [s for s in subs if s.split()[0] != key]
        if line not in subs:
            subs.append(line)

    def _remove(self, line):
        self.top = [l for l in self.top if l != line and not l.startswith(line + " ")]

    # --- views ---
    def interfaces(self):
        out = {}
        for head, subs in self.sections.items():
            if not head.startswith("interface "):
                continue
            d = {"shutdown": "shutdown" in subs}
            for s in subs:
                p = s.split()
                if p[0] == "nameif":
                    d["nameif"] = p[1]
                elif p[0] == "security-level":
                    d["level"] = int(p[1])
                elif p[:2] == ["ip", "address"]:
                    d["net"] = ipaddress.ip_network(f"{p[2]}/{p[3]}", strict=False)
            if "nameif" in d:
                out[d["nameif"]] = d
        return out

    def objects(self):
        out = {}
        for head, subs in self.sections.items():
            if head.startswith("object network "):
                for s in subs:
                    p = s.split()
                    if p[0] == "host":
                        out[head.split()[-1]] = ipaddress.ip_network(p[1] + "/32")
                    elif p[0] == "subnet":
                        out[head.split()[-1]] = ipaddress.ip_network(f"{p[1]}/{p[2]}")
        return out

    def routes(self):
        out = []
        for l in self.top:
            p = l.split()
            if p[0] == "route" and len(p) >= 4:
                nexthop_or_dist = p[4:]
                dist = 1
                if p[1].lower() == "null0":
                    dist = int(nexthop_or_dist[0]) if nexthop_or_dist else 1
                elif len(nexthop_or_dist) >= 2 and nexthop_or_dist[1].isdigit():
                    dist = int(nexthop_or_dist[1])
                out.append({"ifc": p[1], "net": ipaddress.ip_network(f"{p[2]}/{p[3]}"), "dist": dist, "line": l})
        return out


# --- analysis ---------------------------------------------------------------
def addr_spec(tokens, objects):
    """Consume one ACL address spec; return (network, tokens_left)."""
    t = tokens[0]
    if t in ("any", "any4"):
        return ipaddress.ip_network("0.0.0.0/0"), tokens[1:]
    if t == "host":
        return ipaddress.ip_network(tokens[1] + "/32"), tokens[2:]
    if t in ("object", "object-group"):
        return objects.get(tokens[1]), tokens[2:]
    return ipaddress.ip_network(f"{tokens[0]}/{tokens[1]}"), tokens[2:]


def acl_verdict(cfg, name, src, dst, proto, port):
    """First matching ACE of ACL `name` -> ('permit'|'deny', line) or (None, None)."""
    objects = cfg.objects()
    for l in cfg.top:
        m = re.match(rf"access-list {re.escape(name)} extended (permit|deny) (\S+) (.*)", l)
        if not m:
            continue
        action, aproto, rest = m.groups()
        try:
            snet, rest_t = addr_spec(rest.split(), objects)
            dnet, rest_t = addr_spec(rest_t, objects)
        except (IndexError, ValueError):
            continue
        if snet is None or dnet is None or aproto not in ("ip", proto):
            continue
        if src not in snet or dst not in dnet:
            continue
        if rest_t[:1] == ["eq"] and proto == "udp":
            want = PORTS.get(rest_t[1], rest_t[1])
            if str(want) != str(port):
                continue
        return action, l
    return None, None


def layer1(cfg, src, dst, outside):
    """Does outside filtering permit src->dst? Returns list of (id, text) findings."""
    findings = []
    ifs = cfg.interfaces()
    in_acl = glob_acl = None
    for l in cfg.top:
        m = re.match(rf"access-group (\S+) in interface {re.escape(outside)}$", l)
        if m:
            in_acl = m.group(1)
        m = re.match(r"access-group (\S+) global$", l)
        if m:
            glob_acl = m.group(1)
    flows = (("udp", 500), ("esp", None))
    for kind, acl in (("interface", in_acl), ("global", glob_acl)):
        if not acl:
            continue
        for proto, port in flows:
            action, line = acl_verdict(cfg, acl, src, dst, proto, port)
            if action == "permit":
                what = "outside-acl-permit" if kind == "interface" else "global-acl-permit"
                findings.append((what, f"{kind} ACL {acl} on {outside} permits {proto} {src} -> {dst}: {line}"))
                break
    if not in_acl and not glob_acl:
        dst_if = next((n for n, d in ifs.items() if "net" in d and dst in d["net"]), None)
        if dst_if and outside in ifs:
            lo, ld = ifs[outside].get("level", 0), ifs[dst_if].get("level", 0)
            same = "same-security-traffic permit inter-interface" in cfg.top
            if lo > ld or (lo == ld and same):
                findings.append(("security-level", f"no ACL on {outside}; {outside} level {lo} vs {dst_if} level {ld}"
                                 + (" with same-security-traffic permit inter-interface" if lo == ld else "")
                                 + " lets the packet through"))
    return findings


def route_for(cfg, addr, tunnel_down=()):
    """Best route for addr: longest prefix, then lowest distance. Routes via interfaces
    that are down (shutdown, or named in tunnel_down) are ignored, like the ASA does."""
    ifs = cfg.interfaces()
    dead = {n for n, d in ifs.items() if d["shutdown"]} | set(tunnel_down)
    cands = [r for r in cfg.routes() if addr in r["net"] and r["ifc"] not in dead]
    cands += [{"ifc": n, "net": d["net"], "dist": 0, "line": f"connected {n}"}
              for n, d in ifs.items() if "net" in d and addr in d["net"] and n not in dead]
    if not cands:
        return None
    return sorted(cands, key=lambda r: (-r["net"].prefixlen, r["dist"]))[0]


def layer2(cfg, src, outside, tunnel_if):
    """Anti-spoof findings, and whether the source passes on outside with D up / down."""
    findings = []
    urpf = f"ip verify reverse-path interface {outside}" in cfg.top
    if not urpf:
        findings.append(("no-urpf", f"'ip verify reverse-path interface {outside}' is missing"))
    host = ipaddress.ip_network(f"{src}/32")
    if not any(r["ifc"].lower() == "null0" and r["net"] == host for r in cfg.routes()):
        findings.append(("no-null0", f"no floating 'route Null0 {src} 255.255.255.255': source falls through to a "
                                     f"less specific route when the tunnel is down"))
    for r in cfg.routes():
        if r["ifc"] == outside and r["net"] == host:
            findings.append(("outside-host-route", f"host route points the spoof source at {outside}: {r['line']}"))
    passes = {}
    for state, down in (("up", ()), ("down", (tunnel_if,))):
        r = route_for(cfg, src, down)
        passes[state] = (not urpf) or (r is not None and r["ifc"] == outside)
    return findings, passes


def analyse(cfg, a):
    src, dst = ipaddress.ip_address(a.src), ipaddress.ip_address(a.dst)
    f1 = layer1(cfg, src, dst, a.outside)
    f2, passes = layer2(cfg, src, a.outside, a.tunnel_if)
    verdict = {s: ("REACHES" if f1 and passes[s] else "DROP") for s in ("up", "down")}
    return f1, f2, verdict


# --- cli --------------------------------------------------------------------
def load(base, snippets):
    cfg = Config(Path(base).read_text(encoding="utf-8"))
    for s in snippets:
        text = Path(s).read_text(encoding="utf-8")
        cfg.apply(text.split("! rollback:")[0])
    return cfg


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("config")
    ap.add_argument("--apply", action="append", default=[], metavar="SNIPPET")
    ap.add_argument("--matrix", metavar="MISCONFIG_DIR")
    ap.add_argument("--compare", metavar="RESULTS_CSV")
    ap.add_argument("--src", default="198.51.100.20")
    ap.add_argument("--dst", default="203.0.113.2")
    ap.add_argument("--outside", default="outside")
    ap.add_argument("--tunnel-if", default="vti-r1", help="nameif of the tunnel that 'D down' removes")
    a = ap.parse_args()

    if not a.matrix:
        f1, f2, verdict = analyse(load(a.config, a.apply), a)
        for tag, fs in (("layer 1 (outside permit)", f1), ("layer 2 (anti-spoof)", f2)):
            print(f"{tag}: " + ("ok" if not fs else ""))
            for fid, text in fs:
                print(f"  [{fid}] {text}")
        print(f"spoof {a.src} -> {a.dst} on {a.outside}: tunnel up = {verdict['up']}, tunnel down = {verdict['down']}")
        return 1 if (f1 or f2) else 0

    mdir = Path(a.matrix)
    g1 = ["none"] + sorted(p.stem[3:] for p in mdir.glob("g1-*.cfg"))
    g2 = ["none"] + sorted(p.stem[3:] for p in mdir.glob("g2-*.cfg"))
    lab = {}
    if a.compare:
        for row in csv.DictReader(open(a.compare, encoding="utf-8")):
            lab[(row["g1"], row["g2"], row["tunnel_d"])] = row["actual"]
    print(f"{'group-1':<18} {'group-2':<19} {'D up':<8} {'D down':<8} findings" + ("   vs lab" if lab else ""))
    bad = 0
    for x in g1:
        for y in g2:
            snips = [mdir / f"g1-{x}.cfg"] * (x != "none") + [mdir / f"g2-{y}.cfg"] * (y != "none")
            f1, f2, v = analyse(load(a.config, snips), a)
            ids = ",".join(i for i, _ in f1 + f2) or "-"
            cmp = ""
            if lab:
                ok = all(lab.get((x, y, s)) == v[s] for s in ("up", "down"))
                bad += not ok
                cmp = "   match" if ok else f"   MISMATCH (lab: {lab.get((x, y, 'up'))}/{lab.get((x, y, 'down'))})"
            print(f"{x:<18} {y:<19} {v['up']:<8} {v['down']:<8} {ids}{cmp}")
    if lab:
        print(f"\n{len(g1) * len(g2) * 2} predictions, {bad} pair(s) disagree with the lab run")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
