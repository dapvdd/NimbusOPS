# NimbusOps documentation index

Every file under `docs/` is listed here, grouped by how it should be read.
**Active guides** describe how to run and operate the current code.
**Historical reports** (acceptance, verification, audits) are evidence for a
specific branch/commit/date — they are kept deliberately and are not
current-status claims. Dated acceptance and rehearsal reports are historical records; use the latest release verdict for the current release decision.

Start with the [development guide](DEVELOPMENT.md) to run the stack, the
[architecture](ARCHITECTURE.md) to understand it, and the
[repository README](../README.md) for the project overview.


## Start here — active guides

Current how-to documentation. If a guide and a historical report disagree, the guide (and the code) wins.

- [NimbusOps Local Development Guide (Phases 1–2)](DEVELOPMENT.md) — `DEVELOPMENT.md`
- [NimbusOps Environment Variable Reference](ENV_REFERENCE.md) — `ENV_REFERENCE.md`
- [Operator Provisioning and Host Enrollment Guide](OPERATOR_PROVISIONING.md) — `OPERATOR_PROVISIONING.md`
- [Self-service Add Server — operator guide](SELF_SERVICE_ADD_SERVER.md) — `SELF_SERVICE_ADD_SERVER.md`
- [NimbusOps Troubleshooting Guide](TROUBLESHOOTING.md) — `TROUBLESHOOTING.md`
- [NimbusOps Backup, Restore, and Migration Guide](BACKUP_RESTORE.md) — `BACKUP_RESTORE.md`
- [NimbusOps CI](CI.md) — `CI.md`
- [Optional local end-to-end check (not a CI gate)](E2E.md) — `E2E.md`
- [NimbusOps Roadmap](ROADMAP.md) — `ROADMAP.md`

## Architecture and contracts

Implemented boundaries and wire contracts. Phase-scoped contracts describe that phase; ARCHITECTURE/API/SECURITY are the cross-phase references.

- [NimbusOps Architecture](ARCHITECTURE.md) — `ARCHITECTURE.md`
- [NimbusOps API — Phases 1–3B implemented](API.md) — `API.md`
- [NimbusOps Data Integrity Contract — Phase 1](DATA_CONTRACT.md) — `DATA_CONTRACT.md`
- [NimbusOps Security Model — Phases 1–3B](SECURITY.md) — `SECURITY.md`
- [Control-plane TLS trust](TLS_TRUST_CONTRACT.md) — `TLS_TRUST_CONTRACT.md`
- [Phase 3B Architecture — Secure Real-Host Enrollment](PHASE3B_ARCHITECTURE.md) — `PHASE3B_ARCHITECTURE.md`
- [Phase 3B API Contract — Secure Enrollment & Host Lifecycle](PHASE3B_API_CONTRACT.md) — `PHASE3B_API_CONTRACT.md`
- [Phase 3B Threat Model — Secure Real-Host Enrollment](PHASE3B_THREAT_MODEL.md) — `PHASE3B_THREAT_MODEL.md`
- [RC2 Architecture Decisions](RC2_ARCHITECTURE_DECISIONS.md) — `RC2_ARCHITECTURE_DECISIONS.md`
- [NimbusOPS Always-On Operator Harness — Design](design/NIMBUSOPS-ALWAYS-ON-OPERATOR-HARNESS-DESIGN.md) — `design/NIMBUSOPS-ALWAYS-ON-OPERATOR-HARNESS-DESIGN.md`
- [NimbusOPS Azure trust migration plan](design/NIMBUSOPS-AZURE-TRUST-MIGRATION-PLAN.md) — `design/NIMBUSOPS-AZURE-TRUST-MIGRATION-PLAN.md`

## Operations and runbooks

Operator procedures. Several are scoped to a specific candidate/demo and say so at the top — check the scope and authorization notes before running anything privileged.

- [NimbusOps Deployment Runbook](RELEASE_RUNBOOK.md) — `RELEASE_RUNBOOK.md`
- [Full MVP candidate — operator runbook](FULL_MVP_OPERATOR_RUNBOOK.md) — `FULL_MVP_OPERATOR_RUNBOOK.md`
- [Full MVP release-candidate status](FULL_MVP_RC_STATUS.md) — `FULL_MVP_RC_STATUS.md`
- [Emergency single-host demo — 2026-11-20](EMERGENCY_DEMO_RUNBOOK.md) — `EMERGENCY_DEMO_RUNBOOK.md`
- [P0 live rehearsal — operator-run prerequisites](P0_LIVE_REHEARSAL_RUNBOOK.md) — `P0_LIVE_REHEARSAL_RUNBOOK.md`
- [Current local P0 rehearsal — 2026-11-25](P0_REHEARSAL_CURRENT.md) — `P0_REHEARSAL_CURRENT.md`
- [Isolated classroom authentication preview](CLASSROOM_AUTH_PREVIEW.md) — `CLASSROOM_AUTH_PREVIEW.md`

## Demo and evidence

Recorded demonstrations and verdicts with their evidence. Dates and branches are stated inside each report.

- [Docker Live Deployment Demo — Readiness Report](DOCKER_DEMO_READINESS.md) — `DOCKER_DEMO_READINESS.md`
- [NimbusOps Phase 2 — Readiness Report (approval gate)](NIMBUSOPS_DEMO_READY.md) — `NIMBUSOPS_DEMO_READY.md`
- [NimbusOps Phase 2 — Live Demo Results (Stages C, D, E complete)](NIMBUSOPS_DEMO_RESULTS.md) — `NIMBUSOPS_DEMO_RESULTS.md`
- [RC2 Final Verdict](RC2_FINAL_VERDICT.md) — `RC2_FINAL_VERDICT.md`
- [NimbusOPS local synthetic demo — 2026-11-23](FULL_MVP_LOCAL_DEMO_2026-11-23.md) — `FULL_MVP_LOCAL_DEMO_2026-11-23.md`
- [Full MVP M3/M4: local Docker contract evidence](FULL_MVP_DOCKER_EVIDENCE.md) — `FULL_MVP_DOCKER_EVIDENCE.md`
- [Full MVP M2/M5 — monitoring and disposable recovery evidence](FULL_MVP_MONITORING_EVIDENCE.md) — `FULL_MVP_MONITORING_EVIDENCE.md`
- [Zero-touch registration smoke check — 2026-12-02](ZERO_TOUCH_SMOKE_2026-12-02.md) — `ZERO_TOUCH_SMOKE_2026-12-02.md`
- [screenshots/docker-demo/01-overview.png](screenshots/docker-demo/01-overview.png)
- [screenshots/docker-demo/02-applications.png](screenshots/docker-demo/02-applications.png)
- [screenshots/docker-demo/03-applications-davidlab.png](screenshots/docker-demo/03-applications-davidlab.png)
- [screenshots/docker-demo/04-activity.png](screenshots/docker-demo/04-activity.png)
- [screenshots/docker-demo/05-ui-port-conflict.png](screenshots/docker-demo/05-ui-port-conflict.png)
- [screenshots/docker-demo/05b-ui-running.png](screenshots/docker-demo/05b-ui-running.png)
- [screenshots/docker-demo/06-ui-stopped.png](screenshots/docker-demo/06-ui-stopped.png)
- [screenshots/docker-demo/07-ui-started.png](screenshots/docker-demo/07-ui-started.png)
- [screenshots/phase3a/01-servers.png](screenshots/phase3a/01-servers.png)
- [screenshots/phase3a/02-add-server.png](screenshots/phase3a/02-add-server.png)
- [screenshots/phase3a/03-simulated-host.png](screenshots/phase3a/03-simulated-host.png)
- [screenshots/phase3a/04-remove-confirm.png](screenshots/phase3a/04-remove-confirm.png)
- [screenshots/phase3a/05-overview.png](screenshots/phase3a/05-overview.png)

## Plans, specs, and ADRs

Product requirements, implementation plans, design specs, and architecture decision records. Plans describe intended work at the time of writing, not necessarily what shipped.

- [NimbusOps — PRD v1.1 Source Digest](PRD.md) — `PRD.md`
- [NIMBUSOPS](PRD-v2.0.md) — `PRD-v2.0.md`
- [Phase 3B Secure Enrollment — Implementation Plan](PHASE3B_IMPLEMENTATION_PLAN.md) — `PHASE3B_IMPLEMENTATION_PLAN.md`
- [Phase 3B Migration Plan — DB Schema, Backward Compatibility, Rollback](PHASE3B_MIGRATION_PLAN.md) — `PHASE3B_MIGRATION_PLAN.md`
- [Phase 3A — Multi-Host Dashboard & Safe Server Registry — Implementation Plan](superpowers/plans/2026-11-09-phase3a-multihost-dashboard.md) — `superpowers/plans/2026-11-09-phase3a-multihost-dashboard.md`
- [Phase 3B Acceptance → Phase 6 Release Readiness — Implementation Plan](superpowers/plans/2026-11-12-phase4-6-delivery.md) — `superpowers/plans/2026-11-12-phase4-6-delivery.md`
- [Classroom Authentication Implementation Plan](superpowers/plans/2026-11-16-classroom-auth.md) — `superpowers/plans/2026-11-16-classroom-auth.md`
- [Sprint 4B — Infrastructure Intelligence & Operations Implementation Plan](superpowers/plans/2026-11-16-sprint4b-infrastructure-intelligence.md) — `superpowers/plans/2026-11-16-sprint4b-infrastructure-intelligence.md`
- [NimbusOps UX Perfection Sprint 1 — Implementation Plan](superpowers/plans/2026-11-16-ux-perfection-sprint1.md) — `superpowers/plans/2026-11-16-ux-perfection-sprint1.md`
- [Sprint 5 Zero-Touch Provisioning Implementation Plan](superpowers/plans/2026-11-17-sprint5-implementation.md) — `superpowers/plans/2026-11-17-sprint5-implementation.md`
- [Dual-mode onboarding Implementation Plan](superpowers/plans/2026-11-20-dual-mode-onboarding.md) — `superpowers/plans/2026-11-20-dual-mode-onboarding.md`
- [Emergency single-host onboarding Implementation Plan](superpowers/plans/2026-11-20-emergency-onboarding.md) — `superpowers/plans/2026-11-20-emergency-onboarding.md`
- [Non-infrastructure acceptance ledger](superpowers/plans/2026-11-20-local-acceptance.md) — `superpowers/plans/2026-11-20-local-acceptance.md`
- [Onboarding Reliability Implementation Plan](superpowers/plans/2026-11-20-onboarding-reliability.md) — `superpowers/plans/2026-11-20-onboarding-reliability.md`
- [TLS Trust Contract Implementation Plan](superpowers/plans/2026-11-21-tls-trust-contract.md) — `superpowers/plans/2026-11-21-tls-trust-contract.md`
- [Dashboard Finalization Implementation Plan](superpowers/plans/2026-11-22-dashboard-finalization.md) — `superpowers/plans/2026-11-22-dashboard-finalization.md`
- [Dashboard Functional Audit Implementation Plan](superpowers/plans/2026-11-22-dashboard-functional-audit.md) — `superpowers/plans/2026-11-22-dashboard-functional-audit.md`
- [Full MVP RC Implementation Plan](superpowers/plans/2026-11-22-full-mvp-rc.md) — `superpowers/plans/2026-11-22-full-mvp-rc.md`
- [Candidate finalization implementation plan](superpowers/plans/2026-11-23-candidate-finalization.md) — `superpowers/plans/2026-11-23-candidate-finalization.md`
- [Pinned image / fresh-host RC execution ledger](superpowers/plans/2026-11-23-pinned-fresh-rc.md) — `superpowers/plans/2026-11-23-pinned-fresh-rc.md`
- [P0 administrative cancellation and activation](superpowers/plans/2026-11-25-p0-admin-cancellation.md) — `superpowers/plans/2026-11-25-p0-admin-cancellation.md`
- [P0 Install Recovery Implementation Plan](superpowers/plans/2026-11-25-p0-install-recovery.md) — `superpowers/plans/2026-11-25-p0-install-recovery.md`
- [Self-service P0 Implementation Plan](superpowers/plans/2026-11-25-self-service-p0.md) — `superpowers/plans/2026-11-25-self-service-p0.md`
- [NimbusOPS Always-On Operator Harness Implementation Plan](superpowers/plans/2026-11-28-nimbusops-always-on-operator-harness.md) — `superpowers/plans/2026-11-28-nimbusops-always-on-operator-harness.md`
- [Template catalog implementation plan](superpowers/plans/2026-11-30-template-catalog.md) — `superpowers/plans/2026-11-30-template-catalog.md`
- [Phase 3A — Multi-Host Dashboard & Safe Server Registry (Design)](superpowers/specs/2026-11-09-phase3a-multihost-dashboard-design.md) — `superpowers/specs/2026-11-09-phase3a-multihost-dashboard-design.md`
- [NimbusOps — UX Perfection Sprint 1 (Design)](superpowers/specs/2026-11-16-ux-perfection-sprint-1-design.md) — `superpowers/specs/2026-11-16-ux-perfection-sprint-1-design.md`
- [Sprint 5 design evidence and approval gate](superpowers/specs/2026-11-17-sprint5-design-evidence.md) — `superpowers/specs/2026-11-17-sprint5-design-evidence.md`
- [NimbusOps v1.2 Sprint 5 — full provisioning design](superpowers/specs/2026-11-17-sprint5-full-design.md) — `superpowers/specs/2026-11-17-sprint5-full-design.md`
- [superpowers/specs/2026-11-17-sprint5-openapi.json](superpowers/specs/2026-11-17-sprint5-openapi.json)
- [Explicit TLS trust contract](superpowers/specs/2026-11-21-tls-trust-contract-design.md) — `superpowers/specs/2026-11-21-tls-trust-contract-design.md`
- [Design — "Nimbus Sky & Cloud" light theme (2026-11-30)](superpowers/specs/2026-11-30-nimbus-sky-cloud-theme-design.md) — `superpowers/specs/2026-11-30-nimbus-sky-cloud-theme-design.md`
- [Design: production-style deployment template catalog](superpowers/specs/2026-11-30-template-catalog-design.md) — `superpowers/specs/2026-11-30-template-catalog-design.md`
- [ADR-5.1 — Windows persistence: pinned WinSW 2.x service wrapper](superpowers/specs/adr/ADR-5.1-windows-persistence-winsw.md) — `superpowers/specs/adr/ADR-5.1-windows-persistence-winsw.md`
- [ADR-5.2 — Windows local manager transport and authentication contract](superpowers/specs/adr/ADR-5.2-windows-manager-transport.md) — `superpowers/specs/adr/ADR-5.2-windows-manager-transport.md`
- [ADR-5.3 — GENERIC_LINUX: SSH transport and least-privilege installation contract](superpowers/specs/adr/ADR-5.3-generic-linux-ssh-contract.md) — `superpowers/specs/adr/ADR-5.3-generic-linux-ssh-contract.md`
- [ADR-5.4 — AZURE_VM: Managed Run Command, identity bootstrap, credential delivery and RBAC](superpowers/specs/adr/ADR-5.4-azure-runcommand-identity-rbac.md) — `superpowers/specs/adr/ADR-5.4-azure-runcommand-identity-rbac.md`
- [ADR-5.5 — Supported OS and artifact compatibility matrix](superpowers/specs/adr/ADR-5.5-os-artifact-matrix.md) — `superpowers/specs/adr/ADR-5.5-os-artifact-matrix.md`
- [ADR-5.6 — Disposable test targets and test authorization policy](superpowers/specs/adr/ADR-5.6-test-targets-and-authorization.md) — `superpowers/specs/adr/ADR-5.6-test-targets-and-authorization.md`
- [ADR-5.7 — Disposition of design decisions 699883e and 49029a9](superpowers/specs/adr/ADR-5.7-candidate-commit-disposition.md) — `superpowers/specs/adr/ADR-5.7-candidate-commit-disposition.md`

## Verification and release

Current release decision and gate evidence. These records are authoritative for release status.

- [RC2 final verdict](RC2_FINAL_VERDICT.md) — authoritative current release decision: **NOT GO**.
- [RC2 release readiness](RC2_RELEASE_READINESS.md) — release gates and evidence.
- [RC2 Docker runtime acceptance](RC2_DOCKER_RUNTIME_ACCEPTANCE.md) — live Docker gate.
- [RC2 multi-host soak report](RC2_MULTIHOST_SOAK_REPORT.md) — multi-host reliability evidence.
- [Soak and incident checklist](SOAK_AND_INCIDENT_CHECKLIST.md) — outstanding soak/incident-closure gates.
- [Phase 1 verification](PHASE1_VERIFICATION.md) — host monitoring checks and limitations.
- [Phase 2 verification](PHASE2_VERIFICATION.md) — deployment workflow and Docker test evidence.
- [Phase 3A verification](PHASE3A_VERIFICATION.md) — phase 3A implementation evidence.
- [Phase 3B verification](PHASE3B_VERIFICATION.md) — secure enrollment and operator authorization evidence.
- [Dashboard readiness audit](DASHBOARD_READINESS_AUDIT.md) — frontend implementation audit.

## Historical acceptance archive

Phase/RC acceptance, verification, audit, and reconciliation reports, kept as evidence. They record what was true for a specific branch/commit/date and are not current-status claims. Listed explicitly so every file stays reachable.

- [NimbusOps dashboard functional readiness — 2026-11-22](DASHBOARD_READINESS_AUDIT.md) — `DASHBOARD_READINESS_AUDIT.md`
- [NIMBUSOPS × DAVIDLAB — READ-ONLY DEPLOYMENT READINESS AUDIT](DAVIDLAB_DEPLOYMENT_READINESS.md) — `DAVIDLAB_DEPLOYMENT_READINESS.md`
- [Frontend advisory disposition — 2026-11-20](DUAL_MODE_DEPENDENCY_ASSESSMENT.md) — `DUAL_MODE_DEPENDENCY_ASSESSMENT.md`
- [Dual-mode partial acceptance — 2026-11-20](DUAL_MODE_PARTIAL_ACCEPTANCE.md) — `DUAL_MODE_PARTIAL_ACCEPTANCE.md`
- [Real-VM acceptance — blocked at HTTPS prerequisite](DUAL_MODE_REAL_VM_ACCEPTANCE.md) — `DUAL_MODE_REAL_VM_ACCEPTANCE.md`
- [Onboarding reliability sprint — local verification](DUAL_MODE_RELIABILITY_ACCEPTANCE.md) — `DUAL_MODE_RELIABILITY_ACCEPTANCE.md`
- [Independent local acceptance review — 2026-11-20](DUAL_MODE_REVIEW_FINDINGS.md) — `DUAL_MODE_REVIEW_FINDINGS.md`
- [Katrina dual-mode Add Server — upgrade readiness](DUAL_MODE_UPGRADE_READINESS.md) — `DUAL_MODE_UPGRADE_READINESS.md`
- [Local recovery of an admitted installation failure](FULL_MVP_ADMITTED_RECONCILIATION_LOCAL.md) — `FULL_MVP_ADMITTED_RECONCILIATION_LOCAL.md`
- [Candidate finalization and fresh guest preparation — 2026-11-23](FULL_MVP_CANDIDATE_PREPARATION_2026-11-23.md) — `FULL_MVP_CANDIDATE_PREPARATION_2026-11-23.md`
- [Bounded local diagnostic — 2026-11-24](FULL_MVP_DIAGNOSTIC_30M_2026-11-24.md) — `FULL_MVP_DIAGNOSTIC_30M_2026-11-24.md`
- [Local replacement freeze security evidence — 2026-11-25](FULL_MVP_FREEZE_SECURITY_2026-11-25.md) — `FULL_MVP_FREEZE_SECURITY_2026-11-25.md`
- [Fresh local acceptance — approved 86f642e](FULL_MVP_FRESH_RC_ACCEPTANCE_2026-11-23.md) — `FULL_MVP_FRESH_RC_ACCEPTANCE_2026-11-23.md`
- [Fresh RC preparation and consolidated authorization — 2026-11-23](FULL_MVP_FRESH_RC_AUTHORIZATION_2026-11-23.md) — `FULL_MVP_FRESH_RC_AUTHORIZATION_2026-11-23.md`
- [Second authorized local acceptance — 86f642e](FULL_MVP_FRESH_RC_SECOND_ACCEPTANCE_2026-11-23.md) — `FULL_MVP_FRESH_RC_SECOND_ACCEPTANCE_2026-11-23.md`
- [Isolated fresh acceptance — approval request](FULL_MVP_ISOLATED_ACCEPTANCE_APPROVAL_2026-11-23.md) — `FULL_MVP_ISOLATED_ACCEPTANCE_APPROVAL_2026-11-23.md`
- [Isolated boot/clock follow-up — 2026-11-24](FULL_MVP_ISOLATED_FOLLOWUP_2026-11-24.md) — `FULL_MVP_ISOLATED_FOLLOWUP_2026-11-24.md`
- [Isolated identity addendum — preparation/cleanup continuation](FULL_MVP_ISOLATED_IDENTITY_ADDENDUM_2026-11-24.md) — `FULL_MVP_ISOLATED_IDENTITY_ADDENDUM_2026-11-24.md`
- [Isolated acceptance preparation — partial, blocked before preflight](FULL_MVP_ISOLATED_PREP_2026-11-23.md) — `FULL_MVP_ISOLATED_PREP_2026-11-23.md`
- [Isolated local session — 2026-11-24](FULL_MVP_ISOLATED_SESSION_2026-11-24.md) — `FULL_MVP_ISOLATED_SESSION_2026-11-24.md`
- [Full MVP VM acceptance — 2026-11-23](FULL_MVP_VM_ACCEPTANCE_2026-11-23.md) — `FULL_MVP_VM_ACCEPTANCE_2026-11-23.md`
- [FULL_MVP_VM_CONTINUATION_EVIDENCE_2026-11-23.json](FULL_MVP_VM_CONTINUATION_EVIDENCE_2026-11-23.json)
- [Full MVP M1 — zero-touch evidence findings](FULL_MVP_ZERO_TOUCH_FINDINGS.md) — `FULL_MVP_ZERO_TOUCH_FINDINGS.md`
- [NimbusOps v1.0.0 Release Candidate](NIMBUSOPS_V1_RELEASE_CANDIDATE.md) — `NIMBUSOPS_V1_RELEASE_CANDIDATE.md`
- [Phase 1 Verification Record — Single-Host Monitoring](PHASE1_VERIFICATION.md) — `PHASE1_VERIFICATION.md`
- [Phase 2 Verification Report — Docker Deployment MVP](PHASE2_VERIFICATION.md) — `PHASE2_VERIFICATION.md`
- [Phase 3A architecture notes](PHASE3A_NOTES.md) — `PHASE3A_NOTES.md`
- [Phase 3A visual and independent review](PHASE3A_REVIEW.md) — `PHASE3A_REVIEW.md`
- [Phase 3A verification report](PHASE3A_VERIFICATION.md) — `PHASE3A_VERIFICATION.md`
- [Phase 3B — Final Acceptance](PHASE3B_FINAL_ACCEPTANCE.md) — `PHASE3B_FINAL_ACCEPTANCE.md`
- [Phase 3B Release Review — Security & Release Readiness](PHASE3B_RELEASE_REVIEW.md) — `PHASE3B_RELEASE_REVIEW.md`
- [Phase 3B Verification — Secure Real-Host Enrollment](PHASE3B_VERIFICATION.md) — `PHASE3B_VERIFICATION.md`
- [Phase 4 — Multi-Host Management Acceptance](PHASE4_ACCEPTANCE.md) — `PHASE4_ACCEPTANCE.md`
- [Phase 5 — Infrastructure Orchestration Acceptance](PHASE5_ACCEPTANCE.md) — `PHASE5_ACCEPTANCE.md`
- [NimbusOps Phase 6 — Release Readiness](PHASE6_RELEASE_READINESS.md) — `PHASE6_RELEASE_READINESS.md`
- [NimbusOps Phase 6 — Security Review](PHASE6_SECURITY_REVIEW.md) — `PHASE6_SECURITY_REVIEW.md`
- [RC2 Defect Closure Matrix](RC2_DEFECT_CLOSURE_MATRIX.md) — `RC2_DEFECT_CLOSURE_MATRIX.md`
- [RC2 Docker Runtime Acceptance](RC2_DOCKER_RUNTIME_ACCEPTANCE.md) — `RC2_DOCKER_RUNTIME_ACCEPTANCE.md`
- [RC2 Multi-Host Soak Report](RC2_MULTIHOST_SOAK_REPORT.md) — `RC2_MULTIHOST_SOAK_REPORT.md`
- [RC2 Release Readiness](RC2_RELEASE_READINESS.md) — `RC2_RELEASE_READINESS.md`
- [RC2 Security Acceptance](RC2_SECURITY_ACCEPTANCE.md) — `RC2_SECURITY_ACCEPTANCE.md`
- [Session 2 QA reconciliation — partial review candidate](SESSION2_QA_RECONCILIATION.md) — `SESSION2_QA_RECONCILIATION.md`
- [Sprint 1 — UX Perfection Acceptance](SPRINT1_UX_ACCEPTANCE.md) — `SPRINT1_UX_ACCEPTANCE.md`
- [NimbusOps Phase 1 & 2 — Stage A: DavidLab Discovery & Safety Assessment](STAGE_A_DAVIDLAB_AUDIT.md) — `STAGE_A_DAVIDLAB_AUDIT.md`
- [Stage B Verification Report — Real Docker Validation on david-lab](STAGE_B_VERIFICATION.md) — `STAGE_B_VERIFICATION.md`

## Screenshots

Demo and phase screenshots live under `screenshots/docker-demo/` and
`screenshots/phase3a/` and are listed individually in
[Demo and evidence](#demo-and-evidence) above.