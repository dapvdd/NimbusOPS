# NimbusOps frontend

React 18 + TypeScript + Vite + Tailwind CSS dashboard for NimbusOps:
fleet overview, servers/host detail, approved Docker applications,
activity/operations, Add Server onboarding, and settings. It talks only
to the control server's `/api/v1` API — never to agents or Docker
directly. Visual direction: [../DESIGN.md](../DESIGN.md).

## Run

```bash
npm install
npm run dev        # http://localhost:5173, proxies /api to 127.0.0.1:8000
npm test           # Vitest unit tests (jsdom)
npm run build      # tsc -b && vite build  ->  dist/
npm run preview    # preview the production build
```

The dev proxy target defaults to `http://127.0.0.1:8000` and can be
overridden, e.g. `API_PROXY_TARGET=http://127.0.0.1:8020 npm run dev`
(see `vite.config.ts`). Full-stack setup: [../docs/DEVELOPMENT.md](../docs/DEVELOPMENT.md).

## Layout

| Path | Contents |
| --- | --- |
| `src/views/` | Route views: Overview, Servers, ServerDetail/HostDetail, Applications, Activity, Onboarding/AutomaticSetup/TargetRegistration, SetupHistory, Settings, Login (tests in `src/views/__tests__/`) |
| `src/api/` | API client and shared types (`client.ts`, `types.ts`, `provisioning.ts`) |
| `src/hooks/` | Data hooks (`useFleet`, `useOnboarding`) |
| `src/lib/` | Formatting, host status, onboarding/agent-command helpers, build identity, error guidance |
| `src/ui/` | Small design-system primitives (Button, Card, Dialog, Tabs, Toast, …) |
| `src/components/` | App shell, sidebar, server list, metric cards, status badges |
| `src/auth/` | Operator session handling (token kept in memory only) |
| `public/` | Static files served as-is: `nimbusops-prep.sh` onboarding helper and `releases/` pinned agent bundles (immutable; never overwrite a published release) |
| `scripts/` | Browser/e2e checks (`e2e-onboarding.mjs`, audit/status helpers); see [../docs/E2E.md](../docs/E2E.md) |

Operator session tokens live in JavaScript memory only — never in
localStorage/sessionStorage/cookies. See [../docs/SECURITY.md](../docs/SECURITY.md).
