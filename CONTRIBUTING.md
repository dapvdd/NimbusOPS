# Contributing to NimbusOps

NimbusOps is an academic infrastructure project at Universitas Gadjah Mada. Keep changes focused, reviewable, and supported by evidence.

## Before you start

1. Read the [PRD digest](docs/PRD.md), [architecture](docs/ARCHITECTURE.md), and [roadmap](docs/ROADMAP.md).
2. Confirm the task scope and ownership with the project team. Record unresolved requirements rather than guessing.
3. Check `git status --short --branch` and preserve existing local work.
4. Create a focused branch from the agreed baseline. Use clear prefixes such as `feat/`, `fix/`, or `docs/`. Documentation entry point: [docs/README.md](docs/README.md).

## Change conventions

- Use **NimbusOps** as the product name; **NimbusOPS** is the repository name.
- Use UTF-8 Markdown, descriptive headings, and repository-relative links.
- Distinguish requirements, proposals, implementation, and verified results.
- Reference PRD requirements and acceptance criteria where relevant.
- Use conventional commits, such as `docs: clarify monitoring acceptance gate`.
- Avoid unrelated changes, speculative frameworks, and unnecessary dependencies.
- Preserve the system's security boundaries and existing operational gates.

## Validation

Review the intended changes before committing:

```bash
git diff --stat
git diff --check
```

The GitHub Actions workflow runs these checks on pull requests and pushes to `main`:

```bash
python -m pytest -q
cd frontend
npm ci
npm test
npm run build
```

For documentation-only changes, check Markdown structure and relative links; do not claim runtime validation. For application changes, run the relevant tests and report exact commands and results. Automated and mocked tests do not replace real-Docker, isolated-host, or multi-host acceptance gates. Follow the applicable [verification and release records](docs/README.md#verification-and-release).

## Review and delivery

Open a pull request with a concise summary, scope, validation evidence, and remaining questions. Keep published history intact; do not rewrite or force-push shared branches. Squash or rebase local topic branches only when agreed with the maintainers.

Production or live-host changes require separate authorization and an applicable runbook. Production DavidLab is not a default test target.

## Secrets and host safety

Never commit `.env` files, SSH private keys, Tailscale auth keys, cloud credentials, database contents, or unsanitized logs and screenshots. Inspect new files before committing; `.gitignore` alone does not prove that content is safe.

Runtime configuration is documented in [docs/ENV_REFERENCE.md](docs/ENV_REFERENCE.md); use the placeholder-only templates in `backend/.env.example` and `agent/.env.example` when configuring local environments. Never copy a working secret into an example. If a credential is discovered, do not quote it in an issue or commit; notify the owner privately and arrange revocation or rotation.

Use isolated Ubuntu VMs for live host testing. Do not expose the Docker TCP API or allow arbitrary shell commands.
