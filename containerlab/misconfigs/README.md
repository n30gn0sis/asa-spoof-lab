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
| `g2-leftover-hostroute.cfg` | stale floating `route outside 198.51.100.20 ... 5` (only leaks when D is down)|
| `g2-no-null0.cfg`         | removes the floating Null0 (only leaks when D is down)|

## Expected result matrix

| Group 1 active        | Group 2 active         | D up        | D down      |
|-----------------------|------------------------|-------------|-------------|
| none                  | none                   | DROP (both) | DROP (both) |
| leftover-passthru     | none                   | DROP (uRPF) | DROP (uRPF) |
| none                  | no-urpf                | DROP (ACL)  | DROP (ACL)  |
| leftover-passthru     | no-urpf                | **REACHES** | **REACHES** |
| leftover-passthru     | leftover-hostroute     | DROP (uRPF->vti) | **REACHES** |
| leftover-passthru     | no-null0               | DROP (uRPF->vti) | **REACHES** |
| broad-permit          | no-urpf                | **REACHES** | **REACHES** |
| seclevel (lvl0)       | no-urpf                | **REACHES** | **REACHES** |

`no-null0` and `leftover-hostroute` only leak with D down. With D up the uRPF
check still finds the vti-r1 host route for 198.51.100.20, so the source is not
valid on outside. With D down:

- `no-null0`: nothing more specific is left, so the source resolves to the
  covering `route outside 198.51.100.16/29` (the lab's stand-in for a default
  route) and passes uRPF on outside.
- `leftover-hostroute`: the stale distance-5 host route beats the distance-250
  Null0 and points the source at outside.

Verified on ASAv 9.24(10)1 with `containerlab/scripts/matrix.sh --full`.
