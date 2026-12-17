# HANDOFF — ASA spoofing misconfiguration lab

Context carried over from the chat that built this. A fresh Claude Code session
has none of that conversation, so this file is the source of truth for intent and
decisions. Read it first.

Multi-vendor follow-on: `docs/handoff-fw-spoof-lab.md` is the handoff for a new repo,
`fw-spoof-lab`, that builds other vendors' versions of this lab (Palo Alto first).

## What this lab is

A reproducible lab that proves how a Cisco ASA should block a WAN packet that
**spoofs a remote tunneling device's public IP** to reach a local tunneling
device — and which misconfigurations let it through.

It models a scenario that evolved over the design conversation:

- **Left network (Net 1):** a tunneling instance (IPsec) on a routed public DMZ
  behind the **Left ASA**. Address 203.0.113.2, no NAT.
- **Right-1 (Net 2):** a tunneling instance, public IP 198.51.100.20. In the
  FINAL scenario a **new Right-1 ASA** was added, so the Right-1 device now sits
  on a DMZ behind it and its device tunnel rides inside an ASA-to-ASA tunnel.
- **Right-2 (Net 3):** a tunneling device (10.3.1.10) inside, behind the
  **Right-2 ASA**, already tunneled to the Left ASA.

Tunnels:
- **B** = Left ASA <-> Right-2 ASA (IKEv2 VTI). Device tunnel **C** rides inside B.
- **D** = Left ASA <-> Right-1 ASA (IKEv2 VTI, the new one). Device tunnel **A**
  rides inside D.

The device under test is the **Left ASA (asa-l)**.

## The security model being tested

A spoofed packet (src 198.51.100.20 -> dst 203.0.113.2) arriving on asa-l's
OUTSIDE interface must be blocked by TWO independent layers:

1. **No outside permit toward the DMZ device.** The outside interface has no
   access-group permitting anything to 203.0.113.2. Device tunnels are permitted
   only on their own VTI interfaces.
2. **Anti-spoof.** `ip verify reverse-path interface outside` + a floating
   `route Null0 198.51.100.20/32 ... 250`. With tunnel D up, the route to that
   source is the VTI; with D down, Null0 takes over. Either way the source is
   never valid arriving on outside.

A packet gets through only if ONE group-1 failure AND ONE group-2 failure are
both present. The `misconfigs/` folder isolates each one; `misconfigs/README.md`
holds the full pair matrix.

## Addressing (all placeholders, kept consistent across the lab)

| Node    | Interface      | Address          |
|---------|----------------|------------------|
| asa-l   | Gig0/0 outside | 100.64.1.1/30    |
| asa-l   | Gig0/1 dmz     | 203.0.113.1/29   |
| tun-l   | eth1           | 203.0.113.2/29   |
| asa-r1  | Gig0/0 outside | 100.64.2.1/30    |
| asa-r1  | Gig0/1 dmz     | 198.51.100.17/29 |
| tun-r1  | eth1           | 198.51.100.20/29 |
| asa-r2  | Gig0/0 outside | 100.64.3.1/30    |
| asa-r2  | Gig0/1 inside  | 10.3.1.1/24      |
| tun-r2  | eth1           | 10.3.1.10/24     |
| wan     | core router    | 100.64.x.2 each  |
| attacker| eth1           | 100.64.9.2/30    |

WAN core routes 203.0.113.0/29 -> 100.64.1.1 and 198.51.100.16/29 -> 100.64.2.1,
with rp_filter OFF so the spoof actually reaches asa-l (the device under test).

## Lab server (where containerlab runs)

An **Ubuntu 24.04 VM** on either Proxmox or vSphere. Critical prerequisite on
both: nested virtualization must be exposed to that VM, or the ASAv (a QEMU VM
inside the container) never boots. Size it 6-8 vCPU, 16 GB RAM, 60-100 GB disk.
In the guest, `egrep -c '(vmx|svm)' /proc/cpuinfo` must be > 0 and `/dev/kvm`
must exist. Install Docker, containerlab, `expect` and `sshpass`.

### Proxmox (where the lab was built and verified)

- Host: `cat /sys/module/kvm_intel/parameters/nested` (or `kvm_amd`) must be `Y`/`1`.
- VM: CPU type `host` (this is what exposes VT-x/AMD-V to the guest), machine q35,
  virtio disk and NIC. Built from the Ubuntu 24.04 cloud image with cloud-init.
- The verified run used PVE 9.3, 8 vCPU, 16 GB RAM, 100 GB disk.

### vSphere

- vSphere: VM powered off -> Edit Settings -> CPU -> "Expose hardware assisted
  virtualization to the guest OS" (or advanced param `vhv.enable = TRUE`).
- Verify in guest: `egrep -c '(vmx|svm)' /proc/cpuinfo` > 0 and `kvm-ok` passes.
- EVC baseline on the cluster can strip VT-x even with vhv.enable set — check with
  the vSphere admin if `/proc/cpuinfo` still shows no vmx.
- Give the VM a memory reservation for its 16 GB.
- ASAv image must be built with the **srl-labs fork** of vrnetlab, not upstream.

## How to run the test

0. Once per lab server: `docker build -t asa-spoof/tools:latest containerlab/devices`
   (Linux node image with strongSwan + scapy) and `apt-get install -y expect sshpass`.
1. `sudo containerlab deploy -t containerlab/asa-spoof.clab.yml` (ASAv ~5-7 min to healthy),
   then `containerlab/scripts/post-deploy.sh` (waits for healthy, clears the ASA 9.24
   forced first-login password change so scripted SSH works).
2. `post-deploy.sh` also brings up device tunnels A and C from tun-l. To do it by hand:
   `swanctl --initiate --child a` and `swanctl --initiate --child c`.
3. On tun-l, capture only the spoofed packets (legit tunnel traffic shares the source IP):
   `tcpdump -ni eth1 '(esp and ip[20:4]=0xdeadbeef) or (udp port 500 and udp[8:4]=0)'`.
4. On attacker: `python3 /spoof_test.py`.
5. On asa-l: run the checks in `common/verify-on-asa-l.txt`, e.g.
   `containerlab/scripts/asa.exp asa-l "show asp drop"`.
6. Apply one group-1 + one group-2 snippet, re-fire, record whether tun-l sees it.
7. Repeat with tunnel D shut to exercise the missing-Null0 case.

## Verified baseline (2026-12-09, ASAv 9.24(10)1, containerlab 0.83.0)

- ASA tunnels B and D up; device tunnels A and C up and passing traffic through them.
- Spoof fired from attacker: both packets reach asa-l outside, asa-l counts 2 x
  `rpf-violated`, tun-l sees nothing. Layer 2 (anti-spoof) drops first, so layer 1
  (no outside permit) is only exercised once a group-2 misconfig is applied.

## containerlab-specific gotchas (all handled in the configs)

- vrnetlab pushes the startup-config over the serial console: `terminal width 511`
  must be line 1 and the configs must be pure ASCII, or the push hangs.
- vrnetlab owns `route management 0.0.0.0 0.0.0.0`; a second default via outside is
  rejected, so asa-r1/asa-r2 use `route outside 100.64.0.0 255.255.0.0` instead.
- ASAv uses 169.254.1.0 on Internal-Data0/0, so tunnel D's link is 169.254.11.0/30.
- strongSwan needs `mobike = no`, otherwise IKE_AUTH moves to UDP 4500, which the
  ASA ACLs do not permit.
- ASA access: SSH as `admin` / `CiscoAsa1!` (vrnetlab default) via `scripts/asa.exp`;
  serial console is `telnet 127.0.0.1 5000` inside each ASA container.

## Static check (no lab needed)

`python3 common/lint_asa.py containerlab/configs/asa-l.cfg` flags the misconfigs from
the config text and predicts REACHES/DROP with tunnel D up and down. `--apply <snippet>`
lints with snippets applied; `--matrix containerlab/misconfigs --compare <results.csv>`
checks every pair against a lab run (40 of 40 agree with the verified run).

## Transparent (Layer 2) variant — `transparent/` (DRAFT, no recorded run)

Scaffolded in the design chat, added to the repo after the routed lab was
verified. The Left ASA runs in transparent mode as a bump-in-the-wire on the
black (ciphertext) side of the Left encryptor (TACLANE stand-in). The encryptor
keeps 203.0.113.2 and is its OWN IPsec endpoint; the ASA only bridges + filters
(no VTI — VTI is routed-mode only).

Key point: transparent mode loses the routing-based anti-spoof layer, so defense
is ACL + ARP inspection + EtherType discipline, and most filtering failures are
**single-failure** (one loose rule lets traffic in). Expecting the routed
two-layer protection after switching to transparent IS the misconfiguration.

Files: `transparent/configs/asa-l-tp.cfg`, `transparent/misconfigs/t1..t7`,
`transparent/transparent-asa-spoof.clab.yml`, `transparent/README.md` (matrix +
the two attacker positions: external vs same-segment for the ARP-inspection test).

Known gaps, found by reading it against the verified routed lab (none tested yet):

- Topology names `vrnetlab/vr-asav:9.23.1` and plain `wbitt/network-multitool`;
  the lab server has `vrnetlab/cisco_asav:9-24-10-1` and `asa-spoof/tools:latest`.
  The tp boot scripts try to install strongSwan/scapy at boot, which failed in the
  routed bring-up (hence the baked image).
- `asa-l-tp.cfg` has no `terminal width 511` line 1 and is not pure ASCII; so are
  the `t*.cfg` snippets. Both hung the vrnetlab config push in the routed lab.
- The baseline ACL permits `R1-DEV -> TUN-L` IKE/ESP on outside, which is exactly
  what the external spoof looks like, and 198.51.100.20 is not on the bridged
  segment, so ARP inspection never sees it. The README's "baseline = spoof
  BLOCKED" is therefore expected to be FALSE for the external attacker. Test this
  first; it may change the whole expected matrix.
- Static ARP entries use made-up MACs (0050.56aa.0002 / .0020) that the containers
  will not have; with ARP inspection on, tun-l's own ARP would be dropped.
- `t1` and `t3` have no machine-readable rollback; `t2`/`t5`/`t6` are not in
  `tools/matrix_transparent.yaml`; the `seg-attacker` node is only a comment.

## Second matrix driver — `tools/` (DRAFT, no recorded run)

`tools/run_matrix.py` (netmiko + docker exec) with `matrix_routed.yaml` and
`matrix_transparent.yaml`, from the same chat scaffold. It overlaps the verified
`containerlab/scripts/matrix.sh` and is NOT the routed driver of record. Known gaps:

- `matrix_routed.yaml` expects leftover-passthru + leftover-hostroute to REACH with
  D up; the lab measured DROP (case 7), REACHES only with D down (case 27).
- Capture filter `udp port 500 or esp` also matches real device-tunnel traffic;
  `matrix.sh` matches only the spoof's own packets.
- "Tunnel D down" is `no crypto ikev2 enable outside`, which drops tunnel B too.
- Rollback is read only from lines after `! rollback:`, so `t1`/`t3` are never undone.
- `bootstrap-ssh.cfg` sets admin/admin; the vrnetlab image already has SSH as
  `admin` / `CiscoAsa1!` and `scripts/asa.exp` uses that.

## Scenario diagrams and misconfiguration summaries - `docs/scenarios/`

For network/security peers reviewing the design. Covers the 40 verified routed rows
only; the transparent variant is deliberately left out until it has a recorded run.

- `tools/gen_scenarios.py` parses the latest `docs/matrix-results-*.md` and writes
  `scenarios.html` (self-contained), `scenarios.md`, `rows.md`, `rows.drawio` (one page
  per row) and `svg/row-NN.svg`. All of these are generated: do not hand-edit.
- The 40 rows collapse to 10 network states (outside filter open? / what uRPF does with
  the forged source / tunnel D). `grouped/state-NN.drawio` + `.svg` are generated once,
  then HAND-OWNED: edit in draw.io, export SVG over the file of the same name, re-run
  the generator so the HTML picks it up. `--regen-grouped` discards hand edits.
- The generator models asa-l as two checks in order (uRPF, then the outside filter) and
  aborts if any measured row disagrees with that model, rather than drawing it.
- `tools/scenario_notes.toml` holds the judgement part of each summary (how it gets into
  production, detection commands, remediation). It is marked DRAFT - pending review and
  has NOT been tested on the lab; everything else in a summary comes from the repo.
- `tools/gen_scenarios.py --check` exits 1 if generated output is stale or if the rows a
  hand-owned diagram cites changed (`grouped/manifest.tsv`). Run it after every matrix run.

## TODOs

- [ ] **Review the scenario analysis prose** - `tools/scenario_notes.toml`, all seven
      entries, then change their `status`. Open `docs/scenarios/*.drawio` in draw.io once
      to confirm they render as the SVGs do (not checked: no draw.io in the build session).

- [ ] **Transparent tests** - bring `transparent/` up on the lab server, settle the
      baseline question above, then run and record its matrix. Decide whether the
      driver is `tools/run_matrix.py` (fixed) or a transparent mode for `matrix.sh`.
- [x] **Matrix driver script** - built: `containerlab/scripts/matrix.sh` (SSH-based,
      `--full` for all 40 combinations; results under `containerlab/results/`).
      Original note: — a bash runner that, per misconfig pair: applies
      the snippet over SSH/console to asa-l, fires the spoof from attacker,
      captures tun-l + `show asp drop`, rolls back, and logs PASS/FAIL vs the
      expected matrix. This is the main next piece.
- [x] **Static check** - built as a plain config linter, `common/lint_asa.py`
      (decision: text checks only, no Batfish). Original note: flag the same misconfigs straight from the
      configs (no boot): outside ACL permitting the DMZ host, missing uRPF,
      missing Null0, stale host route. Lets you catch them without the lab.
- [x] **Unlicensed-ASAv cipher fallback** (not needed: unlicensed 9.24(10)1 shows
      Encryption-3DES-AES Enabled and AES-GCM-256 tunnels come up)
      Original note: — demo-mode ASAv may lack AES-GCM-256.
      If `show version | include Encryption` is bare, add CBC/3DES fallback
      proposals for the device tunnels (the spoof test itself needs no tunnel up).
- **PNETLab build - removed (2026-12-11).** The `pnetlab/` copies and import notes
      were deleted; the lab is containerlab-only. They remain in git history.

## Design decisions to preserve

- Lab uses **PSK** on the ASA tunnels to avoid standing up a PKI; the production
  design in the chat used **certificate auth** (CNSA, group 20, AES-GCM-256).
  Don't "fix" the PSK to certs unless asked — it's a deliberate lab simplification.
- No NAT anywhere on the device paths; the devices sit on routed public DMZs.

## File map

See `README.md` for the full tree. Key entry points:
- `containerlab/asa-spoof.clab.yml` — topology
- `containerlab/configs/asa-l.cfg`  — device under test (baseline = blocked)
- `containerlab/misconfigs/`         — the 7 snippets + pair matrix
- `common/spoof_test.py`             — the attack
- `common/verify-on-asa-l.txt`       — the asa-l checks
- `docs/lab-overview.html`           — index of the visual report of the verified routed lab; one page per
                                       figure in `docs/lab-overview/` (shared `style.css`, each prints on one sheet)
- `docs/lab-overview.md`             — the same report as one Markdown file for GitHub; hand-maintained copy,
                                       keep it in step with the HTML. Its three diagrams are
                                       `docs/lab-overview/svg/figure-N.svg`, extracted from the HTML figures
- `docs/lab-overview/lab-overview.drawio` — the seven figures as editable draw.io pages. Generated from the figure
                                       HTML pages by `tools/overview_to_drawio.py` (`--check` to compare); hand
                                       edits are overwritten on re-run. Not yet opened in draw.io
- `docs/lab-overview/before-after-right1-asa.drawio` — simplified before/after drawing: Right-1 device directly on
                                       the WAN, then behind its own ASA with the ASA-to-ASA tunnel. Hand-owned;
                                       the 'before' state is the migration story, not a lab run. Not yet opened in draw.io
