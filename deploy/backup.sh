#!/bin/sh
# Nightly backup for deploy/compose.prod.yaml: the database (pg_dump, custom
# format) and the stored job files, one folder per day, the last
# BACKUP_KEEP_DAYS days kept. Runs once at start, then every day at 03:00 UTC.
set -eu

KEEP="${BACKUP_KEEP_DAYS:-14}"

backup() {
	day="/backups/$(date -u +%Y-%m-%dT%H%MZ)"
	mkdir -p "$day"
	pg_dump -h db -U mova -d mova --format=custom --file "$day/mova.dump"
	tar -czf "$day/storage.tar.gz" -C /storage .
	# A dump that can't be listed is not a backup: check it before trusting it.
	pg_restore --list "$day/mova.dump" > /dev/null
	echo "backup ok: $day ($(du -sh "$day" | cut -f1))"
	find /backups -mindepth 1 -maxdepth 1 -type d -mtime +"$KEEP" -exec rm -rf {} +
}

backup
while true; do
	now=$(date -u +%s)
	next=$(date -u -d "$(date -u +%Y-%m-%d) 03:00" +%s 2>/dev/null || echo $((now + 86400)))
	[ "$next" -le "$now" ] && next=$((next + 86400))
	sleep $((next - now))
	backup || echo "backup FAILED at $(date -u)"
done
