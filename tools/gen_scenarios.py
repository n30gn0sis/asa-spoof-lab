#!/usr/bin/env python3
"""Generate scenario diagrams and misconfiguration summaries from a matrix run.

Reads the committed results table (docs/matrix-results-*.md), the misconfig
snippets and tools/scenario_notes.toml, and writes into docs/scenarios/:

  rows.drawio        one draw.io page per matrix row (generated, overwritten)
  svg/row-NN.svg     the same diagrams as SVG, for the pages below
  scenarios.html     self-contained page: diagrams + summaries
  scenarios.md       the same content for reading on GitHub

  gen_scenarios.py                         everything
  gen_scenarios.py --rows 1,6 --snippets g2-no-urpf     a subset (pilot)
  gen_scenarios.py --check [same options]  exit 1 if the committed output is stale

Each diagram is drawn from one layout model by two renderers (draw.io XML and
SVG), so the two always agree. The model of how asa-l treats the forged packet
is checked against every measured row; a disagreement aborts the run rather
than drawing something the lab did not show.

Pure standard library (needs Python 3.11+ for tomllib).
"""
import argparse
import html
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import quoteattr

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "docs" / "scenarios"
MISCONF = REPO / "containerlab" / "misconfigs"
BASE_CFG = REPO / "containerlab" / "configs" / "asa-l.cfg"
NOTES = Path(__file__).resolve().parent / "scenario_notes.toml"

SPOOF_SRC, TARGET = "198.51.100.20", "203.0.113.2"

# palette shared with docs/lab-overview.html (light theme)
INK, MUTED, RULE, NODE = "#16212e", "#5a6878", "#cfd6de", "#e8edf2"
TUNNEL, SPOOF = "#0d7a80", "#b45f06"
LEAK, LEAK_BG, OK, OK_BG = "#b3261e", "#f9dcd9", "#1c6b3a", "#d9efe0"
WHITE = "#ffffff"
W, H = 1300, 810


# --------------------------------------------------------------------------
# results
# --------------------------------------------------------------------------
@dataclass
class Row:
    n: int
    g1: str
    g2: str
    d: str
    expected: str
    actual: str
    verdict: str
    udp: int
    esp: int
    drops: str
    route: str
    errors: int

    @property
    def route_if(self):
        m = re.search(r"via (\S+)", self.route)
        return m.group(1) if m else "?"

    @property
    def urpf_on(self):
        return self.g2 != "no-urpf"

    @property
    def urpf_blocks(self):
        return self.urpf_on and self.route_if != "outside"

    @property
    def acl_blocks(self):
        return self.g1 == "none"

    @property
    def reaches(self):
        return self.actual == "REACHES"

    @property
    def name(self):
        return f"Row {self.n:02d}: G1 {self.g1} + G2 {self.g2}, tunnel D {self.d}"


def latest_results():
    found = sorted((REPO / "docs").glob("matrix-results-*.md"))
    if not found:
        sys.exit("no docs/matrix-results-*.md found")
    return found[-1]


def parse_results(path):
    text = path.read_text()
    m = re.search(r"^# Misconfig matrix results - (.+)$", text, re.M)
    if not m:
        sys.exit(f"{path}: title line not recognised")
    rows = []
    for line in text.splitlines():
        if not re.match(r"\|\s*\d+\s*\|", line):
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) != 11:
            sys.exit(f"{path}: expected 11 columns, got {len(c)}: {line}")
        udp, esp = (int(x) for x in c[7].split("/"))
        rows.append(Row(int(c[0]), c[1], c[2], c[3], c[4], c[5], c[6].strip("*"),
                        udp, esp, "" if c[8] == "-" else c[8], c[9].lstrip("* "), int(c[10])))
    if not rows:
        sys.exit(f"{path}: no result rows found")
    for r in rows:
        check_model(r, path)
    return m.group(1), rows


def check_model(r, path):
    """The diagram logic must reproduce what the lab measured, row by row."""
    want_reach = not r.urpf_blocks and not r.acl_blocks
    want_drop = "" if want_reach else ("rpf-violated" if r.urpf_blocks else "acl-drop")
    got_drop = r.drops.split("=")[0]
    if want_reach != r.reaches or want_drop != got_drop or r.reaches != (r.udp + r.esp > 0):
        sys.exit(f"{path}: row {r.n} does not fit the two-check model "
                 f"(model: {'REACHES' if want_reach else 'DROP ' + want_drop}; "
                 f"measured: {r.actual} {r.drops or '-'}, udp/esp {r.udp}/{r.esp}). "
                 "Not drawing it; fix the model in gen_scenarios.py first.")


# --------------------------------------------------------------------------
# layout model
# --------------------------------------------------------------------------
@dataclass
class Node:
    id: str
    x: float
    y: float
    w: float
    h: float
    lines: list
    fill: str = NODE
    stroke: str = MUTED
    sw: float = 1
    color: str = INK
    size: int = 12
    parent: str = None
    valign: str = "middle"   # middle | top
    align: str = "center"    # center | left
    bold_first: bool = True
    container: bool = False  # drawn behind everything else


@dataclass
class Edge:
    id: str
    src: str = None
    dst: str = None
    exit: tuple = (0.5, 0.5)
    entry: tuple = (0.5, 0.5)
    p1: tuple = None         # absolute start, when src is None
    p2: tuple = None
    via: list = field(default_factory=list)
    color: str = MUTED
    sw: float = 1.5
    dash: bool = False
    arrow: bool = False


def text(id, x, y, w, lines, size=12, color=INK, bold_first=False):
    return Node(id, x, y, w, len(lines) * (size + 4) + 4, lines, fill=None, stroke=None,
                color=color, size=size, valign="top", align="left", bold_first=bold_first)


def scene(r, measured, grp=None):
    """One diagram. r is a matrix row; with grp, r stands for every row of that state."""
    it = []
    rows = grp["rows"] if grp else [r]

    def uniq(f):
        return ", ".join(dict.fromkeys(f(x) for x in rows))
    outcome = f"spoof REACHES tun-l" if r.reaches else f"spoof DROPPED at asa-l ({r.drops.split('=')[0]})"
    it.append(text("title", 30, 16, 1240, [f"{grp['title'] if grp else r.name}: {outcome}"],
                   size=18, bold_first=True))

    # --- devices ---------------------------------------------------------
    cap = f"capture: udp {r.udp} / esp {r.esp}"
    if r.reaches:
        it.append(Node("tun-l", 30, 269, 160, 72,
                       ["tun-l (target)", TARGET, "SPOOF RECEIVED", cap.split(": ")[1]],
                       fill=LEAK_BG, stroke=LEAK, sw=2.5, color=LEAK))
    else:
        it.append(Node("tun-l", 30, 269, 160, 72, ["tun-l", "Left encryptor (target)", TARGET, cap]))
    it.append(Node("asa-l", 250, 230, 300, 150,
                   ["asa-l: Left ASA (device under test)", "dmz 203.0.113.1  |  outside 100.64.1.1"],
                   fill=WHITE, stroke=INK, sw=2, valign="top", container=True))
    it.append(Node("wan", 660, 269, 150, 72, ["wan", "WAN core router", "100.64.x.2, rp_filter off"]))
    it.append(Node("attacker", 660, 470, 150, 72, ["attacker", "100.64.9.2", "external, on the WAN"],
                   fill="#fbe9d0", stroke=SPOOF, sw=2))
    it.append(Node("asa-r1", 900, 150, 150, 72, ["asa-r1", "Right-1 ASA", "outside 100.64.2.1"]))
    it.append(Node("tun-r1", 1110, 150, 160, 72,
                   ["tun-r1", "Right-1 encryptor", SPOOF_SRC, "the address being forged"]))
    it.append(Node("asa-r2", 900, 400, 150, 72, ["asa-r2", "Right-2 ASA", "outside 100.64.3.1"]))
    it.append(Node("tun-r2", 1110, 400, 160, 72, ["tun-r2", "Right-2 device", "10.3.1.10"]))

    # --- the two checks inside asa-l, in the order the packet meets them ---
    if r.urpf_blocks:
        urpf = ["1. uRPF on outside", "source routes via", f"{r.route_if}, not outside", f"DROP {r.drops}"]
    elif r.urpf_on:
        urpf = ["1. uRPF on outside", "source routes via", "outside: looks valid", "PASSES"]
    else:
        urpf = ["1. uRPF on outside", "removed by", "g2 no-urpf", "NOT CHECKED"]
    if r.acl_blocks:
        acl = ["2. outside filter", "no permit to tun-l", "(implicit deny)",
               f"DROP {r.drops}" if not r.urpf_blocks else "holds (not reached)"]
    else:
        acl = ["2. outside filter", *(["opened by any", "Group 1 misconfig"] if grp else ["opened by", f"g1 {r.g1}"]),
               "PASSES" if not r.urpf_blocks else "open (not reached)"]

    def chip(id, x, lines, holds, drops_here):
        return Node(id, x, 44, 132, 92, lines, fill=OK_BG if holds else LEAK_BG,
                    stroke=OK if holds else LEAK, sw=3 if drops_here else 1.2,
                    color=OK if holds else LEAK, size=11, parent="asa-l")
    it.append(chip("chk-acl", 10, acl, r.acl_blocks, r.acl_blocks and not r.urpf_blocks))
    it.append(chip("chk-urpf", 158, urpf, r.urpf_blocks, r.urpf_blocks))

    # --- physical links ----------------------------------------------------
    def link(id, a, b, ex, en):
        return Edge(id, a, b, ex, en, color=MUTED, sw=1.5)
    it += [link("l-dmz", "tun-l", "asa-l", (1, 0.3), (0, 0.4)),
           link("l-out", "asa-l", "wan", (1, 0.35), (0, 0.19)),
           link("l-r1", "wan", "asa-r1", (1, 0.25), (0, 0.5)),
           link("l-r2", "wan", "asa-r2", (1, 0.75), (0, 0.5)),
           link("l-att", "attacker", "wan", (0.3, 0), (0.3, 1)),
           link("l-tr1", "asa-r1", "tun-r1", (1, 0.6), (0, 0.6)),
           link("l-tr2", "asa-r2", "tun-r2", (1, 0.5), (0, 0.5))]

    # --- ASA-to-ASA tunnels -------------------------------------------------
    d_up = r.d == "up"
    baseline = d_up and r.acl_blocks and r.urpf_blocks and (grp or (r.g1 == "none" and r.g2 == "none"))
    it.append(Edge("tunnel-d", "asa-r1", "asa-l", (0.5, 0), (0.5, 0), via=[(975, 100), (400, 100)],
                   color=TUNNEL if d_up else MUTED, sw=3 if d_up else 2, dash=True, arrow=baseline))
    it.append(text("tunnel-d-label", 412, 74, 480,
                   [f"Tunnel D: asa-l <-> asa-r1, IKEv2 VTI (vti-r1): {'UP' if d_up else 'DOWN'}"],
                   color=TUNNEL if d_up else LEAK, bold_first=True))
    it.append(Edge("tunnel-b", "asa-l", "asa-r2", (0.5, 1), (0.5, 1), via=[(400, 580), (975, 580)],
                   color=TUNNEL, sw=2, dash=True))
    it.append(text("tunnel-b-label", 412, 556, 240, ["Tunnel B: asa-l <-> asa-r2 (vti-r2)"], color=TUNNEL))

    if baseline:  # the legitimate path, for contrast
        it.append(Edge("legit-1", "tun-r1", "asa-r1", (0, 0.25), (1, 0.25), color=TUNNEL, sw=2, arrow=True))
        it.append(Edge("legit-2", "asa-l", "tun-l", (0, 0.14), (0.8, 0), color=TUNNEL, sw=2, arrow=True))
        it.append(text("legit-note", 412, 108, 480,
                       ["Legitimate path (teal arrows): tun-r1 -> asa-r1 -> tunnel D ->",
                        "arrives on vti-r1, permitted by ACL VTI-R1-IN -> tun-l"], size=11, color=TUNNEL))

    # --- the forged packet ---------------------------------------------------
    hot = LEAK if r.reaches else SPOOF
    it.append(Edge("spoof-1", "attacker", "wan", (0.6, 0), (0.6, 1), color=hot, sw=3.5, arrow=True))
    it.append(Edge("spoof-2", "wan", "chk-urpf", (0, 0.71), (1, 0.5), color=hot, sw=3.5, arrow=True))
    if not r.urpf_blocks:
        it.append(Edge("spoof-3", "chk-urpf", "chk-acl", (0, 0.5), (1, 0.5), color=hot, sw=3.5, arrow=True))
        if not r.acl_blocks:
            it.append(Edge("spoof-4", "chk-acl", "tun-l", (0, 0.5), (1, 0.71), color=hot, sw=3.5, arrow=True))
    it.append(text("spoof-label", 452, 478, 200,
                   ["Forged packets (UDP/500 and ESP)", f"src {SPOOF_SRC} (forged)", f"dst {TARGET}"],
                   size=11, color=hot, bold_first=True))

    # --- measured evidence ----------------------------------------------------
    if grp:
        ev = [f"Measured: {len(rows)} matrix row{'s' if len(rows) > 1 else ''}, run of {measured}",
              "Rows covered: " + ", ".join(str(x.n) for x in rows),
              "Group 1 state on asa-l: " + uniq(lambda x: x.g1),
              "Group 2 state on asa-l: " + uniq(lambda x: x.g2)]
    else:
        ev = [f"Measured: matrix row {r.n}, run of {measured}",
              f"Active misconfigs on asa-l: G1 {r.g1} + G2 {r.g2}"]
    ev += [f"Tunnel D: {r.d}",
           "Captured on tun-l eth1: " + uniq(lambda x: f"udp {x.udp} / esp {x.esp}"),
           "asa-l 'show asp drop': " + uniq(lambda x: x.drops or "no rpf/acl drop recorded"),
           f"asa-l route to {SPOOF_SRC}: " + uniq(lambda x: x.route),
           "Expected " + uniq(lambda x: x.expected) + ", actual " + uniq(lambda x: x.actual) + ": "
           + uniq(lambda x: x.verdict)]
    it.append(Node("evidence", 30, 610, 800, 180, ev, fill=WHITE, stroke=RULE, valign="middle",
                   align="left", size=13, container=True))

    # --- legend -----------------------------------------------------------------
    it.append(Node("legend", 860, 610, 410, 180, ["Legend"], fill=WHITE, stroke=RULE, valign="top", align="left", container=True))
    ly = 650
    for i, (lab, col, sw, dash, arrow) in enumerate([
            ("forged packet (red when it gets through)", SPOOF, 3.5, False, True),
            ("ASA-to-ASA IPsec tunnel", TUNNEL, 3, True, False),
            ("physical link", MUTED, 1.5, False, False)]):
        y = ly + i * 24
        it.append(Edge(f"lg-e{i}", p1=(876, y + 8), p2=(936, y + 8), color=col, sw=sw, dash=dash, arrow=arrow))
        it.append(text(f"lg-t{i}", 948, y - 2, 310, [lab], size=11))
    it.append(Node("lg-ok", 876, ly + 72, 60, 18, [], fill=OK_BG, stroke=OK))
    it.append(text("lg-okt", 948, ly + 72, 310, ["check holds"], size=11))
    it.append(Node("lg-bad", 876, ly + 96, 60, 18, [], fill=LEAK_BG, stroke=LEAK))
    it.append(text("lg-badt", 948, ly + 96, 310, ["check defeated / spoof delivered"], size=11))
    return it


# --------------------------------------------------------------------------
# geometry shared by both renderers
# --------------------------------------------------------------------------
def absolute(items):
    nodes = {n.id: n for n in items if isinstance(n, Node)}
    pos = {}
    for n in nodes.values():
        p = nodes.get(n.parent)
        pos[n.id] = (n.x + (p.x if p else 0), n.y + (p.y if p else 0))
    return nodes, pos


def edge_points(e, nodes, pos):
    def at(nid, frac):
        n = nodes[nid]
        return (pos[nid][0] + frac[0] * n.w, pos[nid][1] + frac[1] * n.h)
    a = at(e.src, e.exit) if e.src else e.p1
    b = at(e.dst, e.entry) if e.dst else e.p2
    return [a, *e.via, b]


def num(v):
    return f"{v:.1f}".rstrip("0").rstrip(".")


# --------------------------------------------------------------------------
# SVG renderer
# --------------------------------------------------------------------------
def render_svg(items, title):
    nodes, pos = absolute(items)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" role="img" '
         f'aria-label={quoteattr(title)} font-family="Helvetica,Arial,sans-serif">',
         f'<rect width="{W}" height="{H}" fill="{WHITE}"/>']

    def draw_node(n):
        x, y = pos[n.id]
        if n.fill or n.stroke:
            o.append(f'<rect x="{num(x)}" y="{num(y)}" width="{num(n.w)}" height="{num(n.h)}" rx="6" '
                     f'fill="{n.fill or "none"}" stroke="{n.stroke or "none"}" stroke-width="{num(n.sw)}"/>')
        lh = n.size + 4
        ty = y + (8 if n.valign == "top" else (n.h - lh * len(n.lines)) / 2) + n.size
        if n.fill is None and n.stroke is None:
            ty = y + n.size + 2
        tx, anchor = (x + n.w / 2, "middle") if n.align == "center" else (x + (12 if n.fill else 0), "start")
        for i, line in enumerate(n.lines):
            bold = ' font-weight="700"' if (i == 0 and n.bold_first) else ""
            o.append(f'<text x="{num(tx)}" y="{num(ty + i * lh)}" font-size="{n.size}" fill="{n.color}" '
                     f'text-anchor="{anchor}"{bold}>{html.escape(line)}</text>')

    def draw_edge(e):
        pts = edge_points(e, nodes, pos)
        if e.arrow:  # shorten the last segment and add a filled head
            (x1, y1), (x2, y2) = pts[-2], pts[-1]
            length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 or 1
            ux, uy = (x2 - x1) / length, (y2 - y1) / length
            size = 5 + e.sw * 2
            bx, by = x2 - ux * size, y2 - uy * size
            head = [(x2, y2), (bx - uy * size / 2, by + ux * size / 2), (bx + uy * size / 2, by - ux * size / 2)]
            pts = pts[:-1] + [(bx, by)]
            o.append('<polygon points="' + " ".join(f"{num(a)},{num(b)}" for a, b in head) + f'" fill="{e.color}"/>')
        dash = ' stroke-dasharray="9 6"' if e.dash else ""
        o.append('<polyline points="' + " ".join(f"{num(a)},{num(b)}" for a, b in pts) +
                 f'" fill="none" stroke="{e.color}" stroke-width="{num(e.sw)}"{dash}/>')

    order = ([n for n in items if isinstance(n, Node) and n.container] +
             [e for e in items if isinstance(e, Edge) and e.sw < 3.5] +
             [n for n in items if isinstance(n, Node) and not n.container] +
             [e for e in items if isinstance(e, Edge) and e.sw >= 3.5])
    for it in order:
        draw_node(it) if isinstance(it, Node) else draw_edge(it)
    o.append("</svg>")
    return "\n".join(o) + "\n"


# --------------------------------------------------------------------------
# draw.io renderer
# --------------------------------------------------------------------------
def drawio_page(items, page_id, page_name):
    o = [f'<diagram id={quoteattr(page_id)} name={quoteattr(page_name)}>',
         f'<mxGraphModel dx="{W}" dy="{H}" grid="0" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" '
         f'fold="1" page="0" pageWidth="{W}" pageHeight="{H}" background="{WHITE}" adaptiveColors="none">',
         '<root>', '<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']

    def cid(x):
        return f"{page_id}-{x}"

    for n in (i for i in items if isinstance(i, Node)):
        lines = [html.escape(l) for l in n.lines]
        if lines and n.bold_first:
            lines[0] = f"<b>{lines[0]}</b>"
        if n.fill is None and n.stroke is None:
            style = "text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=top;spacing=0;spacingTop=0;"
        else:
            style = (f"rounded=1;arcSize=8;whiteSpace=wrap;html=1;fillColor={n.fill or 'none'};"
                     f"strokeColor={n.stroke or 'none'};strokeWidth={num(n.sw)};align={n.align};"
                     f"verticalAlign={n.valign};" + ("spacingLeft=10;" if n.align == "left" else "") +
                     ("container=1;collapsible=0;recursiveResize=0;" if n.id == "asa-l" else ""))
        style += f"fontColor={n.color};fontSize={n.size};fontFamily=Helvetica;"
        o.append(f'<mxCell id={quoteattr(cid(n.id))} value={quoteattr("<br>".join(lines))} style="{style}" '
                 f'vertex="1" parent={quoteattr(cid(n.parent) if n.parent else "1")}>'
                 f'<mxGeometry x="{num(n.x)}" y="{num(n.y)}" width="{num(n.w)}" height="{num(n.h)}" as="geometry"/>'
                 '</mxCell>')

    for e in (i for i in items if isinstance(i, Edge)):
        style = (f"html=1;rounded=0;endArrow={'block' if e.arrow else 'none'};endFill=1;startArrow=none;"
                 f"strokeColor={e.color};strokeWidth={num(e.sw)};" + ("dashed=1;dashPattern=3 2;" if e.dash else ""))
        ends, geo = "", ""
        if e.src:
            style += (f"exitX={e.exit[0]};exitY={e.exit[1]};exitDx=0;exitDy=0;"
                      f"entryX={e.entry[0]};entryY={e.entry[1]};entryDx=0;entryDy=0;")
            ends = f' source={quoteattr(cid(e.src))} target={quoteattr(cid(e.dst))}'
        else:
            geo = (f'<mxPoint x="{num(e.p1[0])}" y="{num(e.p1[1])}" as="sourcePoint"/>'
                   f'<mxPoint x="{num(e.p2[0])}" y="{num(e.p2[1])}" as="targetPoint"/>')
        if e.via:
            geo += '<Array as="points">' + "".join(f'<mxPoint x="{num(x)}" y="{num(y)}"/>' for x, y in e.via) + "</Array>"
        o.append(f'<mxCell id={quoteattr(cid(e.id))} value="" style="{style}" edge="1" parent="1"{ends}>'
                 f'<mxGeometry relative="1" as="geometry">{geo}</mxGeometry></mxCell>')
    o += ['</root>', '</mxGraphModel>', '</diagram>']
    return "\n".join(o)


def drawio_file(pages):
    return '<mxfile host="gen_scenarios.py" type="device">\n' + "\n".join(pages) + "\n</mxfile>\n"


# --------------------------------------------------------------------------
# misconfiguration summaries
# --------------------------------------------------------------------------
def snippet_lines(path):
    """Apply lines of a snippet: everything that is not a '!' comment."""
    return [l.rstrip() for l in path.read_text().splitlines() if l.strip() and not l.lstrip().startswith("!")]


def lint_findings(path):
    out = subprocess.run([sys.executable, str(REPO / "common" / "lint_asa.py"), str(BASE_CFG), "--apply", str(path)],
                         capture_output=True, text=True).stdout
    return [l.strip() for l in out.splitlines() if l.strip().startswith("[")], out.strip().splitlines()[-1]


def summary(key, rows, notes):
    """Everything measurable about one snippet, plus its hand-written notes."""
    group, name = key[:2], key[3:]
    mine = [r for r in rows if (r.g1 if group == "g1" else r.g2) == name]
    partner = (lambda r: r.g2) if group == "g1" else (lambda r: r.g1)
    partners = list(dict.fromkeys(partner(r) for r in mine))
    table = []
    for p in partners:
        cells = {r.d: r for r in mine if partner(r) == p}
        table.append((p, cells["up"], cells["down"]))
    findings, verdict = lint_findings(MISCONF / f"{key}.cfg")
    return dict(key=key, group=group, name=name, partner_group="Group 2" if group == "g1" else "Group 1",
                lines=snippet_lines(MISCONF / f"{key}.cfg"), table=table,
                reach=[r for r in mine if r.reaches], alone=[r for r in mine if partner(r) == "none"],
                total_reach=sum(r.reaches for r in rows), findings=findings, lint_verdict=verdict,
                note=notes.get(key))


def cell(r):
    return f"row {r.n}: {r.actual}" + (f" ({r.drops})" if r.drops else "")


def sentence(s):
    alone = ", ".join(f"row {r.n} {r.actual} ({r.drops})" for r in s["alone"])
    ups = sum(r.d == "up" for r in s["reach"])
    downs = sum(r.d == "down" for r in s["reach"])
    return (f"Not exploitable alone: with no {s['partner_group']} misconfiguration the spoof is still dropped "
            f"({alone}). Combined with a {s['partner_group']} misconfiguration it accounts for "
            f"{len(s['reach'])} of the {s['total_reach']} REACHES rows ({ups} with tunnel D up, {downs} with it down).")


# --------------------------------------------------------------------------
# network states: rows that share one diagram
# --------------------------------------------------------------------------
def urpf_mode(r):
    return "holds" if r.urpf_blocks else ("outside" if r.urpf_on else "removed")


def states(rows):
    """Group the rows by what the forged packet meets: (filter open?, uRPF state, tunnel D)."""
    acl_txt = {False: "outside filter intact", True: "outside filter opened"}
    urpf_txt = {"holds": "uRPF holds", "removed": "uRPF removed",
                "outside": "uRPF on but forged source routed via outside"}
    order = {"holds": 0, "removed": 1, "outside": 2}
    buckets = {}
    for r in rows:
        buckets.setdefault((not r.acl_blocks, order[urpf_mode(r)], r.d != "up"), []).append(r)
    out = []
    for i, key in enumerate(sorted(buckets), 1):
        rs = buckets[key]
        out.append(dict(id=f"state-{i:02d}", n=i, rows=rs, rep=rs[0], reaches=rs[0].reaches,
                        title=f"State {i}: {acl_txt[key[0]]}, {urpf_txt[urpf_mode(rs[0])]}, tunnel D {rs[0].d}"))
    return out


def manifest(sts):
    """What the hand-owned grouped diagrams were drawn from; --check compares it."""
    o = ["# Generated by tools/gen_scenarios.py. The grouped diagrams in this folder are",
         "# hand-owned and are not regenerated. If --check reports this file as stale,",
         "# the rows a diagram cites have changed: review the diagram, then regenerate.",
         "state\trows\tactual\tasp_drops\troute_to_spoof_src\ttitle"]
    for s in sts:
        rs = s["rows"]
        o.append("\t".join([s["id"], ",".join(str(r.n) for r in rs),
                            ",".join(dict.fromkeys(r.actual for r in rs)),
                            ",".join(dict.fromkeys(r.drops or "-" for r in rs)),
                            " / ".join(dict.fromkeys(r.route for r in rs)), s["title"]]))
    return "\n".join(o) + "\n"


# --------------------------------------------------------------------------
# pages
# --------------------------------------------------------------------------
CSS = """
:root{--paper:#f3f5f7;--panel:#fff;--ink:#16212e;--muted:#5a6878;--rule:#cfd6de;--node:#e8edf2;
--leak:#b3261e;--leak-bg:#f9dcd9;--ok:#1c6b3a;--ok-bg:#d9efe0;--tunnel:#0d7a80}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.55 "IBM Plex Sans","Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:1180px;margin:0 auto;padding:32px 20px 64px}
h1,h2,h3{font-family:"IBM Plex Sans Condensed","Arial Narrow",Arial,sans-serif;font-weight:600;margin:0}
h1{font-size:2.1rem} h2{font-size:1.5rem;margin:48px 0 12px} h3{font-size:1.1rem;margin:26px 0 6px}
a{color:var(--tunnel)}
.meta{font:.8rem "IBM Plex Mono",Consolas,monospace;color:var(--muted);text-transform:uppercase;letter-spacing:.08em;margin-bottom:10px}
.lede{font-size:1.1rem;max-width:70ch}
.banner{background:#fff4d6;border:1px solid #d9b44a;border-radius:6px;padding:10px 14px;margin:16px 0}
nav{margin:14px 0;font-size:.95rem} nav a{margin-right:14px}
figure{margin:0 0 8px;background:var(--panel);border:1px solid var(--rule);border-radius:6px;padding:12px;overflow-x:auto}
figure svg,figure img{display:block;width:100%;min-width:860px;height:auto}
figcaption{font-size:.9rem;color:var(--muted);margin-top:8px}
code,pre{font-family:"IBM Plex Mono",Consolas,"Courier New",monospace;font-size:.88em}
pre{background:var(--panel);border:1px solid var(--rule);border-radius:6px;padding:10px 12px;overflow-x:auto;margin:6px 0}
.scroll{overflow-x:auto}
table{border-collapse:collapse;background:var(--panel);margin:6px 0}
th,td{border:1px solid var(--rule);padding:6px 10px;text-align:left;font-size:.92rem}
th{background:var(--node)}
td.n{font-variant-numeric:tabular-nums;text-align:right}
.reach{background:var(--leak-bg);color:var(--leak);font-weight:600}
.drop{background:var(--ok-bg);color:var(--ok)}
.reach a,.drop a{color:inherit}
.measured,.analysis{background:var(--panel);border:1px solid var(--rule);border-radius:6px;padding:4px 18px 16px;margin:12px 0}
.measured{border-left:5px solid var(--tunnel)}
.analysis{border-left:5px solid #d9b44a}
.tag{font:.75rem "IBM Plex Mono",Consolas,monospace;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}
ul{margin:6px 0;padding-left:22px} li{margin:4px 0}
details{background:var(--panel);border:1px solid var(--rule);border-radius:6px;margin:6px 0;padding:0 12px}
details[open]{padding-bottom:12px}
summary{cursor:pointer;padding:9px 0;font-weight:600}
summary span{font-weight:400;margin-left:8px}
details figure{border:0;padding:0}
"""

INTRO = ("One test, repeated under different states of the Left ASA: an external attacker on the WAN sends "
         "packets with the forged source {src} (the Right-1 encryptor, {r1}) to the Left encryptor {l} at {dst}. "
         "Each diagram shows where the packet stopped, or that it arrived, and the evidence measured on the lab.")
HOWTO = [
    "The thick arrow is the forged packet. It ends at the check that dropped it, or runs on to {l} and turns red.",
    "Inside {asa} the two checks are drawn in the order the packet meets them: reverse-path (uRPF) first, then the "
    "outside filter. Green holds, red is defeated.",
    "The uRPF check depends on which route owns the forged source, so that route is shown in the check and in the evidence box.",
    "The evidence box is copied from the matrix run: capture counts on {l}, the {asp} counter, and the route.",
]
FINDING = ("The spoof reached {l} in {reach} of {total} rows, and in every one of them a Group 1 and a Group 2 "
           "condition held together. No single misconfiguration let it through. Removing uRPF is enough on the "
           "Group 2 side whatever the tunnel is doing; the two route misconfigurations are harmless while tunnel D "
           "is up and let the spoof through as soon as it goes down.")


def fmt(t, code, **kw):
    names = dict(src=SPOOF_SRC, dst=TARGET, r1=code("tun-r1"), l=code("tun-l"), asa=code("asa-l"),
                 asp=code("show asp drop"))
    return t.format(**names, **kw)


def combos(rows):
    g1s = [x for x in dict.fromkeys(r.g1 for r in rows) if x != "none"]
    g2s = [x for x in dict.fromkeys(r.g2 for r in rows) if x != "none"]
    at = {(r.g1, r.g2, r.d): r for r in rows}
    return g1s, g2s, at


def state_of(sts):
    return {r.n: s for s in sts for r in s["rows"]}


def page_html(measured, results_name, rows, all_rows, svgs, sts, state_img, sums, pilot):
    e = html.escape
    code = lambda x: f"<code>{e(x)}</code>"
    o = ['<!doctype html>', '<html lang="en"><head><meta charset="utf-8">',
         '<meta name="viewport" content="width=device-width,initial-scale=1">',
         '<title>ASA spoof lab: scenarios and misconfigurations</title>', f'<style>{CSS}</style></head><body><main>',
         f'<div class="meta">Generated from {e(results_name)} · run of {e(measured)}</div>',
         '<h1>ASA spoof lab: scenarios and misconfigurations</h1>',
         f'<p class="lede">{fmt(INTRO, code)} For the lab itself see <a href="../lab-overview.html">the lab overview</a>.</p>']
    if pilot:
        o.append(f'<div class="banner"><b>Subset.</b> This page was generated for {e(pilot)}.</div>')
    else:
        o.append(f'<p><b>{fmt(FINDING, code, reach=sum(r.reaches for r in all_rows), total=len(all_rows))}</b></p>')
        o.append('<nav><a href="#states">Network states</a><a href="#combos">Combinations that let it through</a>'
                 '<a href="#summaries">Misconfiguration summaries</a><a href="#index">All rows</a>'
                 '<a href="#rows">Per-row diagrams</a></nav>')
    o.append('<h2>How to read a scenario diagram</h2><ul>' + "".join(f"<li>{fmt(x, code)}</li>" for x in HOWTO) + '</ul>')

    if sts:
        o.append(f'<h2 id="states">The {len(sts)} network states</h2>'
                 f'<p>The {len(all_rows)} rows are one test under {len(sts)} distinct states of the firewall: is the '
                 'outside filter open, what does uRPF do with the forged source, and is tunnel D up. Each state has '
                 'one diagram; the rows it covers are listed in its evidence box. These diagrams are hand-owned: '
                 'edit the <code>.drawio</code> file, export it over the SVG of the same name, and re-run the generator.</p>')
        for s in sts:
            cls = "reach" if s["reaches"] else "drop"
            o.append(f'<h3 id="{s["id"]}">{e(s["title"])}</h3>'
                     f'<p><span class="{cls}">&nbsp;{"REACHES" if s["reaches"] else "DROP"}&nbsp;</span> Rows: '
                     + ", ".join(f'<a href="#row-{r.n:02d}">{r.n}</a>' for r in s["rows"]) + '</p>'
                     f'<figure><img alt="{e(s["title"])}" src="{state_img[s["id"]]}">'
                     f'<figcaption>Editable source: <a href="grouped/{s["id"]}.drawio">grouped/{s["id"]}.drawio</a>. '
                     f'Image: <a href="grouped/{s["id"]}.svg">grouped/{s["id"]}.svg</a>.</figcaption></figure>')

        g1s, g2s, at = combos(all_rows)
        o.append('<h2 id="combos">Combinations that let the spoof through</h2>'
                 '<p>Every pairing of one Group 1 and one Group 2 misconfiguration, with tunnel D up and down. '
                 'A single misconfiguration from either group is always dropped (first row and first column).</p>'
                 '<div class="scroll"><table><tr><th>Group 1 \\ Group 2</th>'
                 + "".join(f'<th>{code(g)}</th>' for g in ["none"] + g2s) + '</tr>')
        for g1 in ["none"] + g1s:
            o.append(f'<tr><th>{code(g1)}</th>')
            for g2 in ["none"] + g2s:
                up, dn = at[(g1, g2, "up")], at[(g1, g2, "down")]
                cls = "reach" if up.reaches and dn.reaches else ("drop" if not (up.reaches or dn.reaches) else "")
                o.append(f'<td class="{cls}">' + "<br>".join(
                    f'<span class="{"reach" if r.reaches and not cls else ""}">D {r.d}: '
                    f'<a href="#row-{r.n:02d}">{"REACHES" if r.reaches else "drop"} (row {r.n})</a></span>'
                    for r in (up, dn)) + '</td>')
            o.append('</tr>')
        o.append('</table></div>')

    o.append('<h2 id="summaries">Misconfiguration summaries</h2>'
             '<p>Each summary has two parts: what the repo and the matrix run show, and a separately marked analysis '
             'block that is judgement and has not been tested on the lab.</p>')
    for s in sums:
        n = s["note"] or {}
        o.append(f'<h3 id="{e(s["key"])}">{code(s["key"])}: {e(n.get("title", s["name"]))}</h3>')
        o.append(f'<p><b>{e(sentence(s))}</b></p>')
        o.append('<div class="measured"><p class="tag">Measured / from the repo</p>')
        o.append(f'<p><b>Defence layer removed:</b> {e(n.get("layer", s["group"]))}</p>')
        o.append(f'<p><b>Config change</b> ({code("containerlab/misconfigs/" + s["key"] + ".cfg")}):</p><pre>'
                 + e("\n".join(s["lines"])) + '</pre>')
        o.append(f'<p><b>Preconditions and evidence.</b> Outcome with each {e(s["partner_group"])} state:</p>')
        o.append(f'<table><tr><th>{e(s["partner_group"])} state</th><th>Tunnel D up</th><th>Tunnel D down</th></tr>')
        for p, up, down in s["table"]:
            o.append(f'<tr><td>{code(p)}</td>' + "".join(
                f'<td class="{"reach" if r.reaches else "drop"}">{e(cell(r))}</td>' for r in (up, down)) + '</tr>')
        o.append('</table>')
        o.append(f'<p><b>Static detection</b> ({code("common/lint_asa.py")} on the baseline with this snippet applied):</p><pre>'
                 + e("\n".join(s["findings"] + [s["lint_verdict"]])) + '</pre></div>')
        if n:
            o.append(f'<div class="analysis"><p class="tag">Analysis, not measurement · {e(n.get("status", ""))}</p>')
            for head, key, tag in (("How it gets into a production config", "origin", "li"),
                                   ("How to detect it on the firewall", "detect", "pre"),
                                   ("Remediation", "remediation", "li")):
                o.append(f'<p><b>{head}</b></p>')
                o.append('<pre>' + e("\n".join(n[key])) + '</pre>' if tag == "pre"
                         else '<ul>' + "".join(f'<li>{e(x)}</li>' for x in n[key]) + '</ul>')
            o.append('</div>')

    so = state_of(sts)
    if sts:
        o.append('<h2 id="index">All rows</h2><div class="scroll"><table><tr><th>Row</th><th>Group 1</th><th>Group 2</th>'
                 '<th>Tunnel D</th><th>Actual</th><th>udp / esp</th><th>asp drop</th><th>Route to forged source</th><th>State</th></tr>')
        for r in rows:
            o.append(f'<tr><td class="n"><a href="#row-{r.n:02d}">{r.n}</a></td><td>{code(r.g1)}</td><td>{code(r.g2)}</td>'
                     f'<td>{r.d}</td><td class="{"reach" if r.reaches else "drop"}">{r.actual}</td>'
                     f'<td>{r.udp} / {r.esp}</td><td>{e(r.drops or "-")}</td><td>{e(r.route)}</td>'
                     f'<td><a href="#{so[r.n]["id"]}">{so[r.n]["n"]}</a></td></tr>')
        o.append('</table></div>')
    o.append('<h2 id="rows">Per-row diagrams</h2>'
             '<p>One diagram per matrix row, generated; do not edit these by hand. Editable copies are the pages of '
             '<a href="rows.drawio">rows.drawio</a>.</p>')
    for r in rows:
        cls = "reach" if r.reaches else "drop"
        o.append(f'<details id="row-{r.n:02d}"{" open" if pilot else ""}><summary>{e(r.name)}'
                 f'<span class="{cls}">&nbsp;{r.actual}&nbsp;</span></summary><figure>{svgs[r.n]}'
                 f'<figcaption>Image: <a href="svg/row-{r.n:02d}.svg">svg/row-{r.n:02d}.svg</a>.</figcaption></figure></details>')
    o.append('<script>function openRow(){var t=document.getElementById(location.hash.slice(1));'
             'if(t&&t.tagName==="DETAILS")t.open=true}addEventListener("hashchange",openRow);openRow()</script>')
    o.append('</main></body></html>')
    return "\n".join(o) + "\n"


def page_md(measured, results_name, rows, all_rows, sts, sums, pilot):
    code = lambda x: f"`{x}`"
    o = ["# ASA spoof lab: scenarios and misconfigurations", "",
         f"Generated by `tools/gen_scenarios.py` from `docs/{results_name}` (run of {measured}). Do not edit by hand.", "",
         fmt(INTRO, code), ""]
    if pilot:
        o += [f"> **Subset.** This page was generated for {pilot}.", ""]
    else:
        o += ["**" + fmt(FINDING, code, reach=sum(r.reaches for r in all_rows), total=len(all_rows)) + "**", ""]
    o += ["## How to read a scenario diagram", "", *[f"- {fmt(x, code)}" for x in HOWTO], ""]
    if sts:
        o += [f"## The {len(sts)} network states", "",
              f"The {len(all_rows)} rows are one test under {len(sts)} distinct states of the firewall: is the outside "
              "filter open, what does uRPF do with the forged source, and is tunnel D up. Each state has one diagram; "
              "the rows it covers are listed in its evidence box. These diagrams are hand-owned: edit the `.drawio` "
              "file, export it over the SVG of the same name, and re-run the generator.", ""]
        for s in sts:
            o += [f"### {s['title']}", "",
                  f"**{'REACHES' if s['reaches'] else 'DROP'}.** Rows: " + ", ".join(str(r.n) for r in s["rows"]) + ".", "",
                  f"![{s['title']}](grouped/{s['id']}.svg)", "",
                  f"Editable source: [grouped/{s['id']}.drawio](grouped/{s['id']}.drawio).", ""]
        g1s, g2s, at = combos(all_rows)
        o += ["## Combinations that let the spoof through", "",
              "Every pairing of one Group 1 and one Group 2 misconfiguration, with tunnel D up and down. A single "
              "misconfiguration from either group is always dropped (first row and first column).", "",
              "| Group 1 \\ Group 2 | " + " | ".join(code(g) for g in ["none"] + g2s) + " |",
              "|---|" + "---|" * (len(g2s) + 1)]
        for g1 in ["none"] + g1s:
            cells = []
            for g2 in ["none"] + g2s:
                cells.append("<br>".join(
                    f"D {r.d}: " + (f"**REACHES** (row {r.n})" if r.reaches else f"drop (row {r.n})")
                    for r in (at[(g1, g2, "up")], at[(g1, g2, "down")])))
            o.append(f"| {code(g1)} | " + " | ".join(cells) + " |")
        o.append("")
    o += ["## Misconfiguration summaries", "",
          "Each summary has two parts: what the repo and the matrix run show, and a separately marked analysis block "
          "that is judgement and has not been tested on the lab.", ""]
    for s in sums:
        n = s["note"] or {}
        o += [f"### `{s['key']}`: {n.get('title', s['name'])}", "", f"**{sentence(s)}**", "",
              "#### Measured / from the repo", "",
              f"**Defence layer removed:** {n.get('layer', s['group'])}", "",
              f"**Config change** (`containerlab/misconfigs/{s['key']}.cfg`):", "", "```", *s["lines"], "```", "",
              f"**Preconditions and evidence.** Outcome with each {s['partner_group']} state:", "",
              f"| {s['partner_group']} state | Tunnel D up | Tunnel D down |", "|---|---|---|"]
        for p, up, down in s["table"]:
            o.append(f"| `{p}` | " + " | ".join(("**" + cell(r) + "**") if r.reaches else cell(r) for r in (up, down)) + " |")
        o += ["", "**Static detection** (`common/lint_asa.py` on the baseline with this snippet applied):", "",
              "```", *s["findings"], s["lint_verdict"], "```", ""]
        if n:
            o += [f"#### Analysis, not measurement ({n.get('status', '')})", "",
                  "**How it gets into a production config**", "", *[f"- {x}" for x in n["origin"]], "",
                  "**How to detect it on the firewall**", "", "```", *n["detect"], "```", "",
                  "**Remediation**", "", *[f"- {x}" for x in n["remediation"]], ""]
    so = state_of(sts)
    o += ["## All rows", "", "Per-row diagrams are in [rows.md](rows.md); editable copies are the pages of "
          "[rows.drawio](rows.drawio).", ""]
    if sts:
        o += ["| Row | Group 1 | Group 2 | Tunnel D | Actual | udp / esp | asp drop | Route to forged source | State |",
              "|---|---|---|---|---|---|---|---|---|"]
        for r in rows:
            o.append(f"| [{r.n}](svg/row-{r.n:02d}.svg) | `{r.g1}` | `{r.g2}` | {r.d} | "
                     + (f"**{r.actual}**" if r.reaches else r.actual)
                     + f" | {r.udp} / {r.esp} | {r.drops or '-'} | {r.route} | {so[r.n]['n']} |")
        o.append("")
    return "\n".join(o)


def rows_md(rows):
    o = ["# Per-row scenario diagrams", "",
         "Generated by `tools/gen_scenarios.py`; do not edit by hand. Summaries and the grouped diagrams are in "
         "[scenarios.md](scenarios.md).", ""]
    for r in rows:
        o += [f"## {r.name}: {r.actual}", "", f"![{r.name}](svg/row-{r.n:02d}.svg)", ""]
    return "\n".join(o)


# --------------------------------------------------------------------------
def build(args):
    """Returns (generated files, hand-owned files). Hand-owned are written only when missing."""
    import base64
    results = Path(args.results) if args.results else latest_results()
    measured, rows = parse_results(results)
    notes = tomllib.loads(NOTES.read_text())
    all_snips = sorted(p.stem for p in MISCONF.glob("g[12]-*.cfg"))
    pick = [int(x) for x in args.rows.split(",")] if args.rows else [r.n for r in rows]
    snips = args.snippets.split(",") if args.snippets else all_snips
    for s in snips:
        if s not in all_snips:
            sys.exit(f"unknown snippet {s}; have {', '.join(all_snips)}")
    chosen = [r for r in rows if r.n in pick]
    if len(chosen) != len(pick):
        sys.exit("--rows names a row that is not in the results")
    pilot = ""
    if args.rows or args.snippets:
        pilot = (f"rows {', '.join(str(n) for n in pick)} of {len(rows)}; "
                 f"summaries {', '.join(snips)} of {len(all_snips)}")

    files, owned, svgs, pages = {}, {}, {}, []
    for r in chosen:
        items = scene(r, measured)
        svgs[r.n] = render_svg(items, r.name)
        files[f"svg/row-{r.n:02d}.svg"] = svgs[r.n]
        pages.append(drawio_page(items, f"row-{r.n:02d}", r.name))
    files["rows.drawio"] = drawio_file(pages)

    sts, state_img = ([], {}) if pilot else (states(rows), {})
    for s in sts:
        items = scene(s["rep"], measured, grp=s)
        owned[f"grouped/{s['id']}.drawio"] = drawio_file([drawio_page(items, s["id"], s["title"])])
        owned[f"grouped/{s['id']}.svg"] = render_svg(items, s["title"])
        on_disk = OUT / "grouped" / f"{s['id']}.svg"
        use = on_disk.read_text() if on_disk.exists() and not args.regen_grouped else owned[f"grouped/{s['id']}.svg"]
        state_img[s["id"]] = "data:image/svg+xml;base64," + base64.b64encode(use.encode()).decode()
    if sts:
        files["grouped/manifest.tsv"] = manifest(sts)

    sums = [summary(s, rows, notes) for s in snips]
    files["scenarios.html"] = page_html(measured, results.name, chosen, rows, svgs, sts, state_img, sums, pilot)
    files["scenarios.md"] = page_md(measured, results.name, chosen, rows, sts, sums, pilot)
    files["rows.md"] = rows_md(chosen)
    return files, owned


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", help="results table (default: latest docs/matrix-results-*.md)")
    ap.add_argument("--rows", help="comma-separated matrix row numbers (default: all)")
    ap.add_argument("--snippets", help="comma-separated snippet names, e.g. g2-no-urpf (default: all)")
    ap.add_argument("--check", action="store_true", help="write nothing; exit 1 if committed output differs")
    ap.add_argument("--regen-grouped", action="store_true",
                    help="overwrite the hand-owned grouped diagrams with freshly generated ones")
    args = ap.parse_args()
    files, owned = build(args)
    if args.check:
        stale = [n for n, body in files.items() if not (OUT / n).exists() or (OUT / n).read_text() != body]
        missing = [n for n in owned if not (OUT / n).exists()]
        for n in stale:
            print(f"stale: docs/scenarios/{n}")
        for n in missing:
            print(f"missing: docs/scenarios/{n}")
        if "grouped/manifest.tsv" in stale:
            print("the rows cited by the hand-owned grouped diagrams have changed: review docs/scenarios/grouped/")
        print(f"{len(files)} generated files checked, {len(stale)} stale; "
              f"{len(owned)} hand-owned files, {len(missing)} missing")
        sys.exit(1 if stale or missing else 0)
    kept = 0
    for n, body in {**files, **owned}.items():
        if n in owned and (OUT / n).exists() and not args.regen_grouped:
            kept += 1
            continue
        (OUT / n).parent.mkdir(parents=True, exist_ok=True)
        (OUT / n).write_text(body)
    print(f"wrote {len(files) + len(owned) - kept} files to {OUT.relative_to(REPO)}"
          + (f"; kept {kept} hand-owned files" if kept else ""))


if __name__ == "__main__":
    main()
