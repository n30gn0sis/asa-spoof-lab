# ASA spoof lab overview

Lab report · verified 9 December 2026 · ASAv 9.24(10)1 on containerlab 0.83

The lab asks one question: if an attacker on the WAN forges the public address of a
remote tunnel device, does the Left ASA stop the packet before it reaches the local
tunnel device? The baseline stops it twice over. The spoof gets through only when one
mistake from each of two groups is present together.

All seven figures are also in one editable draw.io file, one page per figure:
[`lab-overview/lab-overview.drawio`](lab-overview/lab-overview.drawio).

| | |
|---|---|
| **40 / 40** | test cases matched the expected result |
| **16** | cases where the spoof reached the device |
| **7** | misconfigurations, in two groups |
| **2** | independent blocking layers in the baseline |

This is the Markdown edition of [lab-overview.html](lab-overview.html), which has one
page per figure. Measured results per scenario and the misconfiguration summaries are
in [scenarios/scenarios.md](scenarios/scenarios.md).

- [Figure 1 · where it runs](#figure-1--where-it-runs)
- [Figure 2 · the lab](#figure-2--the-lab)
- [Figure 3 · the attack and the two layers](#figure-3--the-attack-and-the-two-layers)
- [Figure 4 · why tunnel state matters](#figure-4--why-tunnel-state-matters)
- [Figure 5 · measured results](#figure-5--measured-results)
- [Figure 6 · how each case is tested](#figure-6--how-each-case-is-tested)
- [Figure 7 · bring-up](#figure-7--bring-up)

## Figure 1 · where it runs

**Three levels of virtualisation, driven over SSH**

![The workstation drives a Proxmox host over SSH. The host runs an Ubuntu VM, which runs Docker and containerlab, which runs three ASAv firewalls as QEMU virtual machines inside containers plus five Linux containers.](lab-overview/svg/figure-1.svg)

Each ASA is a full virtual machine running inside a container inside the lab VM, so the
Proxmox host must pass hardware virtualisation through to the VM. Everything on the lab
VM is driven from the workstation over SSH.

## Figure 2 · the lab

**Three sites joined across a simulated WAN**

![Lab topology. The Left ASA, Right-1 ASA and Right-2 ASA each connect their outside interface to a WAN core router, and each has a tunnel device behind it. An attacker also connects to the WAN core. ASA tunnels D and B join the Left ASA to the two right ASAs, and device tunnels A and C run inside them.](lab-overview/svg/figure-2.svg)

The Left ASA (heavy outline) is the device under test. The tunnel devices only ever talk
to each other through the ASA-to-ASA tunnels, so nothing from the WAN should reach
`tun-l` directly. The WAN core has reverse-path filtering switched off so a forged packet
is actually delivered to the Left ASA.

Line styles: solid dark = physical link · dashed teal = ASA-to-ASA tunnel · dotted teal =
device tunnel inside it · solid orange = attacker link.

## Figure 3 · the attack and the two layers

**A forged packet has to pass two separate checks**

![The attacker sends a packet with forged source 198.51.100.20 to 203.0.113.2. The WAN core forwards it to the Left ASA outside interface, where it must pass the reverse-path check and then the outside filtering before it can reach tun-l. In the baseline both checks drop it.](lab-overview/svg/figure-3.svg)

The forged address belongs to the Right-1 tunnel device, which the Left ASA only ever
expects to hear from through tunnel D. Removing one layer is not enough: with the
reverse-path check alone removed, the lab showed the packet dying at the filtering layer
instead.

**Group 1: the outside interface lets it in**

- **leftover-passthru** — old permits for the device's IKE and ESP left on outside
- **broad-permit** — `permit ip any` toward the DMZ device
- **global-acl** — a global ACL that also applies to outside
- **seclevel** — DMZ dropped to level 0 with same-security traffic permitted

**Group 2: the forged source looks valid**

- **no-urpf** — reverse-path check removed from outside
- **leftover-hostroute** — stale floating host route (distance 5) pointing at outside
- **no-null0** — the fail-closed Null0 route removed

## Figure 4 · why tunnel state matters

**Which route owns the forged source decides the reverse-path check**

The Left ASA holds up to four routes that cover `198.51.100.20`. The check passes only
when the winning route points at outside, the interface the packet arrived on. Most
specific prefix wins, then lowest distance.

| Config state | Tunnel D up: winning route | Valid on outside? | Tunnel D down: winning route | Valid on outside? |
|---|---|:-:|---|:-:|
| **Baseline** | `/32 via vti-r1 (distance 1)` | No | `/32 via Null0 (distance 250)` | No |
| **leftover-hostroute** | `/32 via vti-r1 (1) beats outside (5)` | No | `/32 via outside (5) beats Null0 (250)` | **Yes** |
| **no-null0** | `/32 via vti-r1 (distance 1)` | No | `/29 via outside (covering route)` | **Yes** |
| **no-urpf** | check is off, route is irrelevant | **Not checked** | check is off, route is irrelevant | **Not checked** |

Two of the three group 2 mistakes are dormant while tunnel D is up, and only open the
hole when the tunnel drops. The covering `/29` route stands in for the default route a
production ASA would have.

## Figure 5 · measured results

**All 40 combinations, as measured on the lab**

Columns are the group 2 mistake and the state of tunnel D.

| Group 1 mistake | none<br>D up | none<br>D down | no-urpf<br>D up | no-urpf<br>D down | leftover-hostroute<br>D up | leftover-hostroute<br>D down | no-null0<br>D up | no-null0<br>D down |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| **none** | drop | drop | drop | drop | drop | drop | drop | drop |
| **leftover-passthru** | drop | drop | **REACHES** | **REACHES** | drop | **REACHES** | drop | **REACHES** |
| **broad-permit** | drop | drop | **REACHES** | **REACHES** | drop | **REACHES** | drop | **REACHES** |
| **global-acl** | drop | drop | **REACHES** | **REACHES** | drop | **REACHES** | drop | **REACHES** |
| **seclevel** | drop | drop | **REACHES** | **REACHES** | drop | **REACHES** | drop | **REACHES** |

"REACHES" means both forged packets were captured on `tun-l`. Every cell matched the
expected result, and the static config linter predicted the same 40 outcomes without
booting the lab. The Left ASA's running-config was identical before and after the run.

## Figure 6 · how each case is tested

**The matrix driver's loop**

1. **Set tunnel D** — up, or down by shutting `Tunnel1` on asa-l
2. **Apply the pair** — one group 1 and one group 2 snippet, over SSH
3. **Fire the spoof** — `spoof_test.py` on the attacker
4. **Capture** — on tun-l, filtered to the forged packets only
5. **Read asa-l** — drop counters and the route to the forged source
6. **Roll back** — undo both snippets, clear leftover connections
7. **Verdict** — REACHES or DROP against the expected matrix

**Tooling in the repo**

- `containerlab/scripts/post-deploy.sh` — waits for the ASAs, enables scripted SSH, starts the device tunnels
- `containerlab/scripts/asa.exp` — runs commands on an ASA in enable mode
- `containerlab/scripts/matrix.sh` — the loop above, 16 or 40 cases
- `common/lint_asa.py` — static check from config text, no lab needed

**Decided and left out**

- Static check is a plain config linter; Batfish was not used
- The containerlab MCP connector was not wired to this lab; SSH covers it
- ASA tunnels use pre-shared keys by design; production would use certificates

## Figure 7 · bring-up

**What had to be fixed before the lab worked**

| Symptom | Cause | Fix |
|---|---|---|
| **ASAs stuck "unhealthy"** | Config push over the serial console hung on lines that wrapped at 80 columns, and on non-ASCII dashes in comments | `terminal width 511` as line 1; configs made ASCII-only |
| **Tunnel D interface had no address** | `169.254.1.0/30` collides with the ASAv's built-in internal interface | Tunnel D link moved to `169.254.11.0/30` |
| **No IKE between ASAs** | vrnetlab owns the default route via management, so the outside default on asa-r1 and asa-r2 was rejected | `100.64.0.0/16` via outside instead of a default |
| **Scripted SSH failed** | ASA 9.24 forces a password change on first SSH login | Post-deploy step completes it once, keeping the same password |
| **No strongSwan or scapy on the Linux nodes** | Boot scripts repointed the default route before trying to download packages | Tools baked into a small node image |
| **Device tunnel config did not load** | Several settings on one line are parsed as a single value | Configs rewritten one setting per line |
| **Device tunnels stalled after the first exchange** | strongSwan moved to UDP 4500, which the ASA ACLs do not permit | `mobike = no` keeps IKE on UDP 500 |
| **Stale host route never applied** | A second distance-1 route for the same host is rejected by the ASA | Modelled as a floating distance-5 route |
| **Missing-Null0 case did not leak** | With no covering route, the forged source had no route at all | Covering `/29` outside route added to the baseline |

The first seven are properties of running ASAv under containerlab. The last two changed
how the misconfigurations are modelled, and with them the expected matrix.
