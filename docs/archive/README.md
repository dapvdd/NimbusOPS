# Documentation archive

Historical reports that no longer describe the current system or the current
release decision. They are kept for traceability — approvals, acceptance
evidence, rehearsal records, and the reasoning behind past gates — and were
moved here so the current guides in [`../README.md`](../README.md) stay easy
to find.

## What is here

- Phase reports: `PHASE1_*`–`PHASE6_*` verification, acceptance, review, and
  release-readiness records (the Phase 3B design documents that code still
  references — API contract, architecture, implementation and migration
  plans, threat model — remain in `docs/`).
- Full-MVP candidate records: `FULL_MVP_*` dated acceptance, isolation,
  diagnostic, and status reports from November 2026 (the operator runbook
  remains in `docs/` because the index still lists it under Operations).
- Dual-mode onboarding acceptance: `DUAL_MODE_*`.
- Earlier release candidate: `RC1_*` verdict, reliability, security, and
  validation reports, superseded by the RC2 records in `docs/`.
- Demo, stage, sprint, and rehearsal records: `NIMBUSOPS_DEMO_*`,
  `STAGE_*`, `SPRINT1_*`, `SESSION2_*`, `P0_*`, `EMERGENCY_DEMO_RUNBOOK.md`,
  `CLASSROOM_AUTH_PREVIEW.md`, `DASHBOARD_READINESS_AUDIT.md`, and
  `ZERO_TOUCH_SMOKE_2026-12-02.md`.

Dated implementation plans and specs remain under
[`../superpowers/`](../superpowers/), and design prototypes under
[`../design/`](../design/).

## Current documents

Start from the [documentation index](../README.md). The current release
decision is the [RC2 final verdict](../RC2_FINAL_VERDICT.md); archived
verdicts and statuses do not supersede it.

## Content

File contents were not rewritten when they were archived. The only edits
were relative-path references that had to change because of the move
(for example `../scripts/...` becoming `../../scripts/...`, and pointers
to archived files gaining the `archive/` prefix). Mentions of original
paths inside historical records and dated plans describe where files lived
at the time and were left as written. Use `git log --follow` on any file
here to see its history across the move.
