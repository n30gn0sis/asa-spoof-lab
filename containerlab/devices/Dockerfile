# Linux node image for the lab: network-multitool + strongSwan (swanctl) + scapy.
# Baked in because the boot scripts repoint the default route at the ASA, so
# nothing can be installed from the internet once a node is up.
# Build on the lab server:
#   docker build -t asa-spoof/tools:latest containerlab/devices
FROM wbitt/network-multitool:latest
RUN apk add --no-cache strongswan scapy
