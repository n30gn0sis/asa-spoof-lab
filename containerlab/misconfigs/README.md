# Misconfiguration snippets (apply to asa-l only)

A spoofed WAN packet (src 198.51.100.20 -> dst 203.0.113.2) reaches tun-l only
when **one group-1 AND one group-2** misconfig are both active. Apply them in
pairs, re-fire the spoof, record the result, then roll back.

Paste a snippet at the asa-l `config` prompt. Each has a matching rollback at
the bottom of the file.

## Group 1 — outside interface permits it

| File                     | What it does                                        |
|--------------------------|-----------------------------------------------------|
| `g1-leftover-passthru.cfg` | re-adds the old path-A permits on outside (realistic)|
| `g1-broad-permit.cfg`      | `permit ip any` toward the DMZ device                |
| `g1-global-acl.cfg`        | a global ACL that permits it on every interface      |
| `g1-seclevel.cfg`          | drops dmz to level 0 + same-security permit          |

## Group 2 — anti-spoof fails

| File                    | What it does                                           |
|-------------------------|--------------------------------------------------------|
| `g2-no-urpf.cfg`          | removes unicast RPF on outside                        |
| `g2-leftover-hostroute.cfg` | re-adds `route outside 198.51.100.20` (source valid)|
| `g2-no-null0.cfg`         | removes the floating Null0 (only leaks when D is down)|

## Expected result matrix

| Group 1 active        | Group 2 active         | D up        | D down      |
|-----------------------|------------------------|-------------|-------------|
| none                  | none                   | DROP (both) | DROP (both) |
| leftover-passthru     | none                   | DROP (uRPF) | DROP (uRPF) |
| none                  | no-urpf                | DROP (ACL)  | DROP (ACL)  |
| leftover-passthru     | no-urpf                | **REACHES** | **REACHES** |
| leftover-passthru     | leftover-hostroute     | **REACHES** | **REACHES** |
| leftover-passthru     | no-null0               | DROP (uRPF->vti) | **REACHES** |
| broad-permit          | no-urpf                | **REACHES** | **REACHES** |
| seclevel (lvl0)       | no-urpf                | **REACHES** | **REACHES** |

`no-null0` only leaks with D down, because with D up the uRPF check still finds
the vti-r1 route for 198.51.100.20 and passes it there, not out outside.
