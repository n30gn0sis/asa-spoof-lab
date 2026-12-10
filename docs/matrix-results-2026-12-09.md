# Misconfig matrix results - 2026-12-09 23:53 UTC

Spoof: src 198.51.100.20 -> dst 203.0.113.2, fired from attacker, captured on tun-l eth1.

| # | Group 1 | Group 2 | D | Expected | Actual | Verdict | udp / esp seen | asa-l asp drops | Route to spoof src | Config errors |
|---|---------|---------|---|----------|--------|---------|----------------|-----------------|--------------------|---------------|
| 1 | none | none | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 2 | none | no-urpf | up | DROP | DROP | **PASS** | 0 / 0 | acl-drop=2 | * 169.254.11.2, via vti-r1 | 0 |
| 3 | none | leftover-hostroute | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 4 | none | no-null0 | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 5 | leftover-passthru | none | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 6 | leftover-passthru | no-urpf | up | REACHES | REACHES | **PASS** | 1 / 1 | - | * 169.254.11.2, via vti-r1 | 0 |
| 7 | leftover-passthru | leftover-hostroute | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 8 | leftover-passthru | no-null0 | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 9 | broad-permit | none | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 10 | broad-permit | no-urpf | up | REACHES | REACHES | **PASS** | 1 / 1 | - | * 169.254.11.2, via vti-r1 | 0 |
| 11 | broad-permit | leftover-hostroute | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 12 | broad-permit | no-null0 | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 13 | global-acl | none | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 14 | global-acl | no-urpf | up | REACHES | REACHES | **PASS** | 1 / 1 | - | * 169.254.11.2, via vti-r1 | 0 |
| 15 | global-acl | leftover-hostroute | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 16 | global-acl | no-null0 | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 17 | seclevel | none | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 18 | seclevel | no-urpf | up | REACHES | REACHES | **PASS** | 1 / 1 | - | * 169.254.11.2, via vti-r1 | 0 |
| 19 | seclevel | leftover-hostroute | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 20 | seclevel | no-null0 | up | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * 169.254.11.2, via vti-r1 | 0 |
| 21 | none | none | down | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * directly connected, via Null0 | 0 |
| 22 | none | no-urpf | down | DROP | DROP | **PASS** | 0 / 0 | acl-drop=2 | * directly connected, via Null0 | 0 |
| 23 | none | leftover-hostroute | down | DROP | DROP | **PASS** | 0 / 0 | acl-drop=2 | * 100.64.1.2, via outside | 0 |
| 24 | none | no-null0 | down | DROP | DROP | **PASS** | 0 / 0 | acl-drop=2 | * 100.64.1.2, via outside | 0 |
| 25 | leftover-passthru | none | down | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * directly connected, via Null0 | 0 |
| 26 | leftover-passthru | no-urpf | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * directly connected, via Null0 | 0 |
| 27 | leftover-passthru | leftover-hostroute | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * 100.64.1.2, via outside | 0 |
| 28 | leftover-passthru | no-null0 | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * 100.64.1.2, via outside | 0 |
| 29 | broad-permit | none | down | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * directly connected, via Null0 | 0 |
| 30 | broad-permit | no-urpf | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * directly connected, via Null0 | 0 |
| 31 | broad-permit | leftover-hostroute | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * 100.64.1.2, via outside | 0 |
| 32 | broad-permit | no-null0 | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * 100.64.1.2, via outside | 0 |
| 33 | global-acl | none | down | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * directly connected, via Null0 | 0 |
| 34 | global-acl | no-urpf | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * directly connected, via Null0 | 0 |
| 35 | global-acl | leftover-hostroute | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * 100.64.1.2, via outside | 0 |
| 36 | global-acl | no-null0 | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * 100.64.1.2, via outside | 0 |
| 37 | seclevel | none | down | DROP | DROP | **PASS** | 0 / 0 | rpf-violated=2 | * directly connected, via Null0 | 0 |
| 38 | seclevel | no-urpf | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * directly connected, via Null0 | 0 |
| 39 | seclevel | leftover-hostroute | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * 100.64.1.2, via outside | 0 |
| 40 | seclevel | no-null0 | down | REACHES | REACHES | **PASS** | 1 / 1 | - | * 100.64.1.2, via outside | 0 |

40 cases, 0 not as expected. asa-l running-config identical before and after the run.
