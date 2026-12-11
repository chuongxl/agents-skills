# CI Workflow — job-security-scan

This workflow reads team/repo config from `repository.md` at the skill root.
**No hardcoded repo names or team values** — update `repository.md` to change scope.

Copy this file to each service repo as `.github/workflows/job-security-scan.yaml`.

> **Supply-chain safety.** Every action below is pinned to a full commit SHA (the tag is in the comment), and
> every checkout drops its token (`persist-credentials: false`). Never replace a SHA with a tag or a branch:
> in March 2026 the `aquasecurity/trivy-action` tags `0.0.1`–`0.34.2` were force-pushed to malicious code
> (GHSA-69fq-xp46-6x23) and stole CI secrets. This template uses the safe `0.35.0` commit with the Trivy
> v0.69.3 binary. When you bump an action, resolve the new tag to its commit SHA yourself
> (`git ls-remote --tags https://github.com/OWNER/REPO`) and check its advisories first.

> **Trust model (self-hosted runners).** A pull request can edit any file it contains, so a job that runs
> `parse-config.py`/`detect-ecosystems.py` or reads `repository.md`, `.trivyignore`, `gitleaks.toml` or
> `hadolint.yaml` from the PR checkout lets the PR run code on the runner and weaken the scan that judges it.
> Every job below therefore checks out the skill from the **base commit** into `.trusted/` and uses that copy
> for scripts and configuration; the PR tree is only ever scanned as data. Fork pull requests are skipped
> (`if:` guard): never run untrusted fork code on a self-hosted runner. Needs the skill committed on the base
> branch - a PR that adds the skill for the first time is scanned from the next run.

---

```yaml
name: Security Scan

on:
  pull_request:
  push:
    branches:
      # Branches come from repository.md > ci-branches
      # Update repository.md — not this file — to change trigger branches
      - develop
      - main
      - staging
      - test
  schedule:
    - cron: '0 1 * * 1'  # Weekly Monday 01:00 — catch new CVEs on unchanged code

  workflow_dispatch:

permissions:
  contents: read          # jobs that upload SARIF add security-events: write for themselves

env:
  # Run from the trusted (base-commit) copy, never from the tree under scan.
  SKILL_DIR: .trusted/.github/skills/job-security-scan
  CONFIG:    .trusted/.github/skills/job-security-scan/assets/repository.md

jobs:
  # ── Read config ───────────────────────────────────────────────────────────
  # All repo/team values are sourced from repository.md at runtime.
  # The jobs below reference $SKILL_DIR and $CONFIG — not hardcoded names.

  # ── 1. Secret Detection (Gitleaks) ────────────────────────────────────────
  secret-scan:
    name: "🔑 Gitleaks — ${{ github.repository }}"
    if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ${{ fromJson(vars.CI_RUNNER || '["ubuntu-latest"]') }}
    permissions:
      contents: read
      security-events: write
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          fetch-depth: 0
          persist-credentials: false

      # Scripts and config come from the BASE commit, never from the PR being scanned (see "Trust model" above).
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          ref: ${{ github.event.pull_request.base.sha || github.sha }}
          path: .trusted
          sparse-checkout: .github/skills/job-security-scan
          persist-credentials: false

      - uses: gitleaks/gitleaks-action@ff98106e4c7b2bc287b24eaf42907196329070c7 # v2
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
        with:
          config-path: ${{ env.SKILL_DIR }}/assets/gitleaks.toml

  # ── 2. CVE + Dockerfile + Misconfig (Trivy) ───────────────────────────────
  dependency-scan:
    name: "📦 Trivy — ${{ github.repository }}"
    if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ${{ fromJson(vars.CI_RUNNER || '["ubuntu-latest"]') }}
    permissions:
      contents: read
      security-events: write
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          persist-credentials: false

      # Scripts and config come from the BASE commit, never from the PR being scanned (see "Trust model" above).
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          ref: ${{ github.event.pull_request.base.sha || github.sha }}
          path: .trusted
          sparse-checkout: .github/skills/job-security-scan
          persist-credentials: false

      - name: Read fail-on-severity from repository.md
        id: cfg
        run: |
          SEV=$(python3 ${{ env.SKILL_DIR }}/scripts/parse-config.py \
                  ${{ env.CONFIG }} --key fail-on-severity)
          echo "severity=${SEV:-HIGH},CRITICAL" >> $GITHUB_OUTPUT

      - uses: aquasecurity/trivy-action@57a97c7e7821a5776cebc9bb87c984fa69cba8f1 # 0.35.0 (safe; 0.0.1-0.34.2 were hijacked)
        with:
          version: v0.69.3
          scan-type: fs
          scan-ref: .
          scanners: vuln,secret,misconfig
          severity: ${{ steps.cfg.outputs.severity }}
          format: sarif
          output: trivy.sarif
          exit-code: '1'
          ignore-unfixed: true
          trivyignores: ${{ env.SKILL_DIR }}/assets/.trivyignore

      - uses: github/codeql-action/upload-sarif@4bfa242aa49c5f7c6770b98670d354a7dfac05f8 # v3
        if: always()
        with:
          sarif_file: trivy.sarif
          category: trivy

  # ── 3. SAST (Semgrep) ─────────────────────────────────────────────────────
  sast-scan:
    name: "🔍 Semgrep — ${{ github.repository }}"
    if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ${{ fromJson(vars.CI_RUNNER || '["ubuntu-latest"]') }}
    permissions:
      contents: read
      security-events: write
    container:
      image: semgrep/semgrep:1.183.0@sha256:2e45517a85e13a9cca14a2a00df6bb48affd66b8ebfae1b0991cd57578362fb0   # 1.183.0, pinned by digest
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          persist-credentials: false

      # Scripts and config come from the BASE commit, never from the PR being scanned (see "Trust model" above).
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          ref: ${{ github.event.pull_request.base.sha || github.sha }}
          path: .trusted
          sparse-checkout: .github/skills/job-security-scan
          persist-credentials: false

      - name: Build Semgrep config args from repository.md
        id: semgrep-cfg
        run: |
          RULESETS=$(python3 ${{ env.SKILL_DIR }}/scripts/parse-config.py \
                      ${{ env.CONFIG }} --key semgrep-rulesets | \
                      awk '{printf "--config %s ", $0}')
          echo "config_args=${RULESETS}" >> $GITHUB_OUTPUT

      - name: Run Semgrep
        env:
          CONFIG_ARGS: ${{ steps.semgrep-cfg.outputs.config_args }}   # via env, never expanded into the script
        run: |
          # shellcheck disable=SC2086  # CONFIG_ARGS is a list of --config flags
          semgrep scan \
            $CONFIG_ARGS \
            --metrics=off \
            --sarif --output semgrep.sarif \
            --error --quiet .

      - uses: github/codeql-action/upload-sarif@4bfa242aa49c5f7c6770b98670d354a7dfac05f8 # v3
        if: always()
        with:
          sarif_file: semgrep.sarif
          category: semgrep

  # ── 4. Dockerfile Lint (Hadolint) ─────────────────────────────────────────
  dockerfile-lint:
    name: "🐳 Hadolint — ${{ github.repository }}"
    if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ${{ fromJson(vars.CI_RUNNER || '["ubuntu-latest"]') }}
    permissions:
      contents: read
      security-events: write
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          persist-credentials: false

      # Scripts and config come from the BASE commit, never from the PR being scanned (see "Trust model" above).
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          ref: ${{ github.event.pull_request.base.sha || github.sha }}
          path: .trusted
          sparse-checkout: .github/skills/job-security-scan
          persist-credentials: false

      - name: Check if Dockerfile exists
        id: check
        run: |
          [[ -f Dockerfile ]] && echo "exists=true" >> $GITHUB_OUTPUT \
                               || echo "exists=false" >> $GITHUB_OUTPUT

      - uses: hadolint/hadolint-action@54c9adbab1582c2ef04b2016b760714a4bfde3cf # v3.1.0
        if: steps.check.outputs.exists == 'true'
        with:
          dockerfile: Dockerfile
          config: ${{ env.SKILL_DIR }}/assets/hadolint.yaml
          format: sarif
          output-file: hadolint.sarif
          failure-threshold: warning

      - uses: github/codeql-action/upload-sarif@4bfa242aa49c5f7c6770b98670d354a7dfac05f8 # v3
        if: steps.check.outputs.exists == 'true' && always()
        with:
          sarif_file: hadolint.sarif
          category: hadolint

  # ── 5. Transitive CVE Scan (OSV-Scanner) ──────────────────────────────────
  osv-scan:
    name: "🔗 OSV-Scanner — ${{ github.repository }}"
    if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ${{ fromJson(vars.CI_RUNNER || '["ubuntu-latest"]') }}
    permissions:
      contents: read
      security-events: write
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          persist-credentials: false

      # Scripts and config come from the BASE commit, never from the PR being scanned (see "Trust model" above).
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          ref: ${{ github.event.pull_request.base.sha || github.sha }}
          path: .trusted
          sparse-checkout: .github/skills/job-security-scan
          persist-credentials: false

      - name: Detect lockfiles of every supported ecosystem
        id: lock
        run: |
          ARGS=""
          while IFS= read -r lf; do
            [ -n "$lf" ] && ARGS="$ARGS -L ./$lf"
          done < <(python3 -I ${{ env.SKILL_DIR }}/scripts/detect-ecosystems.py . --format lockfiles)
          echo "scan_args=$ARGS" >> $GITHUB_OUTPUT

      - uses: google/osv-scanner-action/osv-scanner-action@b1d267aea5211fa648d9d442fa64b90dbdcbdd36 # v2.7.0
        if: steps.lock.outputs.scan_args != ''
        with:
          scan-args: ${{ steps.lock.outputs.scan_args }}

  # ── 6. Verified Secret Detection (TruffleHog) ─────────────────────────────
  trufflehog-scan:
    name: "🕵️ TruffleHog — ${{ github.repository }}"
    if: github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository
    runs-on: ${{ fromJson(vars.CI_RUNNER || '["ubuntu-latest"]') }}
    permissions:
      contents: read
      security-events: write
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          fetch-depth: 0
          persist-credentials: false

      # Scripts and config come from the BASE commit, never from the PR being scanned (see "Trust model" above).
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          ref: ${{ github.event.pull_request.base.sha || github.sha }}
          path: .trusted
          sparse-checkout: .github/skills/job-security-scan
          persist-credentials: false

      - uses: trufflesecurity/trufflehog@31ce31ee1abbcc7dc8eee5764c17121c3044c8b2 # v3.99.7
        with:
          path: ./
          base: ${{ github.event.repository.default_branch }}
          head: HEAD
          extra_args: --only-verified
```

---

## Optional DAST job

DAST runs target repository code, so keep it out of fork pull requests and use disposable application data.
It requires Docker and Docker Compose 2.24.4 or newer. The example below runs only for pushes and manual
dispatches. Add it after the scanner jobs when the repository has a `repos[].dast` block:

```yaml
  dast-scan:
    name: "OWASP ZAP DAST - ${{ github.repository }}"
    if: github.event_name == 'push' || github.event_name == 'workflow_dispatch'
    runs-on: ${{ fromJson(vars.CI_RUNNER || '["ubuntu-latest"]') }}
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          persist-credentials: false

      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4
        with:
          ref: ${{ github.sha }}
          path: .trusted
          sparse-checkout: .github/skills/job-security-scan
          persist-credentials: false

      - name: Check Docker Compose
        run: |
          docker compose version
          python3 - <<'PY'
          import re
          import subprocess
          version = subprocess.check_output(
              ["docker", "compose", "version", "--short"], text=True
          )
          parts = [int(value) for value in re.findall(r"\d+", version)[:3]]
          raise SystemExit(0 if tuple((parts + [0, 0, 0])[:3]) >= (2, 24, 4) else 1)
          PY

      - name: Run local DAST
        env:
          JOB_SECURITY_SCAN_DAST: "1"
          JOB_SECURITY_SCAN_DAST_AUTH_HEADER: ${{ secrets.DAST_AUTH_HEADER }}
          JOB_SECURITY_SCAN_DAST_AUTH_VALUE: ${{ secrets.DAST_AUTH_VALUE }}
        run: bash ${{ env.SKILL_DIR }}/scripts/run-scan.sh --config "${{ env.CONFIG }}" --scanner dast

      - name: Upload DAST report
        if: always()
        uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
        with:
          name: dast-report
          path: security-run-*/
```

Leave the two auth secrets unset for unauthenticated scans. Auth comes only from these environment variables;
never write it into `repository.md` or workflow arguments. The runner redacts the value before saving logs and
artifacts.

`standard` runs passive ZAP checks. `deep` sends active payloads and may change local application data. Use
`--profile deep` only with a disposable database. `quick --scanner all` skips DAST, while an explicit
`--scanner dast` runs regardless of profile.

The target and ZAP run on an internal Docker network with no published host ports or runtime egress. Docker
image builds use normal build networking. Cleanup removes target containers, Compose volumes, ZAP, and the
temporary network. Missing opt-in, Docker or Compose, rejected isolation checks, startup failures,
interruptions, and scanner errors stay visible as "NOT scanned"; they are never reported as clean.

Remote targets, form login, ZAP Automation Framework plans, and Nuclei are not supported.

---

## Repository Variables (set once, reused across all repos)

Add these as GitHub Actions **Repository Variables** (not secrets):

| Variable | Value | Set In |
|----------|-------|--------|
| `CI_RUNNER` | `["om-ddm-runner"]` | Repo Settings → Variables |

This lets you change the runner in one place without editing every workflow file.

---

## Status Badges

```markdown
![Security Scan](https://github.com/{org}/{repo}/actions/workflows/job-security-scan.yaml/badge.svg)
```

Replace `{org}` and `{repo}` — or read them from `repository.md`:
```bash
python3 .github/skills/job-security-scan/scripts/parse-config.py \
  .github/skills/job-security-scan/assets/repository.md --key org
```
