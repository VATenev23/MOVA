#!/bin/sh
# Test accounts for each role (week 4, brief §14): one planner and one admin,
# each with a new random password, printed once. Run on the server from the
# repository root after the first `up`:
#
#   sh deploy/test-accounts.sh
#
# Hand the passwords to the jury or the testers directly; never commit them.
# Running it again for the same email only changes that account's password.
set -eu

COMPOSE="docker compose -f compose.yaml -f deploy/compose.prod.yaml --env-file deploy/.env"

account() {
	email="$1"
	role="$2"
	password=$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-16)
	if $COMPOSE exec -T -e MOVA_NEW_PASSWORD="$password" api python -m mova_api.users add "$email" --role "$role" >/dev/null 2>&1; then
		:
	else
		$COMPOSE exec -T -e MOVA_NEW_PASSWORD="$password" api python -m mova_api.users set-password "$email" >/dev/null
	fi
	printf '%-26s %-8s %s\n' "$email" "$role" "$password"
}

echo "Тестови акаунти (паролите се показват само сега):"
account "planner@mova.test" planner
account "admin@mova.test" admin
