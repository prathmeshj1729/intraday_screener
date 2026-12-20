#!/usr/bin/env zsh
# Launch the Always Free VM on Oracle Cloud, retrying while Mumbai is out of capacity.
# Prereqs: `oci session authenticate --profile-name DEFAULT` (region ap-mumbai-1),
# ~/.ssh/oci_intraday(.pub), and the intraday-screener-nsg security group in myvcn.
#   deploy/oci_launch.sh [rounds]      # default 12 rounds, ~11 min apart
export PYTHONWARNINGS=ignore
ROUNDS=${1:-12}
A=(--auth security_token)
T=$(awk -F= '/^tenancy/{print $2}' ~/.oci/config)
VCN=$(oci network vcn list -c "$T" $A --display-name myvcn --query 'data[0].id' --raw-output)
SUB=$(oci network subnet list -c "$T" $A --vcn-id "$VCN" --display-name public_subnet --query 'data[0].id' --raw-output)
NSG=$(oci network nsg list -c "$T" $A --vcn-id "$VCN" --display-name intraday-screener-nsg --query 'data[0].id' --raw-output)
AD=$(oci iam availability-domain list $A --query 'data[0].name' --raw-output)
img(){ oci compute image list -c "$T" $A --operating-system "Canonical Ubuntu" --operating-system-version 24.04 \
         --shape "$1" --sort-by TIMECREATED --query 'data[0].id' --raw-output; }
A1_IMG=$(img VM.Standard.A1.Flex); E2_IMG=$(img VM.Standard.E2.1.Micro)

launch(){ oci compute instance launch -c "$T" $A --availability-domain "$AD" --display-name intraday-screener \
  --subnet-id "$SUB" --nsg-ids "[\"$NSG\"]" --assign-public-ip true --ssh-authorized-keys-file ~/.ssh/oci_intraday.pub "$@" \
  --wait-for-state RUNNING --max-wait-seconds 900 --query 'data.{id:id,state:"lifecycle-state",shape:shape}' --output json 2>&1; }

# Mumbai has a single availability domain, but three fault domains (separate
# hardware pools); capacity can differ between them, so try each explicitly.
FDS=(FAULT-DOMAIN-1 FAULT-DOMAIN-2 FAULT-DOMAIN-3)

for i in $(seq 1 $ROUNDS); do
  for shape in A1 E2; do for fd in $FDS; do
    if [ $shape = A1 ]; then OUT=$(launch --fault-domain $fd --shape VM.Standard.A1.Flex --shape-config '{"ocpus":1,"memoryInGBs":6}' --image-id $A1_IMG)
    else OUT=$(launch --fault-domain $fd --shape VM.Standard.E2.1.Micro --image-id $E2_IMG); fi
    if echo "$OUT" | grep -q '"RUNNING"'; then
      echo "round $i: $shape in $fd LAUNCHED"
      ID=$(echo "$OUT" | grep -o '"ocid1.instance[^"]*"' | tr -d '"')
      oci compute instance list-vnics --instance-id "$ID" $A --query 'data[0]."public-ip"' --raw-output
      exit 0
    fi
    echo "round $i $shape $fd: $(echo "$OUT" | grep -o '"message": "[^"]*"' | head -1)"
    sleep 60   # slower pacing: faster retries trigger "Too many requests"
  done; done
  [ $i -lt $ROUNDS ] && sleep 300
done
echo "No capacity after $ROUNDS rounds"; exit 1
