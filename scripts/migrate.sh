#!/usr/bin/env bash
# Deployment-safe migrations: waits for PostgreSQL, applies pending migrations once
# (advisory-locked), exits non-zero with a clear message on failure. Never resets data.
#   scripts/migrate.sh            apply
#   scripts/migrate.sh --check    only report pending migrations
set -euo pipefail
cd "$(dirname "$0")/.."
exec python manage.py migrate_safe --wait "${DB_WAIT_SECONDS:-60}" "$@"
