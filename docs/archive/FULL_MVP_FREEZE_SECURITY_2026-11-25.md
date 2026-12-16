# Local replacement freeze security evidence — 2026-11-25

Evaluated source: `ed59e03ace191db7ba2bcf169a8552c36017ca24`.
Outcome: **dependency security gate FAILED; replacement NOT FROZEN**.
No dependency upgrades or new risk waivers were authorized by this record.
These are registry findings against resolved/pinned versions, not demonstrated
exploitation of NimbusOPS. No network service or historical state was tested.

## Commands and observed results

1. `npm run build` (frontend): exit 0, tsc -b and vite build passed.
2. `npm audit --json` (frontend): exit 1, 8 affected packages:
   @vitest/mocker, esbuild, react-router, react-router-dom, tinypool, vite,
   vite-node, vitest. Existing RC2_SECURITY_ACCEPTANCE.md records the toolchain
   and runtime-router residual; no forced major upgrades were attempted.
3. `python -m pip_audit -r backend/requirements.txt -r agent/requirements.txt --format json --output C:/Users/user/AppData/Local/Temp/opencode/freeze-ed59e03-pip-audit.json`
   using pip-audit 2.10.1: exit 1, 28 records in 3 packages. Duplicate IDs appear
   in the registry response; there are 14 distinct package/advisory pairs.
4. Actual wheel METADATA Name/Version entries were read from the pinned tarball
   without extraction/installation and written to
   `C:/Users/user/AppData/Local/Temp/opencode/freeze-ed59e03-wheel-requirements.txt`.
   `python -m pip_audit -r C:/Users/user/AppData/Local/Temp/opencode/freeze-ed59e03-wheel-requirements.txt --no-deps --disable-pip --format json --output C:/Users/user/AppData/Local/Temp/opencode/freeze-ed59e03-wheel-audit.json`
   returned exit 1, 6 records in 3 packages (4 distinct package/advisory pairs).
   This audits all nine shipped wheels, not the Windows environment. The tool
   warned that hash-locked input is preferred; wheel hashes were independently
   checked against the packaged hash-locked requirements file.
5. `python -m pytest backend/tests/test_tls_release.py backend/tests/test_rebuild_release.py -q`:
   exit 0, 2 passed, 1 Starlette/AnyIO deprecation warning.

## Requirements findings (deduplicated)

| Package | Advisory IDs | Reported fixed versions |
| --- | --- | --- |
| python-multipart 0.0.20 | PYSEC-2026-1852, -3038, -3039, -3040, -3036, -3037 | 0.0.22, 0.0.26, 0.0.27, 0.0.31, 0.0.30, 0.0.30 respectively |
| pytest 8.4.2 | PYSEC-2026-1845 / CVE-2025-71176 | 9.0.3 |
| starlette 0.46.2 (resolved transitively) | PYSEC-2026-1941, -1942, -161, -2281, -2280, -249, -248 | 0.47.2, 0.49.1, 1.0.1, 1.1.0, 1.1.0, 1.3.1, 1.3.0 respectively |

The requirements audit resolves dependencies afresh; it is not a claim that every
installed backend environment uses this exact transitive version. The absence of
a complete hash-locked backend dependency closure remains a reproducibility limit.
Reported fixes are advisory data, not a tested compatible upgrade recommendation.

## Actual artifact wheel findings (deduplicated)

| Shipped package | Advisory / alias | Reported fix |
| --- | --- | --- |
| anyio 4.8.0 | PYSEC-2026-4025 / GHSA-82r6-8w77-94w6 / CVE-2026-63374 | 4.14.2 |
| anyio 4.8.0 | PYSEC-2026-4024 / GHSA-5p39-cfhj-2xmp / CVE-2026-64847 | 4.14.2 |
| certifi 2026.1.4 | PYSEC-2026-4320 / GHSA-6q48-6c7w-9gw2 | 2026.10.18 |
| idna 3.10 | PYSEC-2026-215 / GHSA-65pc-fj4g-8rjx / CVE-2026-45409 | 3.15 |

Other audited shipped wheels: h11 0.16.0, httpcore 1.0.9, httpx 0.28.1,
psutil 6.1.1, sniffio 1.3.1, typing_extensions 4.12.2.
The actual vulnerable dependency versions are established; reachability/severity
for this deployment has not been established. Previously accepted npm residuals
do not constitute acceptance of these newly recorded Python/wheel findings.
The freeze gate fails pending remediation or explicit evidence-based disposition,
not because every advisory has been proven exploitable.

## Provenance checks and raw evidence

Artifact SHA256:
`4d9e74a16b5b86d813939daf1a9859806dc2d2d9d53a5ba99c255495d0a5460e`.
Archive bytes were compared with `git show ed59e03ace191db7ba2bcf169a8552c36017ca24:frontend/public/releases/nimbusops-agent-1.0.0rc2-fullmvp3-ubuntu24.04-amd64.tar.gz`.
Both pins contain the exact filename/hash. Each shipped agent Python file and
install.sh/prepare-ca.py equals its candidate Git source after LF normalization
(11 files). Every packaged wheel equals its requirements.lock SHA256 (9 wheels).
No rebuild was required or performed. Source equality is not a wheel vulnerability
waiver or proof of Ubuntu runtime behavior.

Raw JSON retained at `C:/Users/user/AppData/Local/Temp/opencode/`:

| File | SHA256 |
| --- | --- |
| freeze-ed59e03-pip-audit.json | 0b8b8d7b8c7435204da297fb6e63120328a86db0aaed5a98ab96d7a602cadb1c |
| freeze-ed59e03-wheel-audit.json | 72b07fcc4e9c6161809177a51b450a54693de8535c32303f0f973cb9490c9fea |
| freeze-ed59e03-provenance.json | 5ed4d3d02b09556d14b92790dbf15675540b17d0da850a7925b03eebe8198357 |

Build output: OpenCode shell job sh_210660fa5001Zb2CPHUgOAC1N1.
npm JSON output: OpenCode shell job sh_210662677001H2oD1n0L13FyHw.
Registry data is time-dependent; reruns may differ. The committed summary and
raw-file hashes identify this batch's evidence without modifying historical ledgers.

## Batch checklist / decisions

- [x] Confirm approved SHA and clean initial worktree.
- [x] Reuse exact-SHA regression and independent review as authorized.
- [x] Run production build and dependency security checks.
- [x] Verify actual artifact bytes, Git source mapping, pins and wheel lock hashes.
- [x] Record failed gate; do not promote or declare a replacement frozen SHA.
- Ruling: do not rebuild a byte-matching artifact solely to change candidate labels;
  no runbook requirement mandates this, and it cannot fix vulnerable dependencies.
- Ruling: do not silently accept Python/wheel advisories or upgrade outside the
  reconciliation scope; stop the freeze at its failed dependency security gate.
- No VM search, historical mutation, live acceptance, push, merge or deployment.
