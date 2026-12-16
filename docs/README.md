# Documentation

This index points to the current guides and the evidence used to assess NimbusOps. Dated acceptance and rehearsal reports are historical records; use the latest release verdict for the current release decision.

## Start here

- [Local development](DEVELOPMENT.md) — set up the control plane, dashboard, and host agent.
- [Contributing](../CONTRIBUTING.md) — scope, review, validation, and repository conventions.
- [Environment reference](ENV_REFERENCE.md) — configuration variables and defaults.
- [Troubleshooting](TROUBLESHOOTING.md) — common local development and operations issues.
- [CI](CI.md) — automated checks and workflow behavior.

## Product and design

- [PRD source digest](PRD.md) — summary and status of the supplied draft requirements.
- [Roadmap](ROADMAP.md) — phase scope and acceptance gates.
- [Architecture](ARCHITECTURE.md) — implemented components, trust boundaries, and future decisions.
- [Alembic migration plan](ALEMBIC_MIGRATION_PLAN.md) — proposal for moving from the hand-written migrator to Alembic; owner decisions required before execution.
- [API contract](API.md) — implemented endpoints and operation states.
- [Data contract](DATA_CONTRACT.md) — units, freshness thresholds, timestamps, and retention.
- [Security model](SECURITY.md) — enrollment, operator authentication, and Docker execution boundaries.
- [TLS trust contract](TLS_TRUST_CONTRACT.md) — private CA configuration and certificate verification.
- [Design direction](../DESIGN.md) — visual system and UI/UX constraints.
- [Console redesign prototypes](design/nimbusops-console-ui-redesign/) — static HTML design references; sample data is illustrative.

## Operations

- [Operator provisioning](OPERATOR_PROVISIONING.md) — host enrollment and provisioning flows.
- [Self-service Add Server](SELF_SERVICE_ADD_SERVER.md) — onboarding existing Ubuntu hosts through the dashboard.
- [Full MVP operator runbook](FULL_MVP_OPERATOR_RUNBOOK.md) — operational procedures and recovery guidance.
- [Release runbook](RELEASE_RUNBOOK.md) — release preparation and acceptance steps.
- [Backup and restore](BACKUP_RESTORE.md) — database backup and recovery.
- [End-to-end verification](E2E.md) — local end-to-end workflow checks.

## Verification and release

- [RC2 final verdict](RC2_FINAL_VERDICT.md) — authoritative current release decision: **NOT GO**.
- [RC2 release readiness](RC2_RELEASE_READINESS.md) — release gates and evidence.
- [RC2 Docker runtime acceptance](RC2_DOCKER_RUNTIME_ACCEPTANCE.md) — live Docker gate.
- [RC2 multi-host soak report](RC2_MULTIHOST_SOAK_REPORT.md) — multi-host reliability evidence.
- [Soak and incident checklist](SOAK_AND_INCIDENT_CHECKLIST.md) — open gates referenced by the RC2 verdict.

## Historical records

Dated phase, acceptance, rehearsal, and earlier release-candidate reports
(`PHASE*`, `FULL_MVP_*`, `DUAL_MODE_*`, `RC1_*`, demo and stage reports) are
archived under [`archive/`](archive/README.md). They are retained for
traceability, preserve approvals and execution evidence, and do not supersede
the [RC2 final verdict](RC2_FINAL_VERDICT.md) or the current guides above.
