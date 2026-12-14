#!/usr/bin/env python3
"""Convert the lab-overview figure pages into one editable draw.io file.

Reads docs/lab-overview/figure-*.html and writes docs/lab-overview/lab-overview.drawio
with one page per figure:

  figures 1-3   the inline SVG diagram, rebuilt from draw.io shapes: boxes carry their
                own labels, boxes inside a frame are children of it, and lines are
                attached to the boxes they touch, so things move together
  figures 4,5,7 the table, as a grid of cells
  figure 6      the loop, as a row of step boxes joined by arrows

Each page also carries the figure's title, caption and any side notes as text.

  overview_to_drawio.py            write the file
  overview_to_drawio.py --check    exit 1 if the committed file differs

The HTML pages stay the source: re-run this after editing them. Hand edits made to
the .drawio file are overwritten. Pure standard library.
"""
import html
import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import quoteattr

SRC = Path(__file__).resolve().parent.parent / "docs" / "lab-overview"
OUT = SRC / "lab-overview.drawio"

INK, MUTED, RULE, NODE = "#16212e", "#5a6878", "#cfd6de", "#e8edf2"
TUNNEL, SPOOF = "#0d7a80", "#b45f06"
LEAK, LEAK_BG, OK, OK_BG = "#b3261e", "#f9dcd9", "#1c6b3a", "#d9efe0"
MONO = "Courier New"
PAGE_W = 960

RECT = {  # svg class -> fill, stroke, width, dashed
    "n": (NODE, INK, 1.2, False), "n2": ("none", INK, 1.2, False), "dut": (NODE, INK, 2.6, False),
    "frame": ("none", MUTED, 1.1, True), "gate": (OK_BG, OK, 1.6, False),
}
TEXT = {  # svg class -> colour, size, bold, mono
    "t": (INK, 13, False, False), "tb": (INK, 13.5, True, False), "ts": (MUTED, 11.5, False, True),
    "tt": (TUNNEL, 12, True, False), "ta": (SPOOF, 12, True, False), "tok": (OK, 12, True, False),
}
LINE = {  # svg class -> colour, width, draw.io dash pattern
    "wire": (INK, 1.4, None), "atk": (SPOOF, 2.4, None), "tun": (TUNNEL, 2.2, "3 2"), "dev": (TUNNEL, 1.4, "1 3"),
}


def num(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


class Page:
    def __init__(self, pid, name):
        self.pid, self.name, self.cells, self.n = pid, name, [], 0

    def nid(self, hint="c"):
        self.n += 1
        return f"{self.pid}-{hint}{self.n}"

    def vertex(self, value, style, x, y, w, h, parent="1", hint="v"):
        cid = self.nid(hint)
        self.cells.append(
            f'<mxCell id={quoteattr(cid)} value={quoteattr(value)} style="{style}" vertex="1" parent={quoteattr(parent)}>'
            f'<mxGeometry x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" as="geometry"/></mxCell>')
        return cid

    def edge(self, style, src=None, dst=None, p1=None, p2=None, via=()):
        geo = ""
        if src is None:
            geo += f'<mxPoint x="{num(p1[0])}" y="{num(p1[1])}" as="sourcePoint"/>'
        if dst is None:
            geo += f'<mxPoint x="{num(p2[0])}" y="{num(p2[1])}" as="targetPoint"/>'
        if via:
            geo += '<Array as="points">' + "".join(f'<mxPoint x="{num(x)}" y="{num(y)}"/>' for x, y in via) + "</Array>"
        ends = (f" source={quoteattr(src)}" if src else "") + (f" target={quoteattr(dst)}" if dst else "")
        self.cells.append(f'<mxCell id={quoteattr(self.nid("e"))} value="" style="{style}" edge="1" parent="1"{ends}>'
                          f'<mxGeometry relative="1" as="geometry">{geo}</mxGeometry></mxCell>')

    def text(self, value, x, y, w, h, size=13, color=INK, align="left", parent="1", bold=False, wrap=True):
        style = (f"text;html=1;strokeColor=none;fillColor=none;align={align};verticalAlign=top;spacing=0;"
                 f"fontSize={num(size)};fontColor={color};fontFamily=Helvetica;"
                 + ("whiteSpace=wrap;" if wrap else "") + ("fontStyle=1;" if bold else ""))
        return self.vertex(value, style, x, y, w, h, parent, "t")

    def xml(self, height):
        return (f'<diagram id={quoteattr(self.pid)} name={quoteattr(self.name)}>\n'
                f'<mxGraphModel dx="{PAGE_W}" dy="{num(height)}" grid="0" gridSize="10" guides="1" tooltips="1" '
                f'connect="1" arrows="1" fold="1" page="0" pageWidth="{PAGE_W}" pageHeight="{num(height)}" '
                'background="#ffffff" adaptiveColors="none">\n<root>\n<mxCell id="0"/>\n<mxCell id="1" parent="0"/>\n'
                + "\n".join(self.cells) + "\n</root>\n</mxGraphModel>\n</diagram>")


# --------------------------------------------------------------------------
# small HTML helpers
# --------------------------------------------------------------------------
def rich(fragment):
    """Inline HTML from the page -> the subset draw.io labels render."""
    s = re.sub(r"<(code|span class=\"mono\")>(.*?)</(code|span)>", rf'<font face="{MONO}">\2</font>', fragment, flags=re.S)
    s = re.sub(r"</?(?!b>|/b>|font|/font)[a-zA-Z][^>]*>", "", s)
    return re.sub(r"\s+", " ", s).strip()


def plain(fragment):
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def lines_for(text_html, width, size=13):
    chars = max(8, int(width / (size * 0.52)))
    return max(1, math.ceil(len(plain(text_html)) / chars))


def para(page, text_html, y, size=13, color=MUTED, width=PAGE_W - 40):
    h = lines_for(text_html, width, size) * (size + 5) + 6
    page.text(rich(text_html), 20, y, width, h, size=size, color=color)
    return y + h + 8


# --------------------------------------------------------------------------
# figures 1-3: SVG -> shapes
# --------------------------------------------------------------------------
def bezier(p0, p1, p2, p3, t):
    u = 1 - t
    return tuple(u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d for a, b, c, d in zip(p0, p1, p2, p3))


def svg_figure(page, svg_text, y0):
    svg_text = re.sub(r"<!--.*?-->", "", svg_text, flags=re.S)
    svg_text = re.sub(r"<svg ", '<svg xmlns:x="x" ', svg_text, count=1) if "xmlns" in svg_text else svg_text
    root = ET.fromstring(re.sub(r'\sxmlns="[^"]+"', "", svg_text, count=1))
    height = float(root.get("viewBox").split()[3])
    rects, texts, lines = [], [], []
    for el in root.iter():
        cls = el.get("class", "")
        if el.tag == "rect" and cls in RECT:
            x, y, w, h = (float(el.get(k)) for k in ("x", "y", "width", "height"))
            m = re.search(r"stroke:(#[0-9a-fA-F]+)", el.get("style", ""))
            rects.append(dict(x=x, y=y, w=w, h=h, cls=cls, stroke=m.group(1) if m else None, kids=[], texts=[]))
        elif el.tag == "text" and cls in TEXT:
            texts.append(dict(x=float(el.get("x")), y=float(el.get("y")), cls=cls, s="".join(el.itertext()),
                              anchor=el.get("text-anchor", "start")))
        elif el.tag in ("line", "path") and cls in LINE:
            if el.tag == "line":
                pts = [(float(el.get("x1")), float(el.get("y1"))), (float(el.get("x2")), float(el.get("y2")))]
                via = []
            else:
                v = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", el.get("d"))]
                c = [(v[i], v[i + 1]) for i in range(0, 8, 2)]
                pts, via = [c[0], c[3]], [bezier(*c, t) for t in (0.15, 0.3, 0.5, 0.7, 0.85)]
            lines.append(dict(pts=pts, via=via, cls=cls, arrow=bool(el.get("marker-end")),
                              dash="2 1" if el.get("stroke-dasharray") else None))

    def inside(r, x, y, pad=0):
        return r["x"] - pad <= x <= r["x"] + r["w"] + pad and r["y"] - pad <= y <= r["y"] + r["h"] + pad

    def innermost(x, y, skip=None):
        hit = [r for r in rects if r is not skip and inside(r, x, y)]
        return min(hit, key=lambda r: r["w"] * r["h"]) if hit else None

    for r in rects:
        r["parent"] = innermost(r["x"] + 1, r["y"] + 1, skip=r)
        if r["parent"] and r["parent"]["w"] * r["parent"]["h"] <= r["w"] * r["h"]:
            r["parent"] = None
    for r in rects:
        if r["parent"]:
            r["parent"]["kids"].append(r)
    free = []
    for t in texts:
        r = innermost(t["x"], t["y"] - 4)
        # in a box that holds other boxes, only the heading row is its label
        if r and (not r["kids"] or t["y"] < min(k["y"] for k in r["kids"])):
            r["texts"].append(t)
        else:
            free.append((t, r))

    def frag(t):
        color, size, bold, mono = TEXT[t["cls"]]
        s = html.escape(t["s"])
        s = f'<font face="{MONO}">{s}</font>' if mono else s
        s = f"<b>{s}</b>" if bold else s
        return f'<span style="font-size:{num(size)}px;color:{color}">{s}</span>'

    for r in sorted(rects, key=lambda r: -r["w"] * r["h"]):  # parents before children
        fill, stroke, sw, dashed = RECT[r["cls"]]
        rows = {}
        for t in sorted(r["texts"], key=lambda t: (t["y"], t["x"])):
            rows.setdefault(t["y"], []).append(frag(t))
        label = "<br>".join("&nbsp;&nbsp;&nbsp;".join(v) for v in rows.values())
        top = bool(r["kids"])
        left = any(t["anchor"] == "start" for t in r["texts"])
        style = (f"rounded=1;arcSize=6;absoluteArcSize=0;html=1;whiteSpace=wrap;fillColor={fill};"
                 f"strokeColor={r['stroke'] or stroke};strokeWidth={num(sw)};fontFamily=Helvetica;fontSize=13;"
                 f"fontColor={INK};align={'left' if left else 'center'};verticalAlign={'top' if top else 'middle'};"
                 + ("spacingLeft=14;" if left else "") + ("spacingTop=4;" if top else "")
                 + ("dashed=1;dashPattern=5 4;" if dashed else "")
                 + ("container=1;collapsible=0;recursiveResize=0;" if r["kids"] else ""))
        p = r["parent"]
        r["id"] = page.vertex(label, style, r["x"] - (p["x"] if p else 0), r["y"] - (p["y"] if p else -y0),
                              r["w"], r["h"], p["id"] if p else "1", "box")

    for t, r in free:
        color, size, bold, mono = TEXT[t["cls"]]
        w = len(t["s"]) * size * (0.62 if mono else 0.58) + 8
        x = t["x"] - {"middle": w / 2, "end": w, "start": 0}[t["anchor"]]
        y = t["y"] - size - 1
        align = {"middle": "center", "end": "right", "start": "left"}[t["anchor"]]
        val = html.escape(t["s"])
        page.text(f'<font face="{MONO}">{val}</font>' if mono else val, x - (r["x"] if r else 0),
                  y - (r["y"] if r else -y0), w, size + 6, size=size, color=color, align=align,
                  parent=r["id"] if r else "1", bold=bold, wrap=False)

    def attach(pt):
        """The box whose outline this point touches, and where on it (0..1, 0..1)."""
        best = None
        for r in rects:
            if r["kids"] or not inside(r, *pt, pad=4):
                continue
            fx = min(1, max(0, (pt[0] - r["x"]) / r["w"]))
            fy = min(1, max(0, (pt[1] - r["y"]) / r["h"]))
            edge = min(abs(pt[0] - r["x"]), abs(pt[0] - r["x"] - r["w"]), abs(pt[1] - r["y"]), abs(pt[1] - r["y"] - r["h"]))
            if edge <= 4 and (best is None or edge < best[0]):
                if abs(pt[0] - r["x"]) <= 4: fx = 0
                if abs(pt[0] - r["x"] - r["w"]) <= 4: fx = 1
                if abs(pt[1] - r["y"]) <= 4: fy = 0
                if abs(pt[1] - r["y"] - r["h"]) <= 4: fy = 1
                best = (edge, r["id"], fx, fy)
        return best

    for l in lines:
        color, sw, dash = LINE[l["cls"]]
        dash = l["dash"] or dash
        style = (f"html=1;rounded=0;strokeColor={color};strokeWidth={num(sw)};startArrow=none;"
                 f"endArrow={'block' if l['arrow'] else 'none'};endFill=1;endSize=5;"
                 + (f"dashed=1;dashPattern={dash};" if dash else "") + ("curved=1;" if l["via"] else ""))
        a, b = attach(l["pts"][0]), attach(l["pts"][1])
        if a:
            style += f"exitX={num(a[2])};exitY={num(a[3])};exitDx=0;exitDy=0;"
        if b:
            style += f"entryX={num(b[2])};entryY={num(b[3])};entryDx=0;entryDy=0;"
        off = lambda p: (p[0], p[1] + y0)
        page.edge(style, a[1] if a else None, b[1] if b else None, off(l["pts"][0]), off(l["pts"][1]),
                  [off(p) for p in l["via"]])
    return y0 + height


def legend(page, y):
    x = 20
    for label, color, sw, dash in (("physical link", INK, 1.4, None), ("ASA-to-ASA tunnel", TUNNEL, 2.2, "3 2"),
                                   ("device tunnel inside it", TUNNEL, 1.4, "1 3"), ("attacker link", SPOOF, 2.4, None)):
        page.edge(f"html=1;endArrow=none;strokeColor={color};strokeWidth={num(sw)};"
                  + (f"dashed=1;dashPattern={dash};" if dash else ""), p1=(x, y + 9), p2=(x + 34, y + 9))
        w = len(label) * 7 + 10
        page.text(label, x + 42, y, w, 18, size=12, color=MUTED, wrap=False)
        x += 42 + w + 16
    return y + 30


# --------------------------------------------------------------------------
# tables, steps, cards
# --------------------------------------------------------------------------
def grid(page, rows, widths, y0, x0=20):
    """rows: list of rows; a cell is (html, kind, colspan, rowspan), kind in head/reach/drop/first/''."""
    xs = [x0]
    for w in widths:
        xs.append(xs[-1] + w)
    # place cells on an occupancy grid first, so row heights can be worked out
    placed, taken = [], set()
    for ri, row in enumerate(rows):
        ci = 0
        for text, kind, cs, rs in row:
            while (ri, ci) in taken:
                ci += 1
            for a in range(rs):
                for b in range(cs):
                    taken.add((ri + a, ci + b))
            placed.append((ri, ci, cs, rs, text, kind))
            ci += cs
    heights = [0] * len(rows)
    for ri, ci, cs, rs, text, kind in placed:
        if rs == 1:
            w = xs[ci + cs] - xs[ci] - 16
            heights[ri] = max(heights[ri], lines_for(text, w, 12) * 16 + 14)
    ys = [y0]
    for h in heights:
        ys.append(ys[-1] + max(h, 30))
    group = page.vertex("", "group;", x0, y0, xs[-1] - x0, ys[-1] - y0, "1", "table")
    for ri, ci, cs, rs, text, kind in placed:
        fill, color, bold, align = "#ffffff", INK, False, "left"
        if kind == "head":
            fill, bold = NODE, True
        elif kind == "reach":
            fill, color, bold, align = LEAK_BG, LEAK, True, "center"
        elif kind == "drop":
            fill, color, bold, align = OK_BG, OK, True, "center"
        if "c" in kind.split("+"):
            align = "center"
        kind0 = kind.split("+")[0]
        if kind0 == "head":
            fill, bold = NODE, True
        style = (f"rounded=0;html=1;whiteSpace=wrap;fillColor={fill};strokeColor={RULE};fontColor={color};"
                 f"fontSize=12;fontFamily=Helvetica;align={align};verticalAlign=middle;spacingLeft=8;spacingRight=8;"
                 + ("fontStyle=1;" if bold else ""))
        page.vertex(rich(text), style, xs[ci] - x0, ys[ri] - y0, xs[ci + cs] - xs[ci], ys[ri + rs] - ys[ri], group, "cell")
    return ys[-1] + 12


def html_table(table_html):
    rows = []
    for tr in re.findall(r"<tr>(.*?)</tr>", table_html, re.S):
        row = []
        for tag, attrs, body in re.findall(r"<(th|td)([^>]*)>(.*?)</\1>", tr, re.S):
            cls = re.search(r'class="([^"]*)"', attrs)
            cls = cls.group(1).split() if cls else []
            kind = "head" if tag == "th" else ("reach" if "reach" in cls else "drop" if "drop" in cls else "")
            if "c" in cls and kind in ("head", ""):
                kind += "+c"
            span = lambda k: int((re.search(rf'{k}="(\d+)"', attrs) or [0, 1])[1])
            row.append((body, kind, span("colspan"), span("rowspan")))
        rows.append(row)
    return rows


def cards(page, section, y):
    found = re.findall(r'<div class="card">\s*<h3>(.*?)</h3>\s*<ul>(.*?)</ul>', section, re.S)
    if not found:
        return y
    w = (PAGE_W - 40 - 16) / len(found)
    tall = 0
    for i, (title, ul) in enumerate(found):
        items = re.findall(r"<li>(.*?)</li>", ul, re.S)
        h = 34 + sum(lines_for(it, w - 40, 12) * 17 + 4 for it in items) + 10
        tall = max(tall, h)
    for i, (title, ul) in enumerate(found):
        items = re.findall(r"<li>(.*?)</li>", ul, re.S)
        label = f"<b>{rich(title)}</b><ul style=\"margin:6px 0 0 0;padding-left:18px\">" + "".join(
            f"<li>{rich(it)}</li>" for it in items) + "</ul>"
        page.vertex(label, f"rounded=1;arcSize=4;html=1;whiteSpace=wrap;fillColor=#ffffff;strokeColor={RULE};"
                    f"fontColor={INK};fontSize=12;fontFamily=Helvetica;align=left;verticalAlign=top;"
                    "spacingLeft=14;spacingRight=10;spacingTop=8;", 20 + i * (w + 16), y, w, tall, "1", "card")
    return y + tall + 12


def steps(page, ol, y):
    items = re.findall(r"<li><b>(.*?)</b>(.*?)</li>", ol, re.S)
    gap = 14
    w = (PAGE_W - 40 - gap * (len(items) - 1)) / len(items)
    h = 30 + max(lines_for(d, w - 16, 11.5) for _, d in items) * 15 + 26
    prev = None
    for i, (title, desc) in enumerate(items):
        label = (f'<font color="{MUTED}" face="{MONO}" style="font-size:11px">{i + 1}</font><br>'
                 f"<b>{rich(title)}</b><br><span style=\"font-size:11.5px\">{rich(desc)}</span>")
        cid = page.vertex(label, f"rounded=1;arcSize=6;html=1;whiteSpace=wrap;fillColor=#ffffff;strokeColor={TUNNEL};"
                          f"strokeWidth=1.6;fontColor={INK};fontSize=12.5;fontFamily=Helvetica;align=left;"
                          "verticalAlign=top;spacingLeft=8;spacingRight=6;spacingTop=4;",
                          20 + i * (w + gap), y, w, h, "1", "step")
        if prev:
            page.edge(f"html=1;rounded=0;strokeColor={MUTED};strokeWidth=1.4;endArrow=block;endFill=1;endSize=4;"
                      "exitX=1;exitY=0.5;exitDx=0;exitDy=0;entryX=0;entryY=0.5;entryDx=0;entryDy=0;", prev, cid)
        prev = cid
    return y + h + 16


# --------------------------------------------------------------------------
def build():
    pages = []
    files = sorted(SRC.glob("figure-*.html"))
    if not files:
        sys.exit(f"no figure pages in {SRC}")
    for f in files:
        section = re.search(r"<section>(.*?)</section>", f.read_text(), re.S).group(1)
        label = plain(re.search(r'<div class="num">(.*?)</div>', section).group(1))
        title = re.search(r"<h2>(.*?)</h2>", section, re.S).group(1)
        n = re.match(r"Figure (\d+)", label).group(1)
        page = Page(f"fig{n}", f"{label.replace(' · ', ': ')}")
        page.text(html.escape(label.upper()), 20, 10, 600, 16, size=11, color=MUTED, wrap=False)
        page.text(rich(title), 20, 28, PAGE_W - 40, 30, size=20, bold=True, wrap=False)
        y = 70
        intro = re.search(r"</h2>\s*<p>(.*?)</p>", section, re.S)
        if intro:
            y = para(page, intro.group(1), y, color=INK)
        svg = re.search(r"<svg.*?</svg>", section, re.S)
        table = re.search(r"<table>(.*?)</table>", section, re.S)
        fix = re.search(r'<dl class="fix">(.*?)</dl>', section, re.S)
        ol = re.search(r'<ol class="steps">(.*?)</ol>', section, re.S)
        if svg:
            y = svg_figure(page, svg.group(0), y) + 10
        elif table:
            rows = html_table(table.group(1))
            cols = max(sum(c[2] for c in r) for r in rows)
            first = 170
            widths = [first] + [(PAGE_W - 40 - first) / (cols - 1)] * (cols - 1)
            y = grid(page, rows, widths, y)
        elif fix:
            head = re.findall(r'<div class="h">(.*?)</div>', fix.group(1), re.S)
            body = re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>\s*<dd>(.*?)</dd>", fix.group(1), re.S)
            rows = [[(h, "head", 1, 1) for h in head]] + [[(f"<b>{a}</b>", "", 1, 1), (b, "", 1, 1), (c, "", 1, 1)]
                                                          for a, b, c in body]
            y = grid(page, rows, [210, 370, 340], y)
        elif ol:
            y = steps(page, ol.group(1), y)
        cap = re.search(r"<figcaption>(.*?)</figcaption>", section, re.S)
        if cap:
            y = para(page, cap.group(1), y)
        if 'class="legend"' in section:
            y = legend(page, y)
        y = cards(page, section, y)
        pages.append(page.xml(y + 10))
    return '<mxfile host="overview_to_drawio.py" type="device">\n' + "\n".join(pages) + "\n</mxfile>\n"


if __name__ == "__main__":
    out = build()
    ET.fromstring(out)  # must be well-formed
    if "--check" in sys.argv:
        stale = not OUT.exists() or OUT.read_text() != out
        print("stale: docs/lab-overview/lab-overview.drawio" if stale else "docs/lab-overview/lab-overview.drawio is current")
        sys.exit(1 if stale else 0)
    OUT.write_text(out)
    print(f"wrote {OUT.relative_to(SRC.parent.parent)} ({out.count('<diagram ')} pages)")
