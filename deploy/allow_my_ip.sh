#!/usr/bin/env bash
# Point the VM's only SSH firewall rule at your current public IP.
# Your IP changes on mobile hotspot, so run this before SSH (deploy.sh runs it for you).
# Needs a valid OCI login:  oci session authenticate --profile-name DEFAULT  (or: oci session refresh)
set -euo pipefail
export PYTHONWARNINGS=ignore
A=(--auth security_token)
DESC="SSH from my IP only"

MYIP=$(curl -s -m 10 https://checkip.amazonaws.com | tr -d '[:space:]')
[[ $MYIP =~ ^[0-9.]+$ ]] || { echo "could not read your public IP" >&2; exit 1; }

T=$(awk -F= '/^tenancy/{print $2}' ~/.oci/config)
VCN=$(oci network vcn list -c "$T" "${A[@]}" --display-name myvcn --query 'data[0].id' --raw-output)
NSG=$(oci network nsg list -c "$T" "${A[@]}" --vcn-id "$VCN" --display-name intraday-screener-nsg --query 'data[0].id' --raw-output)
RULE=$(oci network nsg rules list --nsg-id "$NSG" "${A[@]}" --query "data[?description=='$DESC'] | [0].{id:id,src:source}" --output json)
RID=$(python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])' <<<"$RULE")
CUR=$(python3 -c 'import sys,json; print(json.load(sys.stdin)["src"])' <<<"$RULE")

if [[ $CUR == "$MYIP/32" ]]; then echo "SSH already allowed from $MYIP"; exit 0; fi

TMP=$(mktemp)
trap 'rm -f "$TMP"' EXIT
cat >"$TMP" <<EOF
[{"id":"$RID","direction":"INGRESS","protocol":"6","source":"$MYIP/32","sourceType":"CIDR_BLOCK",
  "isStateless":false,"description":"$DESC","tcpOptions":{"destinationPortRange":{"min":22,"max":22}}}]
EOF
oci network nsg rules update --nsg-id "$NSG" "${A[@]}" --security-rules "file://$TMP" >/dev/null
echo "SSH now allowed from $MYIP (was $CUR)"
