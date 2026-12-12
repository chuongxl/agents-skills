---
# ──────────────────────────────────────────────────────────────
# repository.md — Security Scan Configuration
# Used by: .github/skills/job-security-scan
# Edit this file to configure the skill for your team & repos.
# ──────────────────────────────────────────────────────────────

team: your-team
org: your-org
monorepo-root: "."        # relative to workspace root; "." means repos are subdirs here
ci-runner: your-runner  # GitHub Actions runner label

# Languages, lockfiles and Semgrep rulesets are detected automatically per repo
# (see ecosystems/*.json). The old `package-manager:` and `stack:` fields are
# deprecated: they still work but print a warning. Remove them.

# CI branches — security scan triggers on push to these
ci-branches:
  - develop
  - main
  - staging
  - test

# Repos to scan. Fields:
#   name           — directory name (also used as display name)
#   active         — true = include in scan; false = skip (not yet designed)
#   has-dockerfile — true = run Hadolint on Dockerfile
#   semgrep-extra  — additional Semgrep rulesets beyond the detected languages (optional)
#   dast           — optional local Docker target for OWASP ZAP; requires JOB_SECURITY_SCAN_DAST=1
repos:
  - name: your-backend
    active: true
    has-dockerfile: false
    semgrep-extra: []
    # dast:
    #   compose-file: docker-compose.dast.yml
    #   service: app
    #   port: 3000
    #   health-path: /health
    #   openapi: openapi.yaml
    #   timeout-minutes: 10
    #   exclude-paths:
    #     - /logout
    #     - /admin/reset

  - name: your-frontend
    active: true
    has-dockerfile: true
    semgrep-extra: []

  - name: your-configuration
    active: true
    has-dockerfile: false
    semgrep-extra: []

# Files allowlisted from secret scanning (relative glob patterns)
secret-allowlist-paths:
  - "**/.env.example"
  - "**/.env.sample"
  - "**/cypress.env.json"

# CVE severity threshold — findings below this are reported but don't fail the build
# Options: CRITICAL | HIGH | MEDIUM | LOW
fail-on-severity: HIGH

# Reports: every run writes security-run-<datetime>/ (Markdown + JSON + HTML + raw output)
# in the folder run-scan.sh is run from. Nothing to configure.
# Caches (vendor advisories, indicator refresh) default to ~/.cache/job-security-scan.
# Uncomment to keep them elsewhere, e.g. a folder your CI saves between runs:
# cache-dir: ".scan-cache"
---

# Security Scan — Repository Configuration

This file is the **single source of truth** for the `job-security-scan` skill.
Update it when repos are added, renamed, or go out of scope.

## How to add a new repo

1. Add a new entry under `repos:` in the frontmatter above.
2. Set `active: true` to include it in scans immediately.
3. Set `has-dockerfile: true` if the repo ships a container image.

## How to skip a repo temporarily

Set `active: false`. The repo will appear in scan reports as `⏭️ skipped`.

## How to add custom Semgrep rules

Add rule IDs to `semgrep-extra` for that repo. For example:
```yaml
semgrep-extra:
  - p/sql-injection
  - p/jwt
```

## Languages and Semgrep rulesets

Each repo is inspected for manifests and lockfiles; the languages found decide the
Semgrep rulesets and which lockfiles OSV-Scanner reads. Run
`python3 -I scripts/detect-ecosystems.py <repo-dir>` to see what is detected, and see
`references/ecosystems.md` to add a language.

All repos additionally get: `p/owasp-top-ten`, `p/secrets`

The deprecated `stack:` field, if still present, adds its rulesets
(typescript, nodejs, nestjs, nextjs) on top of the detected ones.

## How to configure local DAST

Add `dast:` under a repo, then set `JOB_SECURITY_SCAN_DAST=1` when you intend to run its code. Docker is
required. Compose targets require Docker Compose 2.24.4 or newer.

`compose-file` and `openapi` are repo-relative paths and cannot escape the repo. `service` is required with
Compose. Without `compose-file`, the scanner builds the root `Dockerfile`. `port` is the container port.
`health-path` defaults to `/`; `timeout-minutes` defaults to 5 for passive scans and 20 for active scans.

The `standard` profile runs a passive ZAP baseline scan. `deep` sends active attack payloads and may change
local application data. Use disposable fixtures. `quick --scanner all` skips DAST, while an explicit
`--scanner dast` still runs.

The target gets no host ports, other runtime networks, or egress. Docker image builds use normal build
networking. The runner cleans up containers, Compose volumes, and its internal network on exit. Supply optional
header auth only through `JOB_SECURITY_SCAN_DAST_AUTH_HEADER` and `JOB_SECURITY_SCAN_DAST_AUTH_VALUE`; never
put it in this file. The value is redacted from saved logs and reports.

Remote targets, form login, the ZAP Automation Framework, and Nuclei are not supported. Any missing opt-in,
Docker/Compose problem, rejected config, readiness failure, interruption, or scanner error is reported as
"NOT scanned", not clean.
