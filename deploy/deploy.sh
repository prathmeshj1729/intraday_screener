#!/usr/bin/env bash
# Push the current code to the VM and restart the app. Run from your laptop:
#   deploy/deploy.sh <vm-public-ip>
# First-time setup also needs deploy/setup.sh (see README "Deploying").
set -euo pipefail
IP="${1:?usage: deploy/deploy.sh <vm-public-ip>}"
KEY="${KEY:-$HOME/.ssh/oci_intraday}"
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=accept-new "ubuntu@$IP")
cd "$(dirname "$0")/.."

# Your IP changes (mobile hotspot): open SSH for the current one first.
deploy/allow_my_ip.sh || echo "warning: couldn't update the SSH rule (is your OCI login valid? run: oci session refresh)"

echo "== upload code (git-visible files only; ignored files like .env and data/ are never sent)"
git ls-files -z --cached --others --exclude-standard | rsync -az --from0 --files-from=- -e "ssh -i $KEY" ./ "ubuntu@$IP:/tmp/intraday-screener-src/"
"${SSH[@]}" 'sudo mkdir -p /opt/intraday-screener &&
  sudo rsync -a --delete --exclude .env --exclude data/ --exclude .venv/ /tmp/intraday-screener-src/ /opt/intraday-screener/ &&
  sudo chown -R screener:screener /opt/intraday-screener 2>/dev/null || true'

if "${SSH[@]}" 'systemctl is-enabled intraday-screener >/dev/null 2>&1'; then
  echo "== install requirements and restart"
  "${SSH[@]}" 'sudo -u screener /opt/intraday-screener/.venv/bin/pip install -q -r /opt/intraday-screener/requirements.txt &&
    sudo systemctl restart intraday-screener && sleep 3 && systemctl is-active intraday-screener'
else
  echo "Code uploaded. First-time setup still needed: see README 'Deploying'."
fi
