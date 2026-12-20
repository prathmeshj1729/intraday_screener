#!/usr/bin/env bash
# One-time / repeatable server setup on Ubuntu 24.04 (Oracle Cloud VM).
# Run on the VM as root, from the uploaded code directory:
#   sudo SITE=1-2-3-4.sslip.io DASH_USER=me DASH_HASH='$2a$14$...' bash deploy/setup.sh
# The code must already be in /opt/intraday-screener and .env alongside it.
set -euo pipefail

: "${SITE:?set SITE (public hostname)}"
: "${DASH_USER:?set DASH_USER}"
: "${DASH_HASH:?set DASH_HASH (bcrypt hash, not the password)}"
APP=/opt/intraday-screener

echo "== packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3-venv python3-pip curl gnupg debian-keyring debian-archive-keyring apt-transport-https netfilter-persistent iptables-persistent

if ! command -v caddy >/dev/null; then
  echo "== caddy (official repo)"
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q && apt-get install -y -q caddy
fi

echo "== service user and files"
id screener >/dev/null 2>&1 || useradd --system --home "$APP" --shell /usr/sbin/nologin screener
mkdir -p "$APP/data"
chown -R screener:screener "$APP"
chmod 600 "$APP/.env"            # token: readable only by the service user
chmod 750 "$APP"

echo "== python venv"
sudo -u screener python3 -m venv "$APP/.venv"
sudo -u screener "$APP/.venv/bin/pip" install -q --upgrade pip
sudo -u screener "$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"

echo "== constituent stock lists (data/ is never uploaded)"
if ! ls "$APP"/data/constituents/*.csv >/dev/null 2>&1; then
  (cd "$APP" && sudo -u screener .venv/bin/python scripts/update_constituents.py | tail -n 15) || true
fi

echo "== systemd"
install -m 644 "$APP/deploy/intraday-screener.service" /etc/systemd/system/intraday-screener.service
systemctl daemon-reload
systemctl enable --now intraday-screener
systemctl restart intraday-screener

echo "== caddy config"
mkdir -p /var/log/caddy && chown caddy:caddy /var/log/caddy
sed -e "s|__SITE__|$SITE|" -e "s|__USER__|$DASH_USER|" -e "s|__HASH__|$DASH_HASH|" \
  "$APP/deploy/Caddyfile.template" > /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
# validate runs as root and may create the log file; caddy runs as user caddy.
chown -R caddy:caddy /var/log/caddy
systemctl enable --now caddy
systemctl reload caddy || systemctl restart caddy

echo "== host firewall (Oracle Ubuntu images block 80/443 in iptables by default)"
for port in 80 443; do
  iptables -C INPUT -p tcp --dport $port -m state --state NEW -j ACCEPT 2>/dev/null \
    || iptables -I INPUT 5 -p tcp --dport $port -m state --state NEW -j ACCEPT
done
netfilter-persistent save

echo "== done: https://$SITE"
