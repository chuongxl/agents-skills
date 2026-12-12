# job-security-scan: DAST with OWASP ZAP — design

Date: 2026-12-11
Skill: `job-security-scan` (4.0.1 → 4.1.0)

## Goal

Add dynamic application security testing (DAST) to `job-security-scan`. Today every scanner reads source, lockfiles
or git history. None of them observes the running application, so issues that only show up at runtime (missing
security headers, cookie flags, reflected input, injectable parameters, exposed error pages, unauthenticated
endpoints) are not found. This design adds OWASP ZAP as a new scanner phase that starts the app locally in Docker
and scans it.

Success criteria:

- A repo with a `dast:` block in `repository.md` gets a ZAP scan of its locally started app when DAST is opted in.
- ZAP alerts appear in the run's md/json/html reports as ordinary findings, with new/unchanged/fixed tracking,
  baseline support and Phase 9 verification.
- A DAST phase that did not run (not opted in, not configured, no Docker, app unhealthy, scanner error) is never
  shown as clean.
- No target code runs unless the user opted in, and the target runs in a hardened container setup.
- The running target publishes no host ports and has no network other than the internal scan network. The skill
  enforces this on the merged compose config and checks it again on the running containers.

## Decisions (agreed)

| Topic | Decision |
|---|---|
| Target | The skill starts the app itself. Docker only (compose service or root `Dockerfile`). No host start commands. |
| Intensity | Follows `--profile`: `quick` = no DAST, `standard` = passive baseline, `deep` = active full scan (API scan when an OpenAPI spec is configured). |
| Auth | Optional static header/cookie from environment variables. Never in `repository.md`, never in reports or logs. |
| Tool | ZAP packaged scans (`zap-baseline.py`, `zap-full-scan.py`, `zap-api-scan.py`) from the official image pinned by digest. |

Out of scope for v1: form-login / scripted auth, ZAP Automation Framework plans, Nuclei, scanning remote
(staging/production) URLs, `--since` scoping of DAST.

## Configuration

Optional per-repo block in `assets/repository.md`:

```yaml
repos:
  - name: your-backend
    active: true
    has-dockerfile: true
    dast:
      compose-file: docker-compose.yml   # optional; omitted → build and run the root Dockerfile
      service: api                        # compose service to scan (required with compose-file)
      port: 3000                          # container port the app listens on (required)
      health-path: /health                # readiness probe path (default "/")
      openapi: docs/openapi.yaml          # optional, repo-relative; deep profile then uses zap-api-scan
      exclude-paths: ["/logout", "/admin/reset"]   # optional regex/prefix list passed to ZAP
      timeout-minutes: 10                 # optional ZAP time cap (default: 5 standard, 20 deep)
```

`parse-config.py` parses the block. Only one level of nested map plus inline lists is used, which the validator's
minimal YAML parser and `parse-config.py` already handle. Paths must be repo-relative and must resolve inside the
repo. Anything else is a config error for that repo.

A repo without `dast:` reports the DAST phase as "not configured", not as clean.

## Opt-in and environment variables

DAST builds and runs the scanned repository's code. It only runs when:

- `JOB_SECURITY_SCAN_DAST=1` is set, and
- `docker` is available, plus Docker Compose 2.24.4 or newer when `compose-file` is set (needed for `!reset`
  in the isolation override).

Otherwise the phase is reported as `NOT scanned` with the reason (`opt-in required`, `docker not available`).

| Variable | Purpose |
|---|---|
| `JOB_SECURITY_SCAN_DAST=1` | Opt in to building/running target apps and scanning them. |
| `JOB_SECURITY_SCAN_DAST_AUTH_HEADER` | Header name, e.g. `Authorization` or `Cookie`. |
| `JOB_SECURITY_SCAN_DAST_AUTH_VALUE` | Header value. Redacted everywhere it could appear. |

## Run flow (`run_dast` in `scripts/run-scan.sh`)

New phase: **Phase 8 — Dynamic Scan (ZAP)**. Phase 8 is currently unused, so it slots in between advisories
(Phase 7) and verification (Phase 9). Run by `--scanner all` in `standard`/`deep`, or alone with `--scanner dast`.

1. **Gate:** check the opt-in, Docker and the `dast:` config, then skip with a recorded reason if any is missing.
2. **Isolated network:** create `jss-dast-<run-id>-<repo>` as an `--internal` Docker network (no egress). The
   target and ZAP join only this network. Nothing publishes a host port.
3. **Compose isolation (pre-flight).** A compose file can publish ports or join other networks on its own, so
   joining the internal network is not enough. The skill enforces isolation in three steps, and any failure is reported
   as `NOT scanned (unsafe compose: <reason>)`.
   - **Override.** The skill writes `dast-compose.override.yml` into the run folder. It points the project's
     `default` network at the internal network (`name: jss-dast-<run-id>-<repo>`, `external: true`). For every
     service it sets `ports: !reset []` and `networks: !reset [default]`. Services that use
     `network_mode: none` or `service:<name>` get only the `ports` reset, because Compose forbids `networks` next
     to `network_mode`. `!reset` needs Docker Compose
     2.24.4 or newer. With an older Compose the gate reports `NOT scanned (docker not available: compose >=
     2.24.4 required)`.
   - **Effective config check.** `scripts/dast-preflight.py` (stdlib) reads the merged result of the repo file
     plus the override, via `docker compose -p jss-dast-<run-id>-<repo> -f <file> -f <override> config --format
     json`. Nothing starts yet. The check covers every service in the merged config, not only `service`,
     because `depends_on` starts the others too. It refuses when any service has:
     - a non-empty `ports` list. `expose` is allowed because it never binds a host port.
     - a `networks` entry other than `default`, or a `default` network that does not resolve to the internal
       network.
     - a top-level network marked `external: true` other than the scan network. Unused non-external networks
       are allowed because no service can attach to them after the override.
     - a `network_mode` other than `none` or `service:<name in this project>`. That rejects `host`, `bridge`
       and `container:<id>`.
     - `external_links`, `privileged: true`, `pid: host`, `ipc: host`, `userns_mode: host`, or added
       capabilities beyond the Docker default.
     - a bind mount of the Docker socket, or a bind mount whose source resolves outside the repo directory.
   - **Post-start check.** After `docker compose up -d` and before the readiness probe, the helper reads
     `docker inspect` for every container in the project and `docker network inspect` for the scan network. It
     refuses when any container has a host binding in `NetworkSettings.Ports` or `HostConfig.PortBindings`, or
     `HostConfig.PublishAllPorts: true`, or is attached to any network besides the scan network. It also refuses
     when the scan network is not `Internal: true`. A refusal tears everything down before the scan starts. This
     catches anything the config check missed, for example Compose behaviour that differs between versions.

   For the root-`Dockerfile` case the skill builds the image itself and runs it with
   `--network jss-dast-<run-id>-<repo>`, no `-p`/`-P`, `--cap-drop ALL`, `--security-opt no-new-privileges`, no
   bind mounts, and CPU/memory/pid limits. The same post-start check runs on that container. The ZAP and probe
   containers also run with `--network jss-dast-<run-id>-<repo>` and no published ports.

   Image builds are the one exception. `docker build` and compose `build:` use Docker's normal build network
   because installing dependencies needs internet access, so `RUN` steps in the target's Dockerfile can reach the
   internet. The opt-in covers that risk, and SKILL.md and the report's DAST row state it. The running app never
   gets egress.
4. **Readiness:** once the post-start check passes, poll `http://<service>:<port><health-path>` from a short-lived
   container of the pinned ZAP image (`curl`) on the same network until it returns any HTTP response below 500, or 180 s pass. If it never
   becomes ready, the phase is an error (`app not ready`) with the last 50 lines of the target's logs saved to
   `dast-target.log`.
5. **Scan:** run the ZAP image, pinned by digest, on the same network with the run folder's
   `<repo>/` mounted read-write as `/zap/wrk`:
   - `standard`: `zap-baseline.py -t <url> -J zap.json -r zap.html -m <minutes>` (spider plus passive rules only)
   - `deep`: `zap-full-scan.py ...` (active rules), or `zap-api-scan.py -t /zap/wrk/openapi.<ext> -f openapi ...`
     when `openapi` is set. The spec file is copied into the run folder first.
   - `exclude-paths` are passed as ZAP spider/scanner exclusions (`-z` config).
   - The network has no egress, so ZAP add-on update checks fail fast. Run with add-on updates disabled
     (`-z "-addonupdate false"`) so this doesn't slow the scan.
   - Auth: when both auth env vars are set, pass `ZAP_AUTH_HEADER`, `ZAP_AUTH_HEADER_VALUE` and
     `ZAP_AUTH_HEADER_SITE=<service>` to the ZAP container. The values are not written to any file by the skill.
   - ZAP exit codes 0–2 mean "scan completed" (0 clean, 1 fail, 2 warn). Anything else, or a missing `zap.json`,
     is a scanner error.
6. **Redaction:** before the report step, `dast-preflight.py redact` rewrites `zap.json` and `zap.html` in place,
   replacing every occurrence of the auth value with `[REDACTED]`.
7. **Teardown (always):** a `trap` removes the target containers (`docker compose down -v` for the run's project,
   or `docker rm -f`), the ZAP container and the network. It runs on success, error and interrupt.

Outputs in `security-run-<datetime>/<repo>/`: `zap.json`, `zap.html`, `dast-meta.json` (mode, target service and
port, start/end time, URLs crawled, auth used yes/no, status, skip/error reason) and `dast-target.log` on failure.

## Tooling

- `install-tools.sh` pulls the ZAP image by digest only when at least one repo has `dast:`. The digest is
  recorded in `assets/tool-checksums.txt` and checked after the pull.
- No new host binaries. Docker is a prerequisite that the skill reports but never installs.

## Findings model

`parse_zap(repo, results_dir, workspace)` in `scripts/generate-report.py` turns each ZAP alert into findings:

| Finding field | Value |
|---|---|
| `scanner` | `zap` |
| `type` | `dast` (new enum value) |
| `rule_id` | `ZAP-<pluginId>` |
| `title` | ZAP alert name (≤120 chars) |
| `description` | ZAP description plus solution text, sanitized |
| `severity` | riskcode 3→HIGH, 2→MEDIUM, 1→LOW, 0→INFO; confidence "Low" caps severity at MEDIUM; confidence "False Positive" (0) alerts are dropped |
| `file` | `<METHOD> <normalized path>`, e.g. `GET /api/notes/{id}` |
| `line` | `0` |
| `code` | ZAP `evidence`, sanitized and truncated (same limits as other scanners) |
| `url` | ZAP alert reference (`https://www.zaproxy.org/docs/alerts/<pluginId>/`) |
| `http` (new, optional) | `{method, path, param, cwe, wasc}` |

Path normalization: strip scheme, host and query string. Replace numeric segments, UUIDs and long hex IDs with
`{id}`. One finding is kept per (pluginId, method, normalized path, param). The instance count is kept in `http`.

Fingerprint: hash of (repo, `ZAP-<pluginId>`, method, normalized path, param). It is stable across runs, so the
existing new/unchanged/fixed comparison works. "Fixed" for a DAST finding is only computed when the DAST phase
completed in both the current and the earlier run. Otherwise the earlier findings stay unresolved, never "fixed".

Schema: `assets/report.schema.json` gains `dast` in the type enum, the optional `http` object, the `zap` scanner
status and the DAST section. `scripts/validate-report.py` accepts them.

## Report

- New "Dynamic scan (ZAP)" section in md/html with one row per repo: mode (baseline/full/api), service:port,
  duration, URLs crawled, auth used, status (completed / not configured / opt-in required / docker missing /
  unsafe compose / app not ready / scanner error), and a link to the raw `zap.html`.
- DAST findings also appear in the normal severity tables and counts, and in JSON.
- The scanner coverage table lists `zap` and follows the existing "NOT scanned" rule.

## Verification (Phase 9) and baseline

- DAST findings go through the same queue as other findings (HIGH+ in `standard`, MEDIUM+ in `deep`). Passive
  header and cookie alerts are grouped per repo and rule (`group_key` uses `rule_id` for `type: dast`), so a
  missing CSP across 40 URLs is one item.
- The verifier receives the alert, the normalized route, the parameter and the sanitized evidence, and traces
  the route to its handler and middleware in source. It stays source-only (no requests to the app).
- Verdict guidance added to `references/verification.md`: a hit the code clearly neutralizes → **rejected**. A
  hit that depends on deployment config the repo doesn't hold (for example headers set by an ingress or CDN) →
  **needs validation**, naming the config to check. A hit traced to a handler with no neutralization →
  **confirmed**.
- `security-baseline.json` accepts DAST fingerprints like any other finding.

## Error handling summary

| Situation | Result |
|---|---|
| No `dast:` block | `not configured` (info, not clean) |
| `JOB_SECURITY_SCAN_DAST` unset | `NOT scanned (opt-in required)` |
| Docker or compose missing | `NOT scanned (docker not available)` |
| Unsafe compose (merged config publishes ports, joins another network, or fails another check) | `NOT scanned (unsafe compose: <reason>)` |
| Running container has a host port or extra network, or scan network not internal | everything torn down, `NOT scanned (unsafe compose: isolation check failed: <detail>)` |
| Compose older than 2.24.4 | `NOT scanned (docker not available: compose >= 2.24.4 required)` |
| App not ready in time | scanner error, `dast-target.log` saved |
| ZAP exit > 2 or no `zap.json` | scanner error |
| Interrupt mid-scan | trap tears everything down; phase reported as error |

## Documentation

- `SKILL.md`: Phase 8 section, `dast` scanner value, env vars, safety paragraph in "Security of the skill
  itself", and the `repository.md` field table.
- `references/scanners.md`: ZAP section plus summary table row.
- `assets/repository.md`: commented `dast:` example.
- `references/ci-workflow.md`: note that CI runners need Docker and must set the opt-in.
- `README.md` badge and `metadata.version` → 4.1.0.

## Testing

- `scripts/test-dast.py` (stdlib unittest):
  - `parse_zap` on a committed fixture `tests/fixtures/payloads/zap-baseline.json`: severity/confidence
    mapping, false-positive drop, path normalization, grouping, fingerprint stability, sanitizing of evidence.
  - Redaction removes an auth value from `zap.json`/`zap.html` fixtures.
  - The override generator emits `ports: !reset []` and `networks: !reset [default]` for every service and maps
    `default` to the internal network.
  - The effective-config check rejects merged-config fixtures with published `ports`, an extra or `external`
    network, `network_mode` `host`/`bridge`/`container:`, `external_links`, privileged, docker.sock and
    outside-repo mounts, including on a `depends_on` service that is not the scan target. It accepts a safe
    fixture that only uses `expose`. The tests feed fixture `docker compose config` JSON, so no Docker is needed.
  - The post-start check rejects `docker inspect` fixtures with a host port binding, `PublishAllPorts`, a second
    network, or a non-internal scan network.
  - `parse-config.py` reads a `dast:` block and rejects paths outside the repo.
- `validate-report.py` run on a generated report that contains a DAST finding and each DAST status.
- Optional e2e in `tests/e2e/run-e2e.sh`: add a minimal Dockerfile to the `audit-demo` fixture and run
  `--scanner dast` when Docker is present (skipped otherwise). The e2e also includes a compose file that
  publishes `3000:3000` and declares an extra bridge network. It asserts that the scan still runs, nothing
  listens on host port 3000 during the scan, and a request from the target container to an outside address
  fails.
- Repo gates: `python3 tools/validate_skills.py` and `python3 tools/test_validate_skills.py`.
