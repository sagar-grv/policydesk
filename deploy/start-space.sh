#!/usr/bin/env bash
# Start Postgres inside the container, load the demo data, then serve the app.
# Used only by the public demo image (deploy/Dockerfile.space); docker compose
# runs Postgres as its own service instead.
set -euo pipefail

export PATH="/usr/lib/postgresql/15/bin:$PATH"
PGDATA="${PGDATA:-/home/user/pgdata}"
PGPORT="${PGPORT:-5432}"

if [ ! -s "$PGDATA/PG_VERSION" ]; then
  mkdir -p "$PGDATA"
  initdb -D "$PGDATA" -U helpdesk --auth=trust -E UTF8 --locale=C.UTF-8 >/dev/null
fi

pg_ctl -D "$PGDATA" -l /tmp/postgres.log -o "-k /tmp -p $PGPORT -c listen_addresses=127.0.0.1 -c fsync=off" start
sleep 1
createdb -h 127.0.0.1 -p "$PGPORT" -U helpdesk helpdesk 2>/dev/null || true
export DATABASE_URL="postgresql://helpdesk@127.0.0.1:$PGPORT/helpdesk"
python scripts/init_db.py

exec uvicorn app.main:app --host 0.0.0.0 --port 7860 --workers 1
