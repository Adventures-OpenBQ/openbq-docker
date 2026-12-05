# openbq-worker runbook

The worker (openbq-worker-api, openbq-worker, ntfy) is opt-in: nothing here changes the default
stack. It starts with Rita: `docker-compose.v6.yml` brings up the worker services alongside her,
so that overlay now needs `worker.env` (step 2) and the worker image (step 1) before `up`. Run
every command from the repository root. `scripts/verify-worker.sh` runs the whole path with fakes
and is the reference for each step. In every command, `DC` is:

```sh
DC="docker compose -f docker-compose.yml -f docker-compose.v3.yml -f docker-compose.v6.yml"
```

For a stack without Rita, name `docker-compose.worker.yml` in place of the v3 and v6 overlays.

## 1. Build

The image `openbq-worker:10.0.0` is built locally from the openbq-worker source
(`docker build -t openbq-worker:10.0.0 <path to the openbq-worker checkout>`) and is never pulled (`pull_policy: never`). Build it before step 4. Build from `main` of https://github.com/Adventures-OpenBQ/openbq-worker: an image built before the widget provider exits with "nothing to watch".

## 2. Settings

```sh
cp worker.env.example worker.env && chmod 600 worker.env
python3 -c 'import secrets; print(secrets.token_urlsafe(32))'   # paste as OPENBQ_WORKER_SECRET
```

`worker.env` is read after `credentials.demo.env` and `credentials.env` (the stack's Basic pair,
which the worker presents to openbq-api). Set `OPENBQ_WORKER_SECRET`, `OPENBQ_WORKER_NTFY_TOPIC`,
`OPENBQ_WORKER_NTFY_TOKEN` (step 3) and `OPENBQ_WORKER_PUBLIC_URL`. The worker exits at start
without the topic and the public URL, because the overlay always sets `NTFY_URL`.

`credentials.env` must set `OPENBB_API_AUTH=true` plus the username and password (the stack's
Basic pair). `credentials.demo.env` carries no such pair, so without it the worker-api is open to
every container on `openbq-internal`: other containers there can reach `openbq-worker-api:8000`
directly, and Basic auth is the only thing that stops them.

Optional: `OPENBQ_WORKER_ODP_URL`. Unset, every weekday counts as a session, so `sessions`
schedules fire on exchange holidays. Set it to the openbq-api URL to use its exchange calendar
only if that API serves one; compose does not wire it.

In the repository's `.env` (not `worker.env`), set the two ntfy values for iOS delivery:

```
NTFY_BASE_URL=<the one door the phone subscribes through>
NTFY_UPSTREAM_BASE_URL=https://ntfy.sh
```

ntfy has one base URL, and iOS wakeups are keyed on it, so pick one door for the phone. Leave
both empty for a stack that must never call out.

Rita: `docker-compose.v6.yml` sets `OPENBQ_WORKER_RITA_URL` to `http://tailscale:7777` for you,
and that wins over `worker.env`. With `docker-compose.worker.yml` alone the key is optional; unset,
every firing is a plain notice. Rita runs in the tailscale service's network namespace, so she has no
`openbq-rita` name on `openbq-internal`. The tailscale service is on that network and Rita listens
on port 7777 there, so `http://tailscale:7777` reaches her. Tried on 2026-12-05 with the `openbq-rita:6.0.0` image
behind a stand-in for the tailscale container and a fake model, and the same day through a real
tailscale sidecar as far as her query route. A report from a real model has not been tried.

## 3. ntfy account and topic

ntfy runs deny-all with one account and one topic. Start ntfy once so it creates its auth file,
then (`worker.env` must exist first, from step 2: compose requires it at config time):

```sh
TOPIC=<topic>   # the topic name chosen below
read -rs NTFY_PASSWORD; export NTFY_PASSWORD
$DC up -d ntfy
$DC exec -T -e NTFY_PASSWORD ntfy ntfy user add worker
$DC exec -T ntfy ntfy access worker "$TOPIC" rw
$DC exec -T ntfy ntfy token add worker      # prints tk_...: OPENBQ_WORKER_NTFY_TOKEN
```

Use a topic name that is hard to guess, and set it as `OPENBQ_WORKER_NTFY_TOPIC`. Keep the
password for the phone; the worker uses the token.

## 4. Start

```sh
$DC up -d openbq-worker-api openbq-worker ntfy
```

`depends_on` brings up the stack's openbq-api if it is not running. That is the base file's
service, so the base stack must already be set up in this checkout (`ts.env` present, the
`openbq-local:10.0.0` image built or pulled); without `ts.env` compose refuses the base file.

### Trying the worker without the base stack

To run the worker against an API image already on the machine, leave `docker-compose.yml` out and
supply the API service and the bridge in a small override kept outside the repository:

```yaml
# worker-try.yml
services:
  openbq-api:
    profiles: [worker]
    image: <an openbq-local tag already on this machine>
    pull_policy: never
    env_file: [./credentials.demo.env]
    networks: [openbq-internal]
networks:
  openbq-internal:
    driver: bridge
```

```sh
docker compose -p worker-try -f docker-compose.worker.yml -f <path>/worker-try.yml --profile worker up -d --no-build
```

Use its own project name (`-p`) so it shares nothing with a running stack, and remove it with
`down -v`. This form was used for the live checks (one ECB yield-curve watch, 2026-12-04).

## 5. Verify

```sh
scripts/verify-worker.sh
```

It uses a throwaway project and fakes, and does not touch a running stack's containers, volumes
or networks. The smoke overlay needs Docker Compose >= 2.24 (`!override`).

## 6. Deferred: gateway and tailnet exposure

The worker-api has no host port and is not reachable from the phone or the gateway yet. Gateway
routes and tailnet names for it, and for ntfy, are deferred; until then pushes work only where
`OPENBQ_WORKER_PUBLIC_URL` and ntfy's base URL point at something the phone can reach.

When ntfy does get a door: ntfy counts every caller through one proxy as a single visitor, the
proxy's address. A flood of bad-credential requests at that door can use up the per-visitor
budget and lock the phone out too. If the phone stops receiving, check ntfy's logs for rate
limiting and restart ntfy; keep the door reachable only over the tailnet or a Funnel you trust.
