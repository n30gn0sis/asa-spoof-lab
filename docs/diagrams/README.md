# Diagrams

Editable draw.io sources, one page per diagram. Open with the draw.io desktop
app or app.diagrams.net.

- `routed.drawio` - the verified routed lab: topology, baseline, one Left ASA
  close-up per misconfiguration (changed element in red, lab case numbers and
  drop reasons from `../matrix-results-2026-12-09.md`), tunnel D up vs down,
  and the 40-case test matrix.
- `transparent.drawio` - the transparent variant. PREDICTED from config
  analysis, not tested; several pages contradict `transparent/README.md`.
  Update in place once the transparent lab has been run.

Exported images are not committed (`export/` is ignored). To export page N
(1-based) with the draw.io desktop CLI:

    draw.io -x -f png -b 12 -s 1.5 -p N -o export/routed-N.png routed.drawio
