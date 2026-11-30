# Design: production-style deployment template catalog

## Intent

Make `/deployments` look like a production service catalog: no "Demo" in
display labels or new keys, and five selectable pinned services. The existing
tracked nginx deployment keeps its internal key so live lifecycle operations
and operation history stay intact.

## Goals

- Rename labels: `Nginx Demo` → `Nginx Web Server`, `Whoami Demo` → `Traefik Whoami`.
- Rename the unused `whoami-demo` key to `traefik-whoami`; migrate any rows that
  reference it. Keep `nginx-demo` because a live deployment references it.
- Add `caddy-web` (18082), `apache-httpd` (18083), `http-echo` (18084), each
  pinned to the official linux/amd64 manifest digest from Docker Hub.
- Have `seed_templates` update existing rows (name, description, image, ports)
  and rename legacy keys, so the live local database is fixed on restart.
- Keep the pin contract: backend and agent accept only key-specific exact digests.
- Run backend/agent/frontend suites, then restart only local backend and frontend.

## Non-goals

- No VM, agent, worker, proxy, database-file or tunnel changes.
- No arbitrary image input or operator-editable catalog.
- No container rename for already-tracked deployments.

## Constraints

- Verified on 2026-11-30 from Docker Hub registry manifests: caddy:alpine
  `sha256:fc9cbc…`, httpd:alpine `sha256:5ddc13…`, ealen/echo-server:latest
  `sha256:491b31…` (the same lookup reproduces the existing nginx pin).
- Probe contract stays `GET /` → HTTP 200; all five images satisfy it.
- The frontend selector is enabled only when more than one approved template exists.

## Approaches considered

1. Change display names only, leave keys. Rejected: leaves "Demo" in the whoami key.
2. Rename every key and migrate all rows. Rejected: needlessly breaks the live
   nginx deployment and the independently packaged agent already in the field.
3. Chosen: rename the unused key, keep the live-bound key, add three new pinned
   keys, and upgrade existing rows in `seed_templates`.

## Expected verification

- Targeted backend, agent and frontend tests red before implementation, green after.
- Full `pytest`, `npm test`, `npm run build`.
- Restart backend/frontend; `/api/v1/templates` shows five clean names; `/deployments` returns 200.
