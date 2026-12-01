# Design — "Nimbus Sky & Cloud" light theme (2026-11-30)

## Intent
Bright, modern sky-and-cloud control plane. Professional, high-contrast, readable.
No API contract changes, no form behavior changes, no testid/ARIA structure changes.

## Token remap (single lever)
Tailwind tokens in `frontend/tailwind.config.js` change meaning; component class
names stay untouched wherever possible.

- `ink.*` → dark slate text ramp: `ink-100` = `#1E293B`, `ink-50` = `#0F172A`,
  `ink-950/900/850` = white surfaces (`#FFFFFF` / `rgba(255,255,255,0.92)`),
  `ink-800..200` = sky-tinted neutrals for borders, hover fills, muted text.
- `surface.*` → sky surfaces: `0..3` = white, `muted` = `#F1F5F9`,
  `elevated` = `#FFFFFF`, `border` = `#BAE6FD`.
- `border.subtle` = `#E0F2FE`, `border.strong` = `#BAE6FD`.
- `signal.info` → `#0284C7` (primary accent), `ok/warn/bad/revoked` unchanged,
  `signal-good` alias added (already used by 5 files, never defined).

## Global (`frontend/src/index.css`)
- `color-scheme: light`.
- Body: sky gradient `#F0F9FF → #E0F2FE` + soft radial `#BAE6FD` glow at top,
  text `#0F172A`.
- Scrollbar thumb: `#7DD3FC`; sidebar: white surface, `#BAE6FD` border.
- Focus ring: `#38BDF8`.

## Deliberate call: terminal/command/SHA blocks stay dark
"High contrast and easy to copy" — dark slate (`#0F172A`) on sky-white looks
cheap and reduces scanability. Dark surface + light monospace text is the
professional pattern (GitHub, Stripe, Vercel consoles). Blocks affected:
`CopyField`, `Settings` env contract, `Applications` operation panel,
`TargetRegistration` inline `code`, `Onboarding` command blocks.

## Cloud motifs (new shared component `src/components/CloudMotif.tsx`)
- `NimbusMark`: layered gradient cloud SVG (`#38BDF8 → #0284C7`). Replaces the
  plain "N" square in AppShell nav + Sidebar brand and Login.
- `CloudBackdrop`: fixed, `pointer-events-none`, low-opacity SVG clouds +
  top radial glow. Rendered once in AppShell main column and on Login.

## Corner softening (cloud aesthetic)
- Shared UI primitives (Card, Panel, Dialog, ConfirmDialog, Toast, Kpi,
  CredentialDialogs): `rounded-xl → rounded-2xl`.
- StatusBadge: already `rounded-full`.

## Hand-touched files (Tailwind can't reach)
- `index.css`: sidebar colors, scrollbar, focus ring.
- `TargetRegistration.tsx`: inline `<style>` block with hardcoded dark hexes
  (ponytail block from earlier task) — swapped to sky values inline.
- `Login.tsx`: page background class + cloud backdrop + mark.
- `AppShell.tsx`: header/footer surfaces, backdrop mount.
- `Sidebar.tsx` + `ServerList.tsx`: hardcoded sidebar/input fills.
- `AutomaticSetup.tsx` / `SetupHistory.tsx`: prose text inherits body color;
  SetupHistory list item border → sky border.

## Verification
`npm test`, `npm run build` in `frontend/`; restart frontend via
`supervise.py --restart frontend`; visually verify `/login`, `/servers`,
`/servers/new`, `/deployments` (read-only probes + screenshot via Playwright
if available).
