# Transparent (Layer 2) variant — ASA as a bump-in-the-wire

The Left ASA runs in **transparent mode**, bridging the black-side segment in
front of the Left encryptor (TACLANE stand-in). The encryptor keeps its exact
address (203.0.113.2); no NAT, no re-IP. The ASA does not terminate any tunnel —
the IPsec tunnel terminates on the **encryptor itself**. The ASA only bridges and
filters.

This is the deployment for "the device must stay on the shared public subnet."
It is NOT a replacement for the routed VTI design — a transparent ASA cannot
terminate a VTI (that requires routed mode).

## Bridged segment 203.0.113.0/29

```
   WAN (attacker + remote peer reachable via core router 203.0.113.6)
        |
   [ asa-l-tp ]  outside(Gig0/0) --BVI1 203.0.113.1-- inside(Gig0/1)
        |                                                   |
   (upstream router 203.0.113.6 on this segment)      tun-l 203.0.113.2
                                                      (encryptor CT side)
```

tun-l's default gateway is the upstream router (203.0.113.6), NOT the ASA. The
ASA is invisible at L3.

## The key difference from routed mode

Routed mode blocked the spoof with TWO independent layers (ACL + uRPF/Null0), so
it took one failure from each group. **Transparent mode loses the routing-based
anti-spoof layer** — there is no per-source routing decision for bridged traffic.
Defense collapses toward:

- **ACL** (does nearly all the work for IP traffic), plus
- **ARP inspection + static MAC table** (the L2 anti-spoof control), plus
- **EtherType ACL** discipline (for non-IP frames).

So most filtering failures here are **single-failure** — one loose rule lets
external IP traffic reach the encryptor, with no second layer to catch it. That
is the whole teaching point: **switching to transparent mode and still expecting
the routed two-layer protection is itself the misconfiguration.**

## Misconfiguration matrix

| File                     | Lets external traffic in?         | Notes                                   |
|--------------------------|-----------------------------------|-----------------------------------------|
| `t1-broad-acl.cfg`         | **Yes, alone**                    | permit ip any -> encryptor              |
| `t2-open-ethertype.cfg`    | **Yes, alone** (non-IP frames)    | arbitrary L2 to the encryptor           |
| `t3-blanket-mcast.cfg`     | **Yes, alone** (mcast/bcast)      | discovery opened to any source          |
| `t4-arp-inspection-off.cfg`| Yes, for a **same-segment** attacker | enables IP+MAC spoofing on the bridge |
| `t5-mgmt-from-outside.cfg` | Reaches the **ASA**, not the encryptor | still a serious exposure            |
| `t6-same-bridgegroup.cfg`  | **Yes, alone**                    | untrusted port shares the segment       |
| `t7-missing-acl.cfg`       | **Yes, alone**                    | bridge passes IP freely                 |

Compare to `../containerlab/misconfigs/README.md`, where it took a group-1 AND a
group-2 failure together. Here, one is usually enough.

## Two attacker positions

- **External attacker** (off the WAN core): tests the ACL (t1, t3, t7) and
  EtherType rules (t2). ARP inspection does not help or hurt here.
- **Same-segment attacker** (a host placed directly on 203.0.113.0/29): this is
  where `t4` bites — with ARP inspection off it can spoof the peer's IP+MAC and
  the ACL's source match is defeated. The topology notes how to add this node.

## Test loop

1. `sudo containerlab deploy -t transparent-asa-spoof.clab.yml`
2. On tun-l: `tcpdump -ni eth1 'udp port 500 or esp'`
3. External attacker: `python3 /spoof_test.py`  (reuses ../common/spoof_test.py)
4. On asa-l-tp: `show access-list OUTSIDE-IN` (hit counts), `show arp-inspection`,
   `show mac-address-table`, `show asp drop`.
5. Apply ONE snippet, re-fire, record. In transparent mode expect most single
   snippets to already let it through — that's the point.

## Notes for the ASAv in transparent mode

- `firewall transparent` is a global mode switch and **erases the running config**
  on a real box — set it first, as the startup-config here does.
- Transparent mode needs >= 2 data interfaces in the bridge group plus the BVI.
- Verify the demo-mode ASAv accepts `arp-inspection` and EtherType ACLs on your
  train; syntax has been stable but check `show run` after paste.
