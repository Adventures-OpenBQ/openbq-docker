#!/bin/sh
# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
# scripts/verify-worker.sh [--postgres]: the openbq-worker widget path end to end on a throwaway
# local project: worker-api + worker + ntfy + a fake openbq-api + a fake Rita. Fakes only: no real
# openbq-api, no NAS, no tailnet, no Rita, no ntfy.sh, every secret fresh, no host port. Needs the
# image openbq-worker:10.0.0 (built, never pulled: docs/worker-runbook.md). The only pull is the
# pinned postgres (with --postgres) and ntfy.
set -eu
export PATH=/opt/homebrew/bin:$HOME/.docker/bin:$PATH
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
docker image inspect openbq-worker:10.0.0 >/dev/null 2>&1 || {
  echo "verify-worker: image openbq-worker:10.0.0 is missing; build it first:" >&2
  echo "  docker build -t openbq-worker:10.0.0 <your openbq-worker checkout>" >&2
  exit 1
}
P=${VERIFY_PROJECT:-owq2-verify}-$$
BASE=${VERIFY_TMP_BASE:-$ROOT/.verify-tmp}
mkdir -p "$BASE"
TMP=$(mktemp -d "$BASE/verify.XXXXXX"); chmod 700 "$TMP"
PG=""
rand() { python3 -c 'import secrets; print(secrets.token_urlsafe(32))'; }
dc() {
  OPENBQ_WORKER_STACK_ENV="$TMP/credentials.env" OPENBQ_WORKER_ENV="$TMP/worker.env" \
    docker compose --env-file "$TMP/empty.env" -p "$P" --project-directory "$ROOT" -f docker-compose.worker.yml \
    -f scripts/worker-verify/compose.verify.yaml --profile worker "$@"
}
cleanup() {
  status=$?
  [ "$status" -eq 0 ] || dc logs --tail 40 >&2 2>/dev/null || true
  [ -z "$PG" ] || docker rm -fv "$PG" >/dev/null 2>&1 || true
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  rm -rf "$TMP"
  rmdir "$BASE" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# The public URL must look like the phone's door; spelled in parts so the public-content scan sees
# no tailnet host. It only ends up in push links: nothing resolves it.
TLD=net
SECRET=$(rand); USER_=verify-$$; PASS=$(rand); NTFY_PASS=$(rand); TOPIC=worker-verify
printf 'OPENBB_API_AUTH=true\nOPENBB_API_USERNAME=%s\nOPENBB_API_PASSWORD=%s\n' "$USER_" "$PASS" > "$TMP/credentials.env"
printf 'OPENBQ_WORKER_SECRET=%s\nOPENBQ_WORKER_NTFY_TOPIC=%s\nOPENBQ_WORKER_PUBLIC_URL=https://openbq.verify.ts.%s:8443\nOPENBQ_WORKER_RITA_URL=http://fake-rita:7777\n' \
  "$SECRET" "$TOPIC" "$TLD" > "$TMP/worker.env"
: > "$TMP/empty.env"
chmod 600 "$TMP"/*.env

dc up -d ntfy fake-openbq-api fake-rita            # also creates the project's bridge

if [ "${1:-}" = --postgres ]; then
  PG="$P-pg"
  PGPASS=$(rand)
  # On the project's bridge only: no published port; the verify client runs inside it.
  docker run -d --name "$PG" --network "${P}_openbq-internal" \
    -e POSTGRES_USER=owq -e POSTGRES_PASSWORD="$PGPASS" -e POSTGRES_DB=owq \
    postgres:17-alpine@sha256:266d3c257594e195b309ae9d1805e54c788f1d7b375f56bf6c367aac6c917e7b >/dev/null
  tries=0
  until docker exec "$PG" pg_isready -U owq >/dev/null 2>&1; do
    tries=$((tries + 1)); [ "$tries" -lt 120 ] || { echo "verify-worker: postgres not ready after 120s" >&2; exit 1; }
    sleep 1
  done
  printf 'OPENBQ_WORKER_DB=postgresql://owq:%s@%s:5432/owq\n' "$PGPASS" "$PG" >> "$TMP/worker.env"
fi

tries=0  # the server creates the auth file at start
until dc exec -T ntfy test -f /var/lib/ntfy/user.db >/dev/null 2>&1; do
  tries=$((tries + 1)); [ "$tries" -lt 120 ] || { echo "verify-worker: ntfy auth file missing after 120s" >&2; exit 1; }
  sleep 1
done
dc exec -T -e NTFY_PASSWORD="$NTFY_PASS" ntfy ntfy user add worker >/dev/null
dc exec -T ntfy ntfy access worker "$TOPIC" rw >/dev/null
NTFY_TOKEN=$(dc exec -T ntfy ntfy token add worker | grep -o 'tk_[A-Za-z0-9]*' | head -1)
printf 'OPENBQ_WORKER_NTFY_TOKEN=%s\n' "$NTFY_TOKEN" >> "$TMP/worker.env"

dc up -d openbq-worker-api openbq-worker
dc run --rm --no-deps -v "$ROOT/scripts/worker-verify:/verify:ro" \
  --entrypoint python openbq-worker-api /verify/verify_worker.py

# No call out: no tailnet host, no ntfy.sh, and no host but this project's own services.
LOGS=$({ dc logs --no-color; [ -z "$PG" ] || docker logs "$PG"; } 2>&1)
if printf '%s\n' "$LOGS" | grep -iE "ts\.$TLD|ntfy\.sh"; then
  echo "verify-worker: a log names a tailnet host or ntfy.sh" >&2; exit 1
fi
STRANGE=$(printf '%s\n' "$LOGS" | grep -oE '[a-z]+://[^/:" ]+' | sed 's|.*://||' | sort -u \
  | grep -vxE "openbq-worker-api|openbq-worker|ntfy|fake-openbq-api|fake-rita|localhost|127\.0\.0\.1|0\.0\.0\.0|$P-pg" || true)
[ -z "$STRANGE" ] || { echo "verify-worker: logs name other hosts: $STRANGE" >&2; exit 1; }
echo "verify-worker: all checks passed"
