# NimbusOps — DESIGN.md

Design direction for the NimbusOps infrastructure console.
This file supplies visual direction. It does not replace the antislop
filter (`@antislop`, `@antislop-ui`, `@antislop-human`): antislop
removes slop, this file says what NimbusOps should look like instead.
Read this file plus `SKILL.md` of the antislop skills before writing
or reviewing any UI code. Run the antislop Pre-Delivery / Delivery
Gate audit and report PASS / FAIL / N-A / UNVERIFIED per item, with
evidence. Never invent social proof, uptime, or performance numbers;
omit them and record `NO-PROOF: user supplied none`.

- Date: 2026-12-02
- Baseline screenshots: 2026-12-02 06:45 UTC (13:45 WIB), `127.0.0.1:53076`
- Version in screenshots: `v1.0.0-rc2 · unknown` (build unknown — see Fix P0-5)
- Branch: `integration/full-mvp-rc`
  - Live worktree: `C:\Users\user\.local\share\opencode\worktree\2bef8e\full-mvp-integration` @ `ccd1023`
  - Main checkout: `C:\Users\user\NimbusOPS` @ `cbb693b` (5 theme files uncommitted at baseline)
- No `DESIGN.md` existed before this file.

## 1. What this product is

NimbusOps is a self-hosted, operator-run infrastructure console,
not a SaaS marketing site and not a generic admin template.

- One operator (`p0-demo-admin`, ADMIN) watches a small hybrid fleet
  and deploys approved Docker applications to it.
- Fleet at baseline: 4 registered, 1 online, 3 offline, 0 stale,
  0 revoked, 0 awaiting.
  - Online: `ubuntuserver` — executor, Docker enabled.
  - Offline: `nimbusops` (Azure, telemetry-only, last heartbeat
    2026-11-30 08:44:04 UTC, 46h ago), `ubuntuserver-demo2`
    (telemetry-only, VM saved/stopped at baseline), `vm-david-az-01`
    (Azure, telemetry-only).
  - Managed deployments at baseline, both on `ubuntuserver`:
    `nimbusops-nginx-demo-49f25b7c` and
    `nimbusops-traefik-whoami-49f25b7c` (deploy succeeded
    2026-12-01 11:43:35 UTC, operation `d3654f2f`).
- The demo story is: provisioning works, deployment works, and the
  console tells the truth about what is up, what is down, and what
  it does not know. A pretty dashboard that lies about host health
  fails the demo even if it looks good.

## 2. Design principles

1. **Trust first.** Every number shows its age and its source.
   A stale value presented as current is a bug, not a cosmetic issue.
   If a value cannot be measured, show `UNVERIFIED`, never `PASS`.
2. **One screen, one decision.** Overview answers "what needs me
   now?". Server detail answers "can I trust this host?".
   Applications answers "what is running, and can I change it?".
   Do not repeat the same KPI cards on every screen to fill space.
3. **Operator action over decoration.** Buttons, gates, and
   confirmations are the product. Decoration that does not help an
   operator decide or act is removed.
4. **Host identity is the brand.** Hostname + Host ID + environment
   is what makes a screen unmistakably NimbusOps. No invented
   hero copy, no fake stats, no "Supercharge your workflow".
5. **Gates stay visible and honest.** Docker enablement, deployment
   admission, reconciliation, and admin-cancel are security gates.
   Show why a control is disabled, what unblocks it, and who must
   approve — in plain words, on the control itself.
6. **Light console, dense where it matters.** Keep the existing
   Sky & Cloud light theme. Density belongs in tables and timelines,
   not in marketing whitespace.

## 3. Visual identity — Sky & Cloud (existing tokens, do not reinvent)

These tokens are verified from `frontend/tailwind.config.js` and
`frontend/src/index.css` in the live worktree. Use them; do not
introduce a second palette.

- Surfaces: `#F5FAFE` (surface-1 / elevated), `#EAF3FB`
  (surface-2), `#E4EFF8` (surface-3), `#DCEAF5` (muted).
- Borders: `#BAE6FD` (subtle), `#7DD3FC` (strong).
- Text (ink): `#020617` (primary), `#0F172A`, `#1E293B`, `#334155`
  (secondary). Dark text on light surfaces, always.
- Background: `radial-gradient(ellipse 80% 45% at 50% -10%,
  rgba(186,230,253,0.55), transparent 70%)` over
  `linear-gradient(180deg, #f0f9ff 0%, #e0f2fe 100%)`, fixed.
  This is the only gradient allowed. No purple gradients, no
  glassmorphism, no rainbow.
- Signal colours — status only, never decoration:
  ok/good `#059669`, warn `#D97706`, bad `#DC2626`,
  info/pending `#0284C7`, revoked `#7C3AED`.
- Shadows: `cloud` `0 8px 24px rgba(14,165,233,0.08)`,
  `cloud-lg` `0 16px 40px rgba(14,165,233,0.12)`.
- Type: Inter (`sans` in Tailwind) for UI text; `ui-monospace,
  SFMono-Regular, Menlo, Consolas` for Host IDs, operation IDs,
  container names, paths, and URLs. Inter is already the system
  font — do not swap it for novelty. Differentiate with weight,
  size, and mono IDs, not with a new font.
- Sidebar: 240px, collapsed 92px, sticky, `rgba(234,243,251,0.94)`,
  right border `#7dd3fc`. Keep it. It is the console frame.
- Identity plates (existing classes, keep): `.nimbus-title`,
  `.nimbus-heading`, `.nimbus-tag`, `.nimbus-control`,
  `.nimbus-quiet-button`. Title/tag are dark `#020617` on
  `#eaf3fb` / `#f5fafe` with a `#7dd3fc` border.
- Focus: `2px solid #38bdf8`, offset 2px, on buttons, links,
  inputs, and selects (`:focus-visible`). Keep.
- Motion: honour `prefers-reduced-motion: reduce` (already in
  `index.css`). No other animation unless it signals a state
  change, and then keep it under 200ms.

## 4. Layout — make the fleet, not the cards, the hero

Current baseline (from screenshots): Overview is six equal count
cards (Registered 4 / Online 1 / Stale 0 / Offline 3 / Revoked 0 /
Awaiting 0), then a "Needs attention" list, then a Fleet table.
Server detail is six equal metric cards (CPU / RAM / DISK /
HOST / CONNECTIVITY / RUNTIME). All cards look identical.

Direction:

- **Overview:** lead with Needs Attention, not with counts.
  Counts are a one-line strip, not six hero cards. The first thing
  an operator sees is: how many hosts need action, which ones,
  why, and the one next action per host. Fleet table follows,
  with heartbeat age as a first-class column, not hidden in a
  detail page.
- **Server detail:** lead with identity + trust, not with CPU%.
  Order: (1) hostname, Host ID (mono, copyable), environment,
  agent mode; (2) connectivity — last heartbeat, last telemetry,
  age in plain words ("46h ago"), status with text label;
  (3) resources — CPU / RAM / DISK only if fresh, otherwise
  clearly marked last-known (see §5); (4) Docker / runtime gates.
- **Applications:** lead with what is running and whether it can
  be changed. Deploy form stays at the top, but only online hosts
  are offered (already correct at baseline). Each managed app
  shows: container name (mono), template, host, live URL, last
  probe time + result, and — if lifecycle writes are blocked —
  the exact reason and how to unblock, not a bare warning line.
- **Activity:** keep the operation history newest-first, with
  operation ID (mono), type, status, timestamp, and failure
  reason in plain words. The `CONTAINER_EXISTS` message at
  baseline is the model: it names the container and tells the
  operator to use START/STOP/RESTART instead of recreating.
- **Settings:** keep Control Plane health as a readiness block
  (status, database, version, build, probe latency, last check).
  Build must not stay `unknown` (Fix P0-5).
- Vary card anatomy by content: a status card is not a metric
  card is not a gate card. Same border, same radius, same padding
  on everything is what makes the console look templated.
- No 3-card grids as a hero, no centred dual-CTA hero, no
  decorative cloud illustration that competes with data.
  `CloudMotif` (`frontend/src/components/CloudMotif.tsx`) is
  background only, low contrast, never behind a number.

## 5. Data honesty — hard rules (P0)

These are not style preferences. Violating one blocks delivery.

1. **Stale is a state, not a style.** If `last_heartbeat` /
   `last_telemetry` is older than the offline threshold, the host
   is Offline and its metrics are last-known. Show the age
   ("46h 0m ago · 2026-11-30 08:44:04 UTC"), grey the metric
   values, and label the card "Last known". Never render a stale
   CPU/RAM/DISK as if it were live.
2. **Stale vs Offline must agree.** At baseline Overview said
   STALE 0 while 3 hosts were OFFLINE with 46h-old heartbeats.
   Define both in code (in `useFleet.ts` / `format.ts`, one place)
   and show the definition in a tooltip or footnote. If a host is
   offline, it is not "Next action: Normal" — see Fix P0-2.
3. **Every probe shows its time, or it is UNVERIFIED.**
   "Last HTTP probe: Passed (probe time unavailable)" and
   "Failed (probe time unavailable)" are both UNVERIFIED.
   Show probe timestamp in UTC and WIB, or show UNVERIFIED.
   Never mark an unmeasured probe PASS.
4. **Every URL shown must be the URL that was actually probed.**
   At baseline both managed apps showed `http://127.0.0.1:53077/`.
   Show the per-deployment host port / probe URL, and make it
   distinct per app. If two apps share a display URL, that is a
   bug to fix, not a label to hide.
5. **No invented numbers.** No uptime %, no latency, no counts
   without a source and a timestamp. "Updated 2026-12-02 06:45:12
   UTC · polls every 30s" (baseline Overview) is the model:
   timestamp + cadence, both visible.
6. **Timestamps are UTC + WIB.** Header, last check, heartbeat,
   and probe times show UTC as stored and WIB in parentheses
   (UTC+7), or a single explicit label. The operator is in
   Asia/Jakarta; UTC-only timestamps caused the 06:45 / 13:45
   confusion at baseline.
7. **Status is never colour-only.** Every status dot/badge
   (`StatusBadge.tsx`, `StatePanels.tsx`) carries a text label:
   Online / Offline / Stale / Revoked / Awaiting, plus the reason
   ("No heartbeat within the offline threshold"). Red/green dots
   alone fail accessibility.

## 6. Components

Use the existing primitives in `frontend/src/ui/` and
`frontend/src/components/` — do not add a second design system.

- `MetricCard.tsx` / `Kpi.tsx`: value + unit + source + age.
  A metric without age is incomplete. Stale variant: muted,
  "Last known" label, no coloured bar implying liveness.
- `StatusBadge.tsx`: text label + dot + reason. Never dot alone.
- `Panel.tsx` / `Card.tsx`: one border, one radius per role.
  Status panels, metric panels, and gate panels differ in
  content and header, not just in title text.
- `Button.tsx`, `IconButton.tsx`, `ConfirmDialog.tsx`,
  `Dialog.tsx`: destructive actions (`Revoke host`, Docker
  enablement) keep their confirm + explicit-authorisation
  checkbox. Do not make a destructive action one click.
- `CopyField.tsx`: Host ID, operation ID, container name, and
  probe URL are copyable. Truncate with ellipsis in the middle
  for long IDs, never hide the copy control.
- `InlineAlert.tsx`, `Toast.tsx`: errors name the object and
  the next step. Copy the `CONTAINER_EXISTS` tone.
- `Tabs.tsx`: Overview / Monitoring / Deployments / Activity
  stay as tabs. Do not add a tab to fill space.
- `Skeleton.tsx`: use while polling, do not flash stale numbers
  as fresh during a poll.

## 7. Copy voice

- English UI, as at baseline. Short, verb-first, operator-plain.
- Say what happened, when, and what to do next. Example:
  "Host unreachable — nimbusops. No heartbeat within the offline
  threshold. Last heartbeat 46h ago (2026-11-30 08:44:04 UTC).
  Check the agent, then Re-enroll."
- No hype, no "AI-powered", no "seamless", no "supercharge",
  no emoji in UI copy or icons. No fake testimonials, logos,
  or customer counts.
- Destructive / gated copy stays explicit, as at baseline:
  "Owner explicitly authorized disposable Docker operations on
  nimbusops (43faba61-…)" — keep the host ID in the sentence.

## 8. Accessibility

- Contrast: dark ink on light surfaces (see §3). Small grey
  secondary text must still pass 4.5:1 — check with the
  antislop-human skill, do not eyeball it.
- Keyboard: every action reachable by Tab, focus ring visible
  (§3), dialogs trap focus and close with Esc.
- Status, charts, and bars always have a text equivalent.
- Reduced motion honoured (§3). Polling every 30s must not
  move layout or steal focus.

## 9. What NOT to do

- No purple gradients, no Inter-everywhere sameness without
  weight/mono contrast, no glass navbars, no centred dual-CTA
  heroes, no 3-card grids as the page hero, no emoji icons,
  no invented proof, no stock-photo hero.
- No new palette, no dark mode, no second sidebar, no new
  font, no decorative illustration in the data area.
- No changing a security gate to make a screenshot look
  cleaner: Docker enablement, deployment admission, and
  reconciliation keep their approval steps.
- No fixing a number by hiding it. If a probe time is
  unavailable, say UNVERIFIED; do not drop the probe row.

## 10. Fix list — prioritised

Work in P0 order. Do not start P2 visual polish while a P0
data-trust item is open. Each fix lists the files it touches,
the acceptance test, and the antislop audit it must pass.
Run `npm test` and `npm run build` in `frontend/` after each
P0/P1 fix; do not batch all fixes into one untested change.

### P0 — Data trust (blocks demo)

- **P0-1 — Stale metrics shown as live.**
  Files: `frontend/src/views/ServerDetail.tsx`,
  `frontend/src/views/HostDetail.tsx`,
  `frontend/src/components/MetricCard.tsx`,
  `frontend/src/ui/Kpi.tsx`, `frontend/src/lib/format.ts`,
  `frontend/src/hooks/useFleet.ts`.
  Fix: when heartbeat/telemetry age exceeds the offline
  threshold, render CPU/RAM/DISK as last-known: muted, labelled
  "Last known · <age> · <timestamp UTC>", bars greyed, no live
  colour. Same for the Fleet table values.
  Accept: open `nimbusops` detail (last heartbeat 2026-11-30
  08:44:04 UTC) — no metric looks live; age and timestamp are
  visible without scrolling; `ubuntuserver` (online) still
  looks live.
  Audit: antislop-ui + antislop-human, PASS/FAIL per item.

- **P0-2 — Contradictory status fields.**
  Files: `frontend/src/views/ServerDetail.tsx`,
  `frontend/src/hooks/useFleet.ts`, `frontend/src/lib/format.ts`.
  Fix: derive `STALE`, `OFFLINE`, `Next action` from one
  function and one threshold. An offline / not-reporting host
  never shows "Next action: Normal". Show the real next
  action, e.g. "Check agent" / "Re-enroll".
  Accept: Overview STALE/OFFLINE counts agree with the Fleet
  table and with each host detail; no host shows
  "Not reporting" + "Normal" together.

- **P0-3 — Probe results without a time are UNVERIFIED.**
  Files: `frontend/src/views/Applications.tsx`,
  `frontend/src/components/StatePanels.tsx` (if used),
  backend probe timestamp field (check `backend/app/` — if
  the backend does not store probe time, store it; do not
  fake it in the frontend).
  Fix: show probe timestamp (UTC + WIB) next to Passed/Failed,
  or show UNVERIFIED. Fix both managed apps at baseline
  (`nginx-demo` Failed, `whoami` Passed, both "probe time
  unavailable").
  Accept: no deployment shows Passed/Failed without a probe
  timestamp; an unmeasured probe reads UNVERIFIED.

- **P0-4 — Both managed apps show the same URL.**
  Files: `frontend/src/views/Applications.tsx`, backend
  deployment / probe URL source.
  Fix: show the per-deployment probe URL / host port
  (nginx vs whoami must differ). If the backend returns the
  same URL for both, fix the backend field, not the label.
  Accept: each app's link opens / probes its own container;
  the two URLs are visibly different.

- **P0-5 — Build is `unknown`, version is `v1.0.0-rc2 · unknown`.**
  Files: `frontend/src/views/Settings.tsx`,
  `frontend/src/components/AppShell.tsx`, build / version
  injection (`frontend/vite.config.ts`, backend health endpoint).
  Fix: inject real build (git short SHA + branch) at build
  time and show it in the header and in Settings. If it
  cannot be injected in a dev run, show "dev — unbuilt"
  explicitly, never a bare `unknown`.
  Accept: header and Settings show the same build SHA as
  `git rev-parse --short HEAD` in the running checkout.

- **P0-6 — "Deployment admission is unverified" with no remedy.**
  Files: `frontend/src/views/Applications.tsx`.
  Fix: under the warning, name the missing admission check,
  who must verify it, and the exact next step / link.
  Accept: an operator reading the warning knows what to
  inspect and what unblocks lifecycle writes; Start/Stop
  disabled state matches the warning.

### P1 — UX clarity

- **P1-1 — Needs Attention rows are identical.**
  Files: `frontend/src/views/Overview.tsx`.
  Fix: each row shows host, reason, last heartbeat age, and
  its own next action (e.g. Demo2: "VM saved — start the VM,
  then check heartbeat"; Azure nodes: "Agent not reporting
  since 30 Nov — check agent service"). Keep the Resolve link,
  make it go to the host detail, not to a generic page.
  Accept: the three rows at baseline are distinguishable
  without opening them.

- **P1-2 — Status is colour-only in the sidebar and Fleet table.**
  Files: `frontend/src/components/ServerList.tsx`,
  `frontend/src/components/StatusBadge.tsx`,
  `frontend/src/views/Overview.tsx`.
  Fix: dot + text label everywhere a status appears,
  including the sidebar list (`nimbusops`, `ubuntuserver`,
  `ubuntuserver-demo2`, `vm-david-az-01`).
  Accept: with colour removed (greyscale / screen reader),
  status is still readable.

- **P1-3 — Timestamps: UTC + WIB everywhere.**
  Files: `frontend/src/lib/format.ts`, all views that render
  a timestamp (Overview, ServerDetail, Applications,
  Activity, Settings).
  Fix: one `formatTimestamp` helper, used everywhere:
  `2026-12-02 06:45:12 UTC (13:45:12 WIB)`. Header clock,
  "Updated …", "Last check", heartbeat, probe, and Activity
  all use it.
  Accept: no bare UTC timestamp remains in the console.

- **P1-4 — Docker gate copy is a wall of text.**
  Files: `frontend/src/components/HostDocker.tsx`.
  Fix: split into: what is disabled, why, what enabling does
  and does not do ("does not install Docker or start the
  agent" — keep that sentence), and the authorisation
  checkbox as its own line. Keep the host ID in the
  checkbox label.
  Accept: an operator can scan the block in under 5 seconds
  and still see the gate.

- **P1-5 — Fleet table cuts off and repeats.**
  Files: `frontend/src/views/Overview.tsx`.
  Fix: heartbeat age is a column; CPU/RAM/DISK show
  "—" with "last known" when stale instead of a stale
  number; row is fully visible without horizontal scroll
  at 1280px.
  Accept: `vm-david-az-01` row is complete at 1280px.

### P2 — Visual differentiation (only after P0/P1)

- **P2-1 — Overview counts are not six hero cards.**
  Files: `frontend/src/views/Overview.tsx`, `frontend/src/ui/Kpi.tsx`.
  Fix: counts become a single strip ("4 registered · 1 online ·
  3 offline"), Needs Attention becomes the hero. Remove one
  level of identical card chrome.
  Accept: first viewport is Needs Attention + Fleet, not
  six equal cards.

- **P2-2 — Server detail hierarchy.**
  Files: `frontend/src/views/ServerDetail.tsx`,
  `frontend/src/components/MetricCard.tsx`.
  Fix: identity + connectivity first, resources second,
  Docker gate third. Vary panel headers by role; metric
  cards get a source/age footnote, status panels get a
  reason line.
  Accept: brand-swap test — with the NimbusOps logo removed,
  the page is still recognisable as a fleet console by its
  host identity, heartbeat age, and gate copy.

- **P2-3 — Activity: make the newest operation scannable.**
  Files: `frontend/src/views/Activity.tsx`.
  Fix: newest operation (`d3654f2f`, DEPLOY SUCCEEDED,
  2026-12-01 11:43:35 UTC) is visually distinguished from
  older rows; filter pills (ALL / QUEUED / RUNNING /
  SUCCEEDED / FAILED / UNKNOWN) show counts.
  Accept: an operator sees the latest outcome in under
  3 seconds.

- **P2-4 — Polish, do not redecorate.**
  Files: `frontend/src/index.css`, `frontend/tailwind.config.js`.
  Fix only what the antislop audit flags: contrast of small
  secondary text, spacing rhythm in tables, focus visibility.
  No new colours, fonts, or illustrations.
  Accept: `npm test` passes, antislop audit has no P0/HIGH
  tells, and no token in §3 changed value.

## 11. Verification (for the agent doing the fixes)

1. Start a new OpenCode session in the live worktree.
2. Load `@antislop` and `@antislop-ui` (and `@antislop-human`
   for P1-2 / §8). Read this `DESIGN.md` first.
3. Work P0-1 → P0-6 in order, one fix at a time.
4. After each fix: `npm test` and `npm run build` in
   `frontend/`; check the live console at `127.0.0.1:53076`
   in the operator's own browser (cloud browser login fails
   with "untrusted browser origin" — do not retry it there).
5. Re-run the antislop Delivery Gate audit on the changed
   views and record PASS/FAIL/N-A/UNVERIFIED per item with
   evidence (screenshot + timestamp), not from memory.
6. Do not commit. Leave the change uncommitted in the
   worktree for the operator to review, unless he asks
   for a commit.
7. Do not touch security gates to make a screenshot cleaner:
   no bypassing the Docker authorisation checkbox, deployment
   admission, reconciliation, or the runner hash pins.

## 12. Out of scope

- Zero-touch add-server, CA rotation, Docker install on the
  Azure nodes, and the expired proxy CA — separate work,
  tracked elsewhere. Do not bundle them into this UI fix.
- Dark mode, new fonts, new palette, marketing pages.
- Changing backend fleet logic except where a P0 fix
  requires a missing field (probe timestamp, build SHA).
  If a field is missing, add it in the backend and name
  the change in the fix note; do not fake it in the frontend.
