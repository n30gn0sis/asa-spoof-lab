# tools/ — automated matrix driver

`run_matrix.py` walks a test matrix: for each case it applies the misconfig
snippet(s) to asa-l over SSH, fires the spoof from the attacker container,
captures on the encryptor, records REACHES/DROP, rolls back, and prints
PASS/FAIL against the expected outcome.

Apply/rollback are read straight from the `.cfg` snippets (apply = non-comment
lines; rollback = the de-commented lines under `! rollback:`), so the snippets
stay the single source of truth. The matrix YAML only names files + expected
results.

## Files

- `run_matrix.py`          — the driver (netmiko + `docker exec`)
- `matrix_routed.yaml`     — routed pairs (one group-1 + one group-2 = reach)
- `matrix_transparent.yaml`— transparent singles (mostly one failure = reach)
- `bootstrap-ssh.cfg`      — paste into each ASA so the driver can SSH in
- `requirements.txt`       — netmiko, pyyaml

## Prereqs

1. Lab deployed and ASAv healthy.
2. SSH on asa-l: paste `bootstrap-ssh.cfg` (lab creds admin/admin), then find the
   ASA's clab mgmt IP: `sudo clab inspect -t <topology>.clab.yml` (or
   `docker inspect`). That IP is `--asa`.
3. `pip install -r tools/requirements.txt` on the lab host.
4. For the transparent `seg-attacker` row, add that optional node to the
   topology first (see the note at the bottom of `transparent-asa-spoof.clab.yml`).

## Run

```bash
# see the plan without touching anything
python3 tools/run_matrix.py --matrix tools/matrix_routed.yaml --lab asa-spoof --dry-run

# routed, for real
python3 tools/run_matrix.py --matrix tools/matrix_routed.yaml \
    --lab asa-spoof --asa <asa-l-mgmt-ip> --user admin --password admin

# transparent
python3 tools/run_matrix.py --matrix tools/matrix_transparent.yaml \
    --lab transparent-asa-spoof --asa <asa-l-tp-mgmt-ip> --user admin --password admin
```

Creds can also come from `ASA_USER` / `ASA_PASS` / `ASA_SECRET` env vars.

## How REACH vs DROP is decided

A bounded `tcpdump` runs on the encryptor (`tun-l eth1`, `udp port 500 or esp`)
while the attacker fires `common/spoof_test.py`. A captured packet = REACHES;
silence = DROP. `show asp drop` lines (rpf/acl/security) are printed as evidence.

## Safety

The driver always rolls back in a `finally` block and restores tunnel D, so a
failed run shouldn't leave asa-l in a misconfigured state. Still, point it only
at the lab ASA — the snippets deliberately weaken the firewall. Never run it
against anything production.

## Caveats

- Unlicensed ASAv may throttle or refuse strong crypto; the spoof test is
  control-plane and needs no tunnel up, so the matrix still runs. Confirm with
  `show version | include Encryption`.
- netmiko's `cisco_asa` driver expects standard enable/config prompts; if your
  ASAv train differs, adjust `device_type` or prompt handling.
- `crypto key generate rsa` in bootstrap only needs running once per ASA.
