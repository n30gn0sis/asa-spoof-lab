# ASA spoofing misconfiguration lab

Reproduces the three-ASA scenario and tests whether a packet from the WAN,
spoofing the Right-1 tunneling device's public IP (198.51.100.20) toward the
Left tunneling device's public IP (203.0.113.2), can reach the Left device.

Correct config blocks it on the Left ASA with TWO independent layers:
  1. the outside interface has no permit toward the DMZ device
  2. unicast RPF + a floating Null0 route make the spoofed source invalid on outside

A packet gets through only if ONE failure from group 1 AND ONE from group 2 are
both present. The `misconfigs/` snippets let you introduce them one pair at a time.

> You must supply your own licensed Cisco ASAv qcow2 image. Everything else is
> plain Linux (strongSwan + iproute2 + tcpdump + scapy).

## Topology

```
          tun-l (203.0.113.2/29)           tun-r1 (198.51.100.20/29)
                |                                     |
            [asa-l] --- eth1(Gig0/0, outside)     [asa-r1] --- (new ASA)
             DMZ .1        |                         DMZ .17  |
                           |                                  |
                        ( WAN router / core )-----------------+
                           |              \
                           |               \--- attacker (100.64.9.2)
                        [asa-r2]
                         inside .1
                           |
                        tun-r2 (10.3.1.10)
```

- Tunnel D: asa-l <-> asa-r1 (IKEv2 VTI). Device tunnel A rides inside it.
- Tunnel B: asa-l <-> asa-r2 (IKEv2 VTI). Device tunnel C rides inside it.

## Addressing

| Node        | Interface        | Address            | Notes                         |
|-------------|------------------|--------------------|-------------------------------|
| asa-l       | Gig0/0 outside   | 100.64.1.1/30      | peer = WAN core 100.64.1.2    |
| asa-l       | Gig0/1 dmz       | 203.0.113.1/29     | DMZ gateway                   |
| tun-l       | eth1             | 203.0.113.2/29     | gw 203.0.113.1                |
| asa-r1      | Gig0/0 outside   | 100.64.2.1/30      | peer = WAN core 100.64.2.2    |
| asa-r1      | Gig0/1 dmz       | 198.51.100.17/29   | DMZ gateway                   |
| tun-r1      | eth1             | 198.51.100.20/29   | gw 198.51.100.17 (unchanged)  |
| asa-r2      | Gig0/0 outside   | 100.64.3.1/30      | peer = WAN core 100.64.3.2    |
| asa-r2      | Gig0/1 inside    | 10.3.1.1/24        | inside gateway                |
| tun-r2      | eth1             | 10.3.1.10/24       | gw 10.3.1.1                   |
| wan (core)  | router           | 100.64.x.2 each    | routes device publics to ASAs |
| attacker    | eth1             | 100.64.9.2/30      | spoof source                  |

The WAN core routes 203.0.113.0/29 -> 100.64.1.1 and 198.51.100.16/29 -> 100.64.2.1.
Its rp_filter is OFF, so it will forward the attacker's spoofed packet (a real
transit network with uRPF would drop it upstream; we disable it to put the test
squarely on the Left ASA, which is the device under test).

## Folders

- `containerlab/` – clab topology, ASA startup-configs, device configs, misconfig snippets
- `pnetlab/`       – same configs, plus EVE-NG/PNETLab import notes
- `common/`        – strongSwan configs and the scapy spoof test, shared by both

## Test loop (either tool)

1. Boot, load baseline configs, confirm the spoof is dropped.
2. `tcpdump -ni eth1 'udp port 500 or esp'` on tun-l.
3. Fire the spoof from attacker (`common/spoof_test.py`).
4. Read `show asp drop`, `show access-list`, `packet-tracer` on asa-l.
5. Apply one group-1 + one group-2 misconfig, re-fire, record whether it reaches tun-l.
6. Repeat with tunnel D shut (`interface Tunnel1` / `shutdown` on asa-l) to exercise the missing-Null0 case.

## Automated (containerlab)

- `containerlab/scripts/post-deploy.sh` - run once after deploy: waits for the ASAs,
  enables scripted SSH, brings up the device tunnels.
- `containerlab/scripts/matrix.sh [--full]` - runs the loop above for every misconfig
  pair with tunnel D up and down, and logs REACHES/DROP against the expected matrix.
- `python3 common/lint_asa.py containerlab/configs/asa-l.cfg` - static check that flags
  the same misconfigs from the config text, no lab needed.

Verified results (ASAv 9.24(10)1, 40 of 40 cases as expected):
[docs/matrix-results-2026-12-09.md](docs/matrix-results-2026-12-09.md).
