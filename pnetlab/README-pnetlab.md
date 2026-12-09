# PNETLab build (EVE-NG compatible layout)

PNETLab uses the same QEMU/UNL image layout as EVE-NG.

## 1. Install the ASAv image

- Folder name **must** start with `asav-`; put your qcow2 inside named
  `virtioa.qcow2`:

```
mkdir -p /opt/unetlab/addons/qemu/asav-9231
mv asav9-23-1.qcow2 /opt/unetlab/addons/qemu/asav-9231/virtioa.qcow2
/opt/unetlab/wrappers/unl_wrapper -a fixpermissions
```

- For ASAv 17.x and later, no telnet/console patch is needed. On older trains,
  set the serial console with guestfish (`touch /use_ttyS0`), then fixpermissions.

## 2. Build the topology in the GUI

Add these nodes and wire them exactly as the table shows:

| Node        | Type                     | Links                                   |
|-------------|--------------------------|-----------------------------------------|
| asa-l       | ASAv                     | e0/0 -> WAN bridge-A, e0/1 -> tun-l      |
| asa-r1      | ASAv                     | e0/0 -> WAN bridge-B, e0/1 -> tun-r1     |
| asa-r2      | ASAv                     | e0/0 -> WAN bridge-C, e0/1 -> tun-r2     |
| wan         | Linux (VPCS won't route) | one NIC per WAN bridge + attacker bridge |
| tun-l       | Linux (strongSwan)       | -> asa-l e0/1                            |
| tun-r1      | Linux (strongSwan)       | -> asa-r1 e0/1                           |
| tun-r2      | Linux (strongSwan)       | -> asa-r2 e0/1                           |
| attacker    | Linux (scapy)            | -> WAN attacker bridge                   |

Use four separate bridges/networks on the WAN node (one per /30), OR a single
Linux `wan` node with four NICs running `configs/../containerlab/devices/wan-boot.sh`.
VPCS cannot forward/spoof, so the WAN core and attacker must be real Linux VMs
(e.g. the EVE/PNET Linux "tinycore"/Ubuntu Docker nodes).

## 3. Paste configs

ASAv interface names in PNETLab are `GigabitEthernet0/0`, `0/1` — the same as the
config files already use. Paste each firewall's config at the enable prompt:

- `configs/asa-l.cfg`   (reuse of ../containerlab/configs/asa-l.cfg — identical)
- `configs/asa-r1.cfg`
- `configs/asa-r2.cfg`

(The config files are copied into this folder for convenience; they are byte-identical
to the containerlab ones because the ASAv interface naming matches.)

## 4. Linux nodes

Apply the same boot scripts / ipsec confs from `../common/` and
`../containerlab/devices/`. On a PNET Linux node you set the IP yourself:

```
# tun-l
ip addr add 203.0.113.2/29 dev eth0 ; ip route replace default via 203.0.113.1
swanctl --load-all

# attacker
ip addr add 100.64.9.2/30 dev eth0 ; ip route replace default via 100.64.9.1
python3 /spoof_test.py
```

## 5. Run the test

Identical to containerlab — see `../README.md` "Test loop" and
`../containerlab/misconfigs/README.md` for the pair matrix.

## PNET-specific gotchas

- **Bridges, not a shared cloud:** keep each /30 on its own bridge, or uRPF/ARP
  behaviour on the WAN node gets ambiguous and muddies the test.
- **ASAv demo-mode crypto:** run `show version | include Encryption` first. An
  unlicensed ASAv may not offer AES-GCM-256; if so, drop the device tunnels to
  3DES/AES-CBC for the lab — the *spoof* test does not need the tunnels up.
- **rp_filter on the WAN Linux node** must be 0 (the boot script sets it), or the
  spoofed packet never leaves the core and you'll wrongly conclude asa-l blocked it.
