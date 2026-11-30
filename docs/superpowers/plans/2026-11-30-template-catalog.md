# Template catalog implementation plan

> Spec: `docs/superpowers/specs/2026-11-30-template-catalog-design.md`

## Contract

| Key | Name | Image (linux/amd64 digest) | Host port |
|---|---|---|---|
| `nginx-demo` | Nginx Web Server | `nginx@sha256:62223d64…` | 18080 |
| `traefik-whoami` | Traefik Whoami | `traefik/whoami@sha256:80f8bb74…` | 18081 |
| `caddy-web` | Caddy Web Server | `caddy@sha256:fc9cbc10…` | 18082 |
| `apache-httpd` | Apache HTTP Server | `httpd@sha256:5ddc1314…` | 18083 |
| `http-echo` | HTTP Echo Service | `ealen/echo-server@sha256:491b3159…` | 18084 |

`nginx-demo` is retained because deployment `8825b6ae…` references it; the
browser never shows the "Demo" word.

## Steps

- [x] Add failing backend test for five labels/digests/ports, legacy rename and new deploys.
- [x] Add failing agent tests for three new pinned digests and substitution rejection.
- [x] Add failing frontend test for five clean labels in the selector.
- [x] Extend `APPROVED_TEMPLATES`, legacy-key migration and field upgrades in `seed_templates`.
- [x] Mirror the five key→digest pairs in `agent/nimbusops_agent/docker_exec.py`.
- [x] Run targeted suites red→green, then full `pytest`, `npm test`, `npm run build`.
- [x] Restart only local backend (53075) and frontend (53076); verify API and page.
