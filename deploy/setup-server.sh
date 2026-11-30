#!/bin/bash
# One-command setup of MOVA on a fresh Ubuntu 24.04 server (decision 0004).
# Run ON the server, from the repository folder that deploy/push.sh copied:
#
#   cd ~/mova && bash deploy/setup-server.sh [domain]
#
# domain: optional. Without it, <public-ip>.sslip.io is used, which needs no
# DNS and gets a Let's Encrypt certificate like any domain.
#
# It does, and can be run again safely (each step checks first):
#   1. installs Docker, Compose, Python venv and rsync from Ubuntu's own packages;
#   2. opens ports 80 and 443 in the server's own firewall (Oracle's Ubuntu
#      images block everything but SSH by default; the cloud's security list
#      must allow them too, see deploy/README.md);
#   3. writes deploy/.env once: the domain and a random database password;
#   4. builds and starts the site, the API, the database and the backups;
#   5. registers the Meden Rudnik region (needs data/regions/meden-rudnik/generated/,
#      which deploy/push.sh copies);
#   6. starts one worker on the server as a system service, with its own token.
#
# Test accounts are left for you, because their passwords are shown once:
#   sh deploy/test-accounts.sh        (after logging in again, see the end)
set -euo pipefail

cd "$(dirname "$0")/.."
REPO="$(pwd)"
REGION="data/regions/meden-rudnik"
COMPOSE=(sudo docker compose -f compose.yaml -f deploy/compose.prod.yaml --env-file deploy/.env)
WORKER_DIR=/opt/mova-worker
WORKER_ENV=/etc/mova/worker.env

step() { printf '\n== %s\n' "$1"; }

step "1/6 Packages"
if ! command -v docker >/dev/null || ! sudo docker compose version >/dev/null 2>&1; then
  sudo apt-get -o DPkg::Lock::Timeout=900 update -q
  sudo apt-get -o DPkg::Lock::Timeout=900 install -y -q docker.io docker-compose-v2 python3-venv python3-pip rsync curl openssl libxrender1 libgl1  # the last two: SUMO binaries link them
  sudo systemctl enable --now docker
fi
sudo usermod -aG docker "$USER"  # for later logins; this script uses sudo
docker --version || sudo docker --version

step "2/6 Firewall: ports 80 and 443"
for port in 80 443; do
  if ! sudo iptables -C INPUT -p tcp -m state --state NEW --dport "$port" -j ACCEPT 2>/dev/null; then
    sudo iptables -I INPUT 1 -p tcp -m state --state NEW --dport "$port" -j ACCEPT
  fi
done
if command -v netfilter-persistent >/dev/null; then sudo netfilter-persistent save >/dev/null; fi
if command -v ufw >/dev/null && sudo ufw status | grep -q "Status: active"; then
  sudo ufw allow 80/tcp && sudo ufw allow 443/tcp
fi
echo "ports 80 and 443 accepted by this server (the cloud security list must allow them too)"

step "3/6 deploy/.env"
if [ ! -f deploy/.env ]; then
  domain="${1:-}"
  if [ -z "$domain" ]; then
    ip="$(curl -fsS --max-time 10 https://api.ipify.org)"
    domain="${ip}.sslip.io"
  fi
  umask 077
  {
    echo "MOVA_DOMAIN=${domain}"
    echo "POSTGRES_PASSWORD=$(openssl rand -base64 24 | tr -d '/+=')"
    echo "SESSION_HOURS=12"
    echo "BACKUP_KEEP_DAYS=14"
  } > deploy/.env
  echo "wrote deploy/.env for ${domain} (the password stays in that file only)"
else
  echo "deploy/.env exists, kept as it is"
fi
DOMAIN="$(grep '^MOVA_DOMAIN=' deploy/.env | cut -d= -f2)"

step "4/6 Build and start (first time: several minutes)"
"${COMPOSE[@]}" up -d --build
for _ in $(seq 1 60); do
  if curl -fsS --max-time 3 http://127.0.0.1:8000/api/health | grep -q '"database":"ok"'; then break; fi
  sleep 3
done
curl -fsS http://127.0.0.1:8000/api/health && echo

step "5/6 Region"
if [ ! -f "$REGION/generated/base.net.xml" ] || [ ! -f "$REGION/generated/trips.xml" ]; then
  echo "missing $REGION/generated/: copy it with deploy/push.sh, then run this script again" >&2
  exit 1
fi
"${COMPOSE[@]}" exec -T api python -m mova_api.regions add /data/regions/meden-rudnik

step "6/6 Worker on the server"
if [ ! -x "$WORKER_DIR/bin/python" ]; then
  sudo python3 -m venv "$WORKER_DIR"
fi
sudo "$WORKER_DIR/bin/pip" install -q --upgrade pip
sudo "$WORKER_DIR/bin/pip" install -q eclipse-sumo==1.28.0 "$REPO/packages/simulation" "$REPO/apps/worker"
if ! sudo test -f "$WORKER_ENV"; then
  token="$("${COMPOSE[@]}" exec -T api python -m mova_api.workers add server-worker | tail -n 1)"
  sudo install -d -m 700 /etc/mova
  printf 'MOVA_WORKER_TOKEN=%s\nMOVA_API_URL=http://127.0.0.1:8000\n' "$token" | sudo tee "$WORKER_ENV" >/dev/null
  sudo chmod 600 "$WORKER_ENV"
fi
sudo tee /etc/systemd/system/mova-worker.service >/dev/null <<UNIT
[Unit]
Description=MOVA worker (runs SUMO jobs from the API)
After=docker.service network-online.target
Wants=network-online.target

[Service]
# Not root: a throwaway user that only owns /var/lib/mova-worker.
DynamicUser=yes
StateDirectory=mova-worker
EnvironmentFile=$WORKER_ENV
WorkingDirectory=/var/lib/mova-worker
ExecStart=$WORKER_DIR/bin/python -m mova_worker --api \${MOVA_API_URL} --work-dir /var/lib/mova-worker
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now mova-worker
sudo systemctl restart mova-worker
sleep 3
sudo systemctl --no-pager --lines=3 status mova-worker | head -n 8 || true

cat <<DONE

MOVA is up:   https://${DOMAIN}
Health:       curl https://${DOMAIN}/api/health
Worker logs:  sudo journalctl -u mova-worker -f

Last step, by you (the passwords are shown once; give them only to testers/the jury):
  exit, ssh in again (so the docker group applies), then:
  cd ~/mova && sh deploy/test-accounts.sh
DONE
