# HANDOFF - fw-spoof-lab (multi-vendor spoof lab)

Written 2026-12-17 in the `asa-spoof-lab` repo, for a new repo called `fw-spoof-lab`.
The reader is a fresh Claude Code session and the repo owner. A new session has none of
the conversation that produced this, so this file is the source of truth for intent and
decisions. Copy it to the new repo as `HANDOFF.md` and read it first.

Every statement here is tagged by how far to trust it:

- **Verified** - measured on the ASA lab on 2026-12-09, or read from the tool's own docs.
- **Decided** - a choice the owner made; do not reopen it unasked.
- **Hypothesis** - a draft that no lab has tested. Confirm before relying on it.

## 1. The question every vendor version answers

An attacker on the WAN forges the public address of a remote tunnel device and sends to
the local tunnel device. Does the Left firewall drop the packet before it arrives?

- Forged packet: src `198.51.100.20` (Right-1 tunnel device) -> dst `203.0.113.2` (Left
  tunnel device), arriving on the Left firewall's outside interface.
- The Left firewall is the device under test.
- A correct config blocks it with two independent layers:
  1. **Filter** - nothing on the outside interface permits traffic to the tunnel device.
     Device tunnels are permitted only on the firewall-to-firewall tunnel interface.
  2. **Anti-spoof** - a reverse-path check on outside, plus routes that keep the forged
     source address from ever being valid on outside, with the tunnel up or down.
- The spoof gets through only when one mistake from each layer is present together.

**Verified on the ASA** (ASAv 9.24(10)1, containerlab 0.83.0): 40 cases, all as
predicted, 24 blocked and 16 reach. Mistakes that only change routing stay dormant while
the Left to Right-1 tunnel is up and leak when it drops. Source:
`asa-spoof-lab/docs/matrix-results-2026-12-09.md`.

## 2. What exists today (asa-spoof-lab)

| Path | What it is | Status |
|---|---|---|
| `containerlab/asa-spoof.clab.yml` | topology: 3 ASAv, WAN router, 3 tunnel devices, attacker | Verified |
| `containerlab/configs/asa-*.cfg` | ASA startup configs | Verified |
| `containerlab/misconfigs/` | 7 snippets with rollback lines: 4 filter (g1), 3 anti-spoof (g2) | Verified |
| `containerlab/devices/`, `common/tun-*.ipsec.conf` | Linux node image, boot scripts, strongSwan configs | Verified |
| `common/spoof_test.py` | scapy spoof: one UDP/500 and one ESP packet with marker bytes | Verified |
| `containerlab/scripts/matrix.sh`, `asa.exp`, `post-deploy.sh` | bash + expect matrix driver and helpers | Verified |
| `common/lint_asa.py` | static config check, agrees with all 40 lab rows | Verified |
| `docs/matrix-results-2026-12-09.md` | the results table | Verified |
| `tools/gen_scenarios.py`, `tools/scenario_notes.toml` | diagram and summary generator; analysis prose is draft | Generator checked, prose Hypothesis |
| `docs/lab-overview*`, `docs/lab-overview/` | overview report: HTML, Markdown, draw.io | Rendered as HTML only |
| `transparent/`, `tools/run_matrix.py` | Layer 2 variant and second driver | Never run. **Do not carry over.** |

Addressing, lab server setup, containerlab gotchas and the run procedure are in
`asa-spoof-lab/HANDOFF.md`. Carry that file into `vendors/asa/` as the ASA notes.

## 3. Decisions for fw-spoof-lab

All **Decided** by the owner on 2026-12-17.

1. One new multi-vendor repo. `asa-spoof-lab` stays untouched as the verified reference.
2. First new vendor is Palo Alto (PA-VM). After it, in order: Fortinet FortiGate,
   Juniper vSRX, then an open-source firewall (VyOS, pfSense or OPNsense).
3. In the Palo Alto version all three firewalls are PA-VM (Left, Right-1, Right-2).
4. Parity means the same question, topology, spoof test and two-layer model, with each
   vendor's own realistic mistakes. The matrix does not have to be 40 rows.
5. One Python driver owns the test loop. Each vendor supplies an adapter.
6. The ASA comes across as the first vendor with `matrix.sh` unchanged. The Python
   driver must reproduce the 40 known ASA results before it is trusted for any other
   vendor. That run is the driver's acceptance test.
7. The Palo Alto adapter uses the PAN-OS API and rolls back by reverting to a saved
   baseline config.
8. Also carry over: the results table format, the diagram and summary generator (to be
   generalised), and the lab overview pages and drawings as the report template.
9. Conventions carry over unchanged: the same placeholder addressing, PSK on the
   firewall tunnels as a deliberate lab simplification (production uses certificates;
   do not swap unasked), no NAT on device paths, and never commit a real key, cert or
   licensed image.

## 4. Proposed layout

```
fw-spoof-lab/
  HANDOFF.md, CLAUDE.md, README.md
  shared/
    devices/            Dockerfile, wan/tun-*/attacker boot scripts
    strongswan/         tun-l, tun-r1, tun-r2 configs
    spoof_test.py
    addressing.md       the one addressing table every vendor uses
  vendors/
    asa/                topology, configs/, misconfigs/, scripts/ (matrix.sh as-is),
                        lint_asa.py, HANDOFF-asa.md, results/
    panos/              topology, configs/, misconfigs/, adapter.py, results/
  driver/
    run_matrix.py       the loop
    adapter.py          the adapter contract (base class)
    cases.py            builds the case list from a vendor's misconfig manifest
  tools/                gen_scenarios.py, scenario_notes per vendor
  docs/                 per-vendor results and reports
```

The topology file stays per vendor because the firewall kind, image and interface names
differ. The Linux nodes and their binds are identical, so keep them in `shared/` and
reference them from each topology.

## 5. The adapter contract

The driver does the same thing for every vendor:

1. Record the baseline config identity. Confirm the firewall tunnels and device tunnels
   are up.
2. For each case (filter mistake or none, anti-spoof mistake or none, tunnel up or down):
   apply, set tunnel state, start the capture on the Left tunnel device, fire the spoof,
   read the firewall's drop evidence and the route that owns the forged source, roll
   back.
3. Compare REACHES or DROP against the prediction and write one results row.
4. At the end, confirm the config is identical to the baseline.

An adapter therefore provides:

| Method | Meaning | ASA today | PAN-OS (Hypothesis) |
|---|---|---|---|
| `wait_ready()` | firewall reachable and settled | `post-deploy.sh` | poll the API until the auto-commit job finishes |
| `apply(snippet)` | put one misconfiguration in place | config lines over SSH | API `set`/`edit` at an xpath, then commit |
| `rollback()` | return to baseline | the snippet's rollback lines | load the saved baseline config, then commit |
| `set_tunnel(name, up)` | bring the Left to Right-1 tunnel up or down | shut `Tunnel1` | see section 6, open question 1 |
| `drop_evidence()` | counters that name the drop reason | `show asp drop` | global drop counters, delta since last read |
| `route_for(addr)` | which route owns the forged source | `show route` | FIB lookup test for the virtual router |
| `config_fingerprint()` | detect leftover changes | running-config diff | candidate vs running config diff |

Each vendor folder also holds a manifest listing its misconfigurations: name, group
(filter or anti-spoof), the files to apply, and the predicted result with the tunnel up
and down. The driver builds the case list from that, so the matrix size follows the
vendor.

Keep the results table columns from `docs/matrix-results-2026-12-09.md`:
`# | Group 1 | Group 2 | D | Expected | Actual | Verdict | udp / esp seen | drops | Route to spoof src | Config errors`.
`tools/gen_scenarios.py` parses that table, so keeping it means the generator needs less
change.

## 6. Palo Alto version

### Facts

- **Verified from containerlab and vrnetlab docs:** containerlab kind is
  `paloalto_panos`. The image is built with vrnetlab (`paloalto/pan`) from a PA-VM KVM
  qcow2 downloaded with a Palo Alto support login. vrnetlab lists 11.2.3-h3 as the
  newest tested build. Each node needs 2 cores and 6 GB RAM and takes about 8 minutes to
  boot. Data ports are `Ethernet1/X` mapped to `ethX`. The lab default login is
  `admin` / `Admin@123` (a lab placeholder).
- **Consequence:** three PA-VM nodes need 18 GB RAM for the firewalls alone. The ASA lab
  server has 16 GB, so resize it to about 32 GB before deploying.
- **Blocker:** the owner has no PA-VM image or licence yet. No lab work on Palo Alto can
  start until that is solved. Whether the needed features (Zone Protection, IPsec, the
  API) work on an unlicensed PA-VM is unknown; check it first when an image arrives.

### Mapping the two layers (Hypothesis)

| Layer | ASA | PAN-OS equivalent to confirm |
|---|---|---|
| Filter | no access-group on outside toward the DMZ device | no security rule from the untrust zone to the DMZ device; the default interzone deny does the blocking |
| Anti-spoof check | `ip verify reverse-path interface outside` | Zone Protection profile on the untrust zone with the spoofed-IP-address discard enabled |
| Route with tunnel up | /32 via the VTI, distance 1 | static route to the remote device via the tunnel interface |
| Route with tunnel down | floating /32 via Null0, distance 250 | a discard route with a higher metric |

### Candidate misconfigurations (Hypothesis, none tested)

Filter opened:

- `leftover-untrust-rule` - a security rule from untrust to the DMZ device left from
  before the remote site had its own firewall.
- `broad-permit` - a troubleshooting rule with source `any` toward the DMZ device.
- `same-zone` - outside and DMZ interfaces placed in one zone, so the default intrazone
  allow passes the traffic. This is the closest analogue of the ASA security-level case.
- `interzone-default-allow` - the default interzone rule overridden to allow.

Anti-spoof defeated:

- `no-zone-protection` - no Zone Protection profile on the untrust zone, or the spoofed
  address discard unticked.
- `leftover-hostroute` - a stale /32 static route to the remote device via the outside
  interface.
- `no-discard-route` - the backstop discard route missing, so with the tunnel down the
  source falls to a covering route via outside.

That would give (1 + 4) x (1 + 3) x 2 = 40 cases, by coincidence the same size as the ASA
matrix. Drop or add candidates once the baseline is understood.

### Open questions to settle on the lab

1. **Does a PAN-OS static route via a tunnel interface leave the table when the tunnel
   goes down?** On the ASA, shutting the tunnel interface removes the route, which is
   what makes the route mistakes leak. PAN-OS may keep the route unless tunnel
   monitoring or path monitoring is configured. This decides how `set_tunnel` works and
   whether the dormant-until-outage finding carries over at all.
2. Which of the two layers drops first on PAN-OS, and what the drop counters are called.
   On the ASA the reverse-path check drops first (`rpf-violated`), then the filter
   (`acl-drop`).
3. How long a commit takes on PA-VM. Each case needs at least two commits (apply and
   roll back), so the matrix may take hours. Consider batching the tunnel-up and
   tunnel-down runs of one pair under a single apply.
4. Whether strongSwan device tunnels need changes to pass through PA-VM. The ASA lab
   needed `mobike = no` to keep IKE on UDP 500.
5. How vrnetlab injects a PAN-OS startup config, and what the equivalent is of the ASA
   console-push gotchas listed in `asa-spoof-lab/HANDOFF.md`.

### Done means (Decided)

1. **Baseline** - the correctly configured PA-VM blocks the spoof, and the drop reason
   is named for each layer.
2. **Matrix** - every candidate combination is run with the tunnel up and down and
   matches its prediction. A mismatch is a finding to explain, never a row to delete.
3. **Report** - the results table and generated diagrams are committed under `docs/`.

## 7. Later vendors

In this order (**Decided**). The notes are **Hypothesis** and exist so the adapter
contract is not shaped around two vendors only. Confirm each containerlab kind in the
containerlab docs before use.

| Vendor | Differences to plan for |
|---|---|
| Fortinet FortiGate | The reverse-path check is on by default, so the natural mistake is someone turning it off or loosening it per interface. Policies are interface-pair based. Config can be driven by REST API or CLI. |
| Juniper vSRX | Reverse-path check is per interface; there is also a zone-level spoofing screen, so the anti-spoof layer may have two independent parts. Commit model with rollback built in, which suits `rollback()`. |
| Open source (VyOS, pfSense or OPNsense) | No licence, so the lab can be shared and run by anyone. Runs as a container or small VM, so it boots fast and is the cheapest place to develop the driver. Less like the production equipment. |

## 8. First steps, in order

Steps 1 to 4 need no Palo Alto image.

1. Create the repo skeleton from section 4. Copy the shared pieces and the ASA lab from
   `asa-spoof-lab` at the commit that holds `docs/matrix-results-2026-12-09.md`. Record
   that commit id in `vendors/asa/HANDOFF-asa.md`.
2. Deploy `vendors/asa` unchanged and run `matrix.sh --full`. It must give 40 of 40
   again. This proves the copy and the new paths are sound.
3. Write the adapter contract and the Python driver, with the ASA adapter. Run it and
   compare against the 40 known rows. Fix the driver until they match.
4. Move the results table writer and `tools/gen_scenarios.py` across. Make the generator
   read the layer names and misconfiguration list from the vendor manifest; today they
   are ASA-specific constants.
5. Obtain the PA-VM image and licence (owner). Build the vrnetlab image. Resize the lab
   server.
6. Bring up one PA-VM alone and answer open questions 1, 2, 3 and 5.
7. Build the three-firewall Palo Alto topology and reach the baseline gate.
8. Write the candidate misconfigurations as snippets with predictions, run the matrix,
   then produce the report.

## 9. CLAUDE.md for the new repo

Paste this as `CLAUDE.md` in `fw-spoof-lab`:

```markdown
# CLAUDE.md - fw-spoof-lab

Read `HANDOFF.md` first. It holds the question being tested, the decisions already
made, what is verified versus hypothesis, and the ordered first steps.

## What this is

A containerlab lab that tests whether a firewall blocks a WAN packet forging a remote
tunnel device's public address. One folder per vendor under `vendors/`. The ASA version
is the verified reference; other vendors are built to the same two-layer model.

## Layout

- `shared/`  - WAN router, tunnel devices, attacker, spoof test. Vendor-neutral.
- `vendors/<name>/` - topology, configs, misconfigs, adapter, results for one vendor.
- `driver/`  - the Python matrix driver and the adapter contract.
- `tools/`   - diagram and summary generator.
- `docs/`    - results and reports.

## Conventions

- Firewall tunnels use PSK by design (lab simplification). Do not swap to certificates
  unasked.
- Secrets in this repo are lab placeholders. Never commit a real key, cert or licence.
- Vendor images (`.qcow2` and similar) are licensed and large. Never commit them.
- Addressing is fixed in `shared/addressing.md` and is the same for every vendor.
- A misconfiguration snippet always ships with its rollback and its predicted result.
- A lab result that disagrees with a prediction is a finding. Record it; do not edit the
  prediction to match without saying so.
- Mark anything not run on a lab as unverified, in the file itself.

## Trust levels

- `vendors/asa` - verified, 40 of 40 on 2026-12-09 (ASAv 9.24(10)1).
- Everything else - unverified until its own results file exists under `docs/`.
```

## 10. What this handoff does not cover

- The transparent (Layer 2) variant and `tools/run_matrix.py`. Both are untested drafts
  and stay in `asa-spoof-lab`.
- Production firewalls. The lab says which combinations of mistakes leak, not whether
  any real firewall has them.
- The detection and remediation guidance in `tools/scenario_notes.toml`, which is draft
  analysis for the ASA only.
