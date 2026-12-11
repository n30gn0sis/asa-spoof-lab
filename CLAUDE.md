# CLAUDE.md — asa-spoof-lab

Read `HANDOFF.md` first. It holds the full scenario, addressing, security model,
and open TODOs carried over from the chat that scaffolded this repo.

## What this is

A containerlab lab that tests whether a Cisco ASA blocks a WAN packet
spoofing a remote tunneling device's public IP. The device under test is the
Left ASA (`containerlab/configs/asa-l.cfg`). Baseline config BLOCKS the spoof via
two independent layers; `misconfigs/` isolates the failures that let it through.

## Layout

- `containerlab/` — topology, ASA startup-configs, Linux boot scripts, misconfig snippets
- `common/`       — strongSwan device configs, scapy spoof test, asa-l verify cheat-sheet
- `transparent/`  — DRAFT Layer 2 variant (ASA as bump-in-the-wire); no recorded run
- `tools/`        — DRAFT second matrix driver (`run_matrix.py`); not the driver of record
- `docs/scenarios/` — generated scenario diagrams (draw.io + SVG) and misconfig summaries; PILOT subset.
  Regenerate with `tools/gen_scenarios.py` (never hand-edit `rows.drawio`); analysis prose lives in `tools/scenario_notes.toml`

Everything under `transparent/` and `tools/` is unverified. See HANDOFF.md for the
known gaps before trusting or running either.

## Conventions

- ASA tunnels use PSK by design (lab simplification); production design uses cert auth. Don't swap unasked.
- Secrets in this repo are lab placeholders (PSKs, `enable password cisco`). Never commit a real key, cert, or licensed qcow2.
- `.qcow2` images are NOT in the repo and must not be committed — they're licensed and large.

## Running

Lab server is an Ubuntu 24.04 VM on Proxmox or vSphere with nested virt exposed. See HANDOFF.md.
`sudo containerlab deploy -t containerlab/asa-spoof.clab.yml`, then `containerlab/scripts/post-deploy.sh`.
Run ASA commands with `containerlab/scripts/asa.exp <node> "<cmd>" ...`.

## Next up

The misconfig-matrix driver is `containerlab/scripts/matrix.sh` (apply pair -> fire
spoof -> capture -> roll back -> log vs expected). `common/lint_asa.py` is the static
check (no lab needed). Verified results: `docs/matrix-results-2026-12-09.md`.
See HANDOFF.md "TODOs".
