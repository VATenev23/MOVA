#!/bin/bash
# Copy MOVA to the server and run the setup there (decision 0004).
# Run on a team laptop (macOS, Linux, or Git Bash on Windows), from the repo root:
#
#   bash deploy/push.sh ubuntu@<server-ip> [ssh-key] [domain]
#
# The repository is private, so the server doesn't clone it: this copies the
# files tracked in Git, plus the Meden Rudnik network built on this laptop
# (data/regions/meden-rudnik/generated/, not in Git), over SSH. Nothing else:
# no .env, no runs/, no caches. Then it runs deploy/setup-server.sh on the server.
#
# Run it again after a git pull to update the server; the setup keeps
# deploy/.env, the database and the worker token.
set -euo pipefail

server="${1:?usage: bash deploy/push.sh ubuntu@<server-ip> [ssh-key] [domain]}"
key="${2:-$HOME/.ssh/mova_server}"
domain="${3:-}"
cd "$(dirname "$0")/.."

region="data/regions/meden-rudnik/generated"
if [ ! -f "$region/base.net.xml" ] || [ ! -f "$region/trips.xml" ]; then
  echo "$region is missing: build it first with python -m simulation.region data/regions/meden-rudnik" >&2
  exit 1
fi
ssh_cmd=(ssh -i "$key" -o StrictHostKeyChecking=accept-new)
host="${server#*@}"
if [ -z "$domain" ] && [[ "$host" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  domain="${host}.sslip.io"  # no DNS needed; Let's Encrypt issues a certificate for it
fi

echo "Making sure the server has rsync ..."
"${ssh_cmd[@]}" "$server" 'command -v rsync >/dev/null || (sudo apt-get -o DPkg::Lock::Timeout=900 update -q && sudo apt-get -o DPkg::Lock::Timeout=900 install -y -q rsync)'

list="$(mktemp)"
trap 'rm -f "$list"' EXIT
git ls-files > "$list"
printf '%s\n' "$region/base.net.xml" "$region/trips.xml" >> "$list"

echo "Copying $(wc -l < "$list" | tr -d ' ') files to $server:mova ..."
rsync -az --files-from="$list" -e "${ssh_cmd[*]}" ./ "$server:mova/"

echo "Running the setup on the server ..."
"${ssh_cmd[@]}" -t "$server" "cd ~/mova && bash deploy/setup-server.sh $domain"
