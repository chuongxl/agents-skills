#!/usr/bin/env python3
"""
generate-report.py — Generate the security reports (Markdown, JSON, HTML) for one scan run.

Usage:
  python3 generate-report.py --results-dir DIR --config repository.md --out-dir DIR
                             [--repos-root PATH] [--home PATH] [--workspace PATH]
  python3 generate-report.py --results-dir DIR --config repository.md --output report.html   (HTML only)

Every finding is located to file + line + one line of code (secrets: file + line only).
The reports describe findings; they never change code.

Reads JSON output from all scanners under results-dir/{repo}/ and produces
a single self-contained HTML file with:
  - Summary cards per severity
  - Findings table with VS Code deep-links (file:line)
  - Filter by repo, scanner, severity
  - Package name + CVE ID for dependency findings
  - Remediation links
"""

import json
import os
import re
import sys
import argparse
import html
from urllib.parse import urlsplit
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import audit_report    # noqa: E402
import baseline        # noqa: E402
import report_formats  # noqa: E402
import report_locate   # noqa: E402
import report_store    # noqa: E402
import sanitize        # noqa: E402
import report_model    # noqa: E402
import report_schema   # noqa: E402
import report_scope    # noqa: E402
from dast_artifacts import clean_artifact, validate_report, valid_html


# ─── Config Parser ────────────────────────────────────────────────────────────

def parse_config(config_path):
    """Parse repository.md frontmatter into a dict."""
    text = Path(config_path).read_text()
    match = re.match(r"^---\n(.*?)\n---", text, re.DOTALL)
    if not match:
        return {}
    cfg = {}
    for line in match.group(1).splitlines():
        if ":" in line and not line.strip().startswith("#") and not line.startswith(" "):
            k, _, v = line.partition(":")
            v = re.sub(r'\s+#.*$', '', v).strip().strip('"').strip("'")
            if v:
                cfg[k.strip()] = v
    return cfg


# ─── Scanner Parsers ──────────────────────────────────────────────────────────

def severity_order(sev):
    return {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4, "UNKNOWN": 5}.get(sev.upper(), 5)


def parse_trivy(repo, results_dir, workspace):
    """Parse trivy JSON output."""
    findings = []
    json_path = Path(results_dir) / repo / "trivy.json"
    if not json_path.exists():
        return findings

    try:
        data = json.loads(json_path.read_text())
    except Exception:
        return findings

    for result in data.get("Results", []):
        target = result.get("Target", "")
        # Vulnerabilities (package CVEs)
        for v in result.get("Vulnerabilities", []):
            findings.append({
                "repo": repo,
                "scanner": "trivy",
                "type": "vulnerability",
                "severity": v.get("Severity", "UNKNOWN").upper(),
                "file": target,
                "line": None,
                "package": v.get("PkgName", ""),
                "installed_version": v.get("InstalledVersion", ""),
                "fixed_version": v.get("FixedVersion", ""),
                "rule_id": v.get("VulnerabilityID", ""),
                "title": v.get("Title", v.get("VulnerabilityID", "")),
                "description": v.get("Description", "")[:300],
                "url": v.get("PrimaryURL", ""),
                "workspace": workspace,
            })
        # Misconfigurations
        for m in result.get("Misconfigurations", []):
            cause = m.get("CauseMetadata", {})
            line = cause.get("StartLine") or cause.get("EndLine")
            findings.append({
                "repo": repo,
                "scanner": "trivy",
                "type": "misconfig",
                "severity": m.get("Severity", "UNKNOWN").upper(),
                "file": target,
                "line": line,
                "package": "",
                "installed_version": "",
                "fixed_version": m.get("Resolution", ""),
                "rule_id": m.get("ID", ""),
                "title": m.get("Title", ""),
                "description": m.get("Message", ""),
                "url": m.get("PrimaryURL", ""),
                "workspace": workspace,
            })
        # Secrets
        for s in result.get("Secrets", []):
            findings.append({
                "repo": repo,
                "scanner": "trivy",
                "type": "secret",
                "severity": "CRITICAL",
                "file": target,
                "line": s.get("StartLine"),
                "package": "",
                "installed_version": "",
                "fixed_version": "",
                "rule_id": s.get("RuleID", ""),
                "title": s.get("Title", "Secret detected"),
                "description": s.get("Category", ""),
                "url": "",
                "workspace": workspace,
            })
    return findings


def parse_gitleaks(repo, results_dir, workspace):
    """Parse gitleaks JSON output."""
    findings = []
    json_path = Path(results_dir) / repo / "gitleaks.json"
    if not json_path.exists():
        return findings
    try:
        data = json.loads(json_path.read_text())
        if not isinstance(data, list):
            return findings
    except Exception:
        return findings

    for item in data:
        findings.append({
            "repo": repo,
            "scanner": "gitleaks",
            "type": "secret",
            "severity": "CRITICAL",
            "file": item.get("File", ""),
            "line": item.get("StartLine"),
            "package": "",
            "installed_version": "",
            "fixed_version": "",
            "rule_id": item.get("RuleID", ""),
            "title": item.get("Description", "Secret detected"),
            "description": f"Commit: {item.get('Commit','')[:8]} · Match: [REDACTED]",
            "url": "",
            "workspace": workspace,
        })
    return findings


def _semgrep_is_secret(item):
    """Secret-detection rules are reported like other secrets: file and line, never the matched line."""
    return sanitize.semgrep_is_secret(item)


def parse_semgrep(repo, results_dir, workspace):
    """Parse semgrep JSON output."""
    findings = []
    json_path = Path(results_dir) / repo / "semgrep.json"
    if not json_path.exists():
        return findings
    try:
        data = json.loads(json_path.read_text())
    except Exception:
        return findings

    sev_map = {"ERROR": "HIGH", "WARNING": "MEDIUM", "INFO": "LOW"}
    for item in data.get("results", []):
        raw_sev = item.get("extra", {}).get("severity", "WARNING")
        findings.append({
            "repo": repo,
            "scanner": "semgrep",
            "type": "secret" if _semgrep_is_secret(item) else "sast",
            "severity": sev_map.get(raw_sev.upper(), "MEDIUM"),
            "file": item.get("path", ""),
            "line": item.get("start", {}).get("line"),
            "package": "",
            "installed_version": "",
            "fixed_version": "",
            "rule_id": item.get("check_id", ""),
            "title": item.get("check_id", "").split(".")[-1].replace("-", " ").title(),
            "description": item.get("extra", {}).get("message", "")[:300],
            "url": item.get("extra", {}).get("metadata", {}).get("references", [""])[0]
                   if item.get("extra", {}).get("metadata", {}).get("references") else "",
            "workspace": workspace,
        })
    return findings


def parse_hadolint(repo, results_dir, workspace):
    """Parse hadolint text output (format: file:line code level: message)."""
    findings = []
    txt_path = Path(results_dir) / repo / "hadolint.txt"
    if not txt_path.exists():
        return findings

    pattern = re.compile(r"^(.+?):(\d+)\s+(DL\d+|SC\d+)\s+(\w+):\s+(.+)$")
    sev_map = {"error": "HIGH", "warning": "MEDIUM", "info": "LOW", "style": "LOW"}
    for line in txt_path.read_text().splitlines():
        m = pattern.match(line.strip())
        if m:
            filepath, lineno, rule_id, level, message = m.groups()
            findings.append({
                "repo": repo,
                "scanner": "hadolint",
                "type": "misconfig",
                "severity": sev_map.get(level.lower(), "MEDIUM"),
                "file": os.path.relpath(filepath, workspace) if os.path.isabs(filepath) else filepath,
                "line": int(lineno),
                "package": "",
                "installed_version": "",
                "fixed_version": "",
                "rule_id": rule_id,
                "title": message[:120],
                "description": message,
                "url": f"https://github.com/hadolint/hadolint/wiki/{rule_id}" if rule_id.startswith("DL") else "",
                "workspace": workspace,
            })
    return findings


_GHSA_LABELS = {"CRITICAL": "CRITICAL", "HIGH": "HIGH", "MODERATE": "MEDIUM", "MEDIUM": "MEDIUM", "LOW": "LOW"}


def _score_to_severity(score):
    if score >= 9.0:
        return "CRITICAL"
    if score >= 7.0:
        return "HIGH"
    if score >= 4.0:
        return "MEDIUM"
    return "LOW"


def _osv_group_scores(groups):
    """{vuln id or alias: numeric max_severity} from osv-scanner's groups (v1.x and v2)."""
    out = {}
    for g in groups if isinstance(groups, list) else []:
        if not isinstance(g, dict):
            continue
        try:
            score = float(g.get("max_severity") or "")
        except (TypeError, ValueError):
            continue
        for ident in g.get("ids") or []:
            out[ident] = score
    return out


def _osv_severity(vuln, group_scores):
    """Severity from osv-scanner's numeric group score, else a numeric CVSS score, else the advisory's own
    label (GHSA database_specific.severity), else MEDIUM. CVSS vectors ('CVSS:3.1/AV:N/...') are not scores."""
    for ident in [vuln.get("id")] + list(vuln.get("aliases") or []):
        if ident in group_scores:
            return _score_to_severity(group_scores[ident])
    for entry in vuln.get("severity") if isinstance(vuln.get("severity"), list) else []:
        try:
            return _score_to_severity(float(str(entry.get("score", ""))))
        except (AttributeError, TypeError, ValueError):
            continue
    label = str((vuln.get("database_specific") or {}).get("severity", "")).upper() \
        if isinstance(vuln.get("database_specific"), dict) else ""
    return _GHSA_LABELS.get(label, "MEDIUM")


def parse_osv(repo, results_dir, workspace):
    """Parse osv-scanner JSON output."""
    findings = []
    json_path = Path(results_dir) / repo / "osv.json"
    if not json_path.exists():
        return findings
    try:
        data = json.loads(json_path.read_text())
    except Exception:
        return findings

    for result in data.get("results", []):
        source = result.get("source", {}).get("path", "yarn.lock")
        for pkg in result.get("packages", []):
            pkg_info = pkg.get("package", {})
            group_scores = _osv_group_scores(pkg.get("groups"))
            for vuln in pkg.get("vulnerabilities", []):
                sev = _osv_severity(vuln, group_scores)
                findings.append({
                    "repo": repo,
                    "scanner": "osv",
                    "type": "vulnerability",
                    "severity": sev,
                    "file": source,
                    "line": None,
                    "package": pkg_info.get("name", ""),
                    "installed_version": pkg_info.get("version", ""),
                    "fixed_version": "",
                    "rule_id": vuln.get("id", ""),
                    "title": vuln.get("summary", vuln.get("id", "")),
                    "description": (vuln.get("details", "") or "")[:300],
                    "url": f"https://osv.dev/vulnerability/{vuln.get('id','')}",
                    "workspace": workspace,
                })
    return findings


def parse_trufflehog(repo, results_dir, workspace):
    """Parse trufflehog JSONL output."""
    findings = []
    json_path = Path(results_dir) / repo / "trufflehog.json"
    if not json_path.exists():
        return findings

    for raw_line in json_path.read_text().splitlines():
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            item = json.loads(raw_line)
        except Exception:
            continue
        verified = item.get("Verified", False)
        git_data = item.get("SourceMetadata", {}).get("Data", {}).get("Git", {})
        findings.append({
            "repo": repo,
            "scanner": "trufflehog",
            "type": "secret",
            "severity": "CRITICAL" if verified else "HIGH",
            "file": git_data.get("file", ""),
            "line": git_data.get("line"),
            "package": "",
            "installed_version": "",
            "fixed_version": "",
            "rule_id": item.get("DetectorName", ""),
            "title": f"{'✅ VERIFIED ACTIVE' if verified else 'Unverified'} secret — {item.get('DetectorName','')}",
            "description": f"Commit: {git_data.get('commit','')[:8]} · Detector: {item.get('DetectorName','')} · [value REDACTED]",
            "url": "",
            "workspace": workspace,
        })
    return findings


# ─── Collect All Findings ─────────────────────────────────────────────────────

_ZAP_RISK_TO_SEVERITY = {"3": "HIGH", "2": "MEDIUM", "1": "LOW", "0": "INFO"}
_UUID_SEGMENT = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", re.I)
_LONG_HEX_SEGMENT = re.compile(r"^[0-9a-f]{24,}$", re.I)


def _zap_normalize_path(uri):
    raw = str(uri or "").strip()
    parsed = urlsplit(raw)
    path = parsed.path
    path = "/" + "/".join(part for part in str(path or "/").split("/") if part)
    if path == "//":
        path = "/"
    parts = []
    for segment in path.split("/"):
        if not segment:
            continue
        if segment.isdigit() or _UUID_SEGMENT.match(segment) or _LONG_HEX_SEGMENT.match(segment):
            parts.append("{id}")
        else:
            parts.append(segment)
    return "/" + "/".join(parts) if parts else "/"


def _zap_severity(riskcode, confidence):
    sev = _ZAP_RISK_TO_SEVERITY.get(str(riskcode or ""), "INFO")
    conf = str(confidence or "").strip().lower()
    if conf in ("low", "1") and sev == "HIGH":
        return "MEDIUM"
    return sev


def _zap_http_meta(method, path, param, alert, instances):
    def as_int(value):
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return 0

    return {
        "method": method,
        "path": path,
        "param": str(param or ""),
        "cwe": as_int(alert.get("cweid")),
        "wasc": as_int(alert.get("wascid")),
        "instance_count": max(1, int(instances)),
    }


def parse_zap(repo, results_dir, workspace):
    """Parse ZAP baseline/full/api JSON output."""
    findings = []
    json_path = Path(results_dir) / repo / "zap.json"
    if not json_path.exists():
        return findings
    try:
        secret = os.environ.get("JOB_SECURITY_SCAN_DAST_AUTH_VALUE")
        data = (json.loads(clean_artifact(json_path.read_bytes(), "zap.json", secret)) if secret
                else validate_report(json.loads(json_path.read_text())))
    except Exception:
        return findings

    grouped = {}
    for site in data.get("site", []) if isinstance(data, dict) else []:
        for alert in site.get("alerts", []) if isinstance(site, dict) else []:
            confidence = str(alert.get("confidence", "")).strip().lower()
            if confidence.replace("-", " ") in ("false positive", "0"):
                continue
            plugin_id = str(alert.get("pluginid") or alert.get("pluginId") or "").strip()
            if not plugin_id:
                continue
            instances = alert.get("instances") if isinstance(alert.get("instances"), list) else [{}]
            for instance in instances:
                if not isinstance(instance, dict):
                    continue
                method = str(instance.get("method") or "GET").upper()
                path = _zap_normalize_path(instance.get("uri") or alert.get("url") or "")
                param = str(instance.get("param") or "")
                key = (plugin_id, method, path, param)
                if key not in grouped:
                    evidence = str(instance.get("evidence") or "")
                    grouped[key] = {
                        "repo": repo,
                        "scanner": "zap",
                        "type": "dast",
                        "severity": _zap_severity(alert.get("riskcode"), alert.get("confidence")),
                        "file": "%s %s" % (method, path),
                        "line": 0,
                        "code": sanitize.redact(evidence),
                        "package": "",
                        "installed_version": "",
                        "fixed_version": "",
                        "rule_id": "ZAP-%s" % plugin_id,
                        "title": sanitize.redact(str(alert.get("alert") or "ZAP alert")),
                        "description": " ".join(filter(None, (sanitize.redact(str(alert.get(k) or ""))
                                                              for k in ("desc", "solution")))),
                        "url": "https://www.zaproxy.org/docs/alerts/%s/" % plugin_id,
                        "workspace": workspace,
                        "http": _zap_http_meta(method, path, param, alert, 1),
                    }
                else:
                    grouped[key]["http"]["instance_count"] += 1
    findings.extend(grouped.values())
    return findings

def parse_advisories(repo, results_dir, workspace):
    """Parse match.py output (vendor-first advisory engine)."""
    findings = []
    json_path = Path(results_dir) / repo / "advisories.json"
    if not json_path.exists():
        return findings
    try:
        data = json.loads(json_path.read_text())
    except Exception:
        return findings
    labels = {
        "affected": "Affected",
        "possibly-affected": "Possibly affected (version not pinned)",
        "affected-end-of-life": "Affected (end-of-life line)",
        "affected-if-condition-holds": "Affected if condition holds",
        "end-of-life": "End-of-life runtime line",
        "unpinned": "Runtime not pinned to a patch version",
        "pending": "Vendor pre-announcement (details pending)",
        "unknown-version": "Version unknown",
    }
    for f in data.get("findings", []):
        sev = f.get("severity", "unknown").upper()
        if f.get("state") == "pending":
            sev = "LOW"
        elif sev == "UNKNOWN":
            sev = "MEDIUM"
        note = labels.get(f.get("state"), f.get("state", ""))
        if f.get("unmet_conditions"):
            note += ": " + ", ".join("%s=%s" % (c["type"], c["value"]) for c in f["unmet_conditions"])
        if f.get("exploited"):
            note += " | actively exploited (CISA KEV)"
        if f.get("conflicts"):
            note += " | sources disagree on the fixed version"
        src = f.get("source", {})
        findings.append({
            "repo": repo,
            "scanner": "advisory",
            "type": "vulnerability",
            "severity": sev,
            "file": f.get("location") or f.get("component", ""),
            "line": None,
            "package": f.get("component", ""),
            "installed_version": f.get("installed") or "",
            "fixed_version": f.get("fixed_in") or "",
            "rule_id": f.get("id", ""),
            "title": f.get("title", ""),
            "description": ("%s - source: %s (%s)" % (note, src.get("vendor", ""), src.get("tier", "")))[:300],
            "url": src.get("url", ""),
            "workspace": workspace,
        })
    return findings


def collect_audit(results_dir, repos, workspace):
    """(confirmed audit findings, {repo: audit summary}) for repos that have a deep-audit folder."""
    findings, summaries = [], {}
    for repo in repos:
        try:
            merged, summary = audit_report.load(results_dir, repo, workspace)
        except Exception as exc:  # a broken audit folder must not cost the whole report
            sys.stderr.write("  warning: audit results of %s could not be read: %s: %s\n"
                             % (repo, type(exc).__name__, exc))
            continue
        findings.extend(merged)
        if summary:
            summaries[repo] = summary
    return findings, summaries


def collect_findings(results_dir, repos, workspace):
    parsers = [parse_gitleaks, parse_trufflehog, parse_trivy, parse_semgrep, parse_hadolint, parse_osv,
               parse_advisories, parse_zap]
    all_findings = []
    for repo in repos:
        for parser in parsers:
            try:
                all_findings.extend(parser(repo, results_dir, workspace))
            except Exception as exc:  # one unexpected tool output must not cost the whole report
                sys.stderr.write("  warning: %s could not read %s output: %s: %s\n"
                                 % (parser.__name__, repo, type(exc).__name__, exc))
    all_findings.sort(key=lambda f: (severity_order(f["severity"]), f["repo"], f["scanner"]))
    return all_findings


# ─── File Link Builder ────────────────────────────────────────────────────────

def file_link(finding, org, repo_name):
    """Build a VS Code deep-link for the finding's file + line."""
    f = finding["file"]
    line = finding["line"]
    workspace = finding.get("workspace", ".")

    if not f:
        return ""

    # Absolute path for vscode:// link
    abs_path = os.path.join(workspace, repo_name, f) if not os.path.isabs(f) else f

    if line:
        vscode_url = f"vscode://file{abs_path}:{line}"
        label = html.escape(f"{f}:{line}")
    else:
        vscode_url = f"vscode://file{abs_path}"
        label = html.escape(f)

    return f'<a href="{html.escape(vscode_url)}" class="file-link" title="Open in VS Code">📄 {label}</a>'


def cve_link(rule_id, url):
    """Build a link to CVE/advisory detail."""
    if not rule_id:
        return ""
    display = html.escape(rule_id)
    if url:
        return f'<a href="{html.escape(url)}" target="_blank" class="cve-link">{display} ↗</a>'
    if rule_id.startswith("CVE-"):
        nvd_url = f"https://nvd.nist.gov/vuln/detail/{rule_id}"
        return f'<a href="{html.escape(nvd_url)}" target="_blank" class="cve-link">{display} ↗</a>'
    return f'<span class="rule-id">{display}</span>'


# ─── HTML Template ────────────────────────────────────────────────────────────
# CSS and JS now live in assets/report-template.html — edit that file to
# customise the report's look & feel without touching Python.

SCRIPT_DIR    = Path(__file__).parent.resolve()
TEMPLATE_PATH = SCRIPT_DIR.parent / "assets" / "report-template.html"


def _runinfo_html(doc):
    run = doc.get("run") or {}
    ver = doc.get("verification") or {}
    e = html.escape
    scope = ("partial — files changed since <code>%s</code>" % e(run["since"])) if run.get("since") else "full"
    parts = ['<div class="runinfo">',
             "<div><strong>Profile:</strong> %s · <strong>Scope:</strong> %s</div>" % (e(str(run.get("profile"))), scope),
             "<div><strong>Verification:</strong> %d queued · %d pending · %d confirmed · %d need validation · "
             "%d dismissed</div>" % (ver.get("queued", 0), ver.get("pending", 0), ver.get("confirmed", 0),
                                     ver.get("needs_validation", 0), ver.get("rejected", 0))]
    if run.get("previous_error"):
        parts.append("<div><strong>Change tracking unavailable:</strong> %s</div>" % e(run["previous_error"]))
    elif run.get("previous_run"):
        rows = doc["findings"]
        new = sum(1 for f in rows if f.get("change") == "new")
        parts.append("<div><strong>Changes since last run</strong> (<code>%s</code>): %d new · %d unchanged · "
                     "%d fixed</div>" % (e(run["previous_run"]), new, len(rows) - new, len(doc.get("fixed", []))))
        if run.get("partial"):
            parts.append("<div><em>Partial run: fixed findings are not worked out.</em></div>")
        elif doc.get("fixed"):
            parts.append("<ul>" + "".join(
                "<li>✔️ %s (%s) — <code>%s</code> · %s</li>" % (e(f.get("title") or "Finding"), e(f.get("repo") or ""),
                                                               e(f.get("file") or ""), e(f.get("rule_id") or ""))
                for f in doc["fixed"]) + "</ul>")
    else:
        parts.append("<div><strong>Changes since last run:</strong> no earlier run to compare with.</div>")
    dast = run.get("dast")
    if isinstance(dast, dict) and dast:
        parts.append("<div><strong>Dynamic scan (ZAP)</strong></div>")
        rows = ['<table class="mini"><thead><tr><th>Repo</th><th>Mode</th><th>Service</th><th>Port</th>'
                '<th>Duration</th><th>URLs</th><th>Auth</th><th>Status</th><th>Artifact</th></tr></thead><tbody>']
        for repo, item in sorted(dast.items()):
            if not isinstance(item, dict):
                continue
            status = e(str(item.get("status") or ""))
            reason = e(str(item.get("reason") or ""))
            status_html = status + (" — " + reason if reason else "")
            artifact = str(item.get("artifact") or "")
            artifact_html = '<a href="%s">%s</a>' % (e(artifact), e(artifact)) if artifact else "—"
            rows.append(
                "<tr><td><code>%s</code></td><td>%s</td><td>%s</td><td>%s</td><td>%ss</td><td>%s</td>"
                "<td>%s</td><td>%s</td><td>%s</td></tr>" % (
                    e(str(repo)),
                    e(str(item.get("mode") or "")),
                    e(str(item.get("service") or "")),
                    e(str(item.get("port") if item.get("port") is not None else "")),
                    e(str(item.get("duration_seconds") or 0)),
                    e(str(item.get("urls_crawled") or 0)),
                    "yes" if item.get("auth_used") else "no",
                    status_html,
                    artifact_html,
                )
            )
        rows.append("</tbody></table>")
        parts.extend(rows)
    parts.append("</div>")
    return "\n".join(parts)


def _verdict_html(f):
    v = f.get("verdict")
    if not v:
        return ""
    d = f.get("verdict_detail") or {}
    text = {"confirmed": d.get("evidence"), "needs_validation": "blocker: %s" % (d.get("blocker") or ""),
            "rejected": d.get("reason")}[v]
    label = report_formats.VERDICT_LABEL[v] + (" (carried)" if f.get("carried") else "")
    return '<span class="verdict %s">%s — %s</span>' % (html.escape(v), html.escape(label), html.escape(str(text or ""))[:400])


def build_html(doc, config, results_dir, output_path, org, workspace="."):
    """Render the HTML report from the v2 document (the same data as security-report.json)."""
    team = config.get("team", "unknown")
    scan_time = doc.get("generated_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    findings = doc["findings"]
    active = [f for f in findings if f.get("verdict") != "rejected"]

    counts = doc["counts"]
    repos   = sorted(set(f["repo"] for f in findings))
    scanners = sorted(set(f["scanner"] for f in findings))
    types   = sorted(set(f["type"] for f in findings))
    total = sum(counts.values())

    # ── Summary cards ─────────────────────────────────────────────────────────
    def card(cls, count, label):
        return f'<div class="card {cls}"><div class="card-count">{count}</div><div class="card-label">{label}</div></div>'

    incomplete = any(r.get("status") != "completed" for r in (doc.get("run", {}).get("dast") or {}).values())
    if total == 0 and incomplete:
        cards_html = card("unknown", "—", "Scan incomplete")
    elif total == 0:
        cards_html = card("clean", "✅", "All Clean")
    else:
        cards_html = "".join([
            card("critical", counts["CRITICAL"], "Critical"),
            card("high",     counts["HIGH"],     "High"),
            card("medium",   counts["MEDIUM"],   "Medium"),
            card("low",      counts["LOW"],       "Low"),
            f'<div class="card" style="margin-left:auto"><div class="card-count" style="color:var(--text2)">{total}</div><div class="card-label">Total</div></div>',
        ])

    # ── Filter dropdowns ───────────────────────────────────────────────────────
    def options(items, label):
        opts = f'<option value="">{label}</option>'
        opts += "".join(f'<option value="{html.escape(i)}">{html.escape(i)}</option>' for i in items)
        return opts

    present = set(report_formats.effective_severity(f) for f in findings)
    sev_order_list = [s for s in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"] if s in present]

    filters_html = f"""
    <div class="filters">
      <label>Severity</label>
      <select id="f-sev">{options(sev_order_list, "All severities")}</select>
      <label>Repo</label>
      <select id="f-repo">{options(repos, "All repos")}</select>
      <label>Scanner</label>
      <select id="f-scan">{options(scanners, "All scanners")}</select>
      <label>Type</label>
      <select id="f-type">{options(types, "All types")}</select>
      <button class="btn-reset" onclick="resetFilters()">Reset</button>
      <span class="filter-count" id="visible-count">{len(findings)} findings</span>
    </div>"""

    # ── Table rows ─────────────────────────────────────────────────────────────
    rows_html = ""
    if not active:
        rows_html = '<tr><td colspan="7" class="empty">%s</td></tr>' % (
            "No findings reported — scan incomplete." if incomplete else "No active findings.")
    for f in sorted(findings, key=lambda x: (x.get("verdict") == "rejected",
                                             severity_order(report_formats.effective_severity(x)))):
        f = dict(f, workspace=workspace)
        sev   = report_formats.effective_severity(f)
        tool_sev = (f.get("severity") or "").upper()
        repo  = f["repo"]
        scan  = f["scanner"]
        ftype = f["type"]

        # Package cell
        pkg_parts = []
        if f.get("package"):
            pkg_parts.append(f'<div class="pkg-name">{html.escape(f["package"])}</div>')
        if f.get("installed_version"):
            pkg_parts.append(f'<div class="pkg-version">installed: {html.escape(f["installed_version"])}</div>')
        if f.get("fixed_version"):
            pkg_parts.append(f'<div class="pkg-fix">→ fix: {html.escape(f["fixed_version"])}</div>')
        pkg_html = "\n".join(pkg_parts) or '<span style="color:var(--text3)">—</span>'

        # File link cell (secret rows never carry code)
        file_html = file_link(f, org, repo) or '<span style="color:var(--text3)">—</span>'
        if f.get("code") and ftype != "secret":
            file_html += f'<div class="code-excerpt"><code>{html.escape(f["code"])}</code></div>'

        id_html = cve_link(f.get("rule_id"), f.get("url")) or '<span style="color:var(--text3)">—</span>'

        desc = html.escape((f.get("description") or "")[:200])
        title_txt = html.escape((f.get("title") or "")[:100])
        sev_extra = ""
        if f.get("change") == "new":
            sev_extra += '<br><span class="badge-new">NEW</span>'
        if sev != tool_sev:
            sev_extra += f'<span class="tool-sev">tool: {html.escape(tool_sev)}</span>'
        row_cls = ' class="dismissed"' if f.get("verdict") == "rejected" else ""

        rows_html += f"""
        <tr{row_cls} data-sev="{html.escape(sev)}" data-repo="{html.escape(repo)}" data-scan="{html.escape(scan)}" data-type="{html.escape(ftype)}">
          <td class="sev-col"><span class="badge {html.escape(sev)}">{html.escape(sev)}</span>{sev_extra}</td>
          <td class="repo-col"><code style="font-size:12px">{html.escape(repo)}</code></td>
          <td class="scanner-col"><span class="chip {html.escape(scan)}">{html.escape(scan)}</span></td>
          <td class="file-col">{file_html}</td>
          <td class="pkg-col">{pkg_html}</td>
          <td class="id-col">{id_html}</td>
          <td class="desc-col"><strong style="color:var(--text)">{title_txt}</strong><br><small>{desc}</small>{_verdict_html(f)}</td>
        </tr>"""

    # ── Render template ────────────────────────────────────────────────────────
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"Template not found: {TEMPLATE_PATH}")

    title = f"Security Scan — {html.escape(team)} / {html.escape(org)}"
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    # The template's header comment documents the placeholders; fill only the markup after it, or every row
    # (and its code excerpt) would also be written into that comment.
    cut = template.find("-->") + 3 if template.lstrip().startswith("<!DOCTYPE html>\n<!--") else 0
    head, page = template[:cut], template[cut:]
    page = (page
            .replace("{{TITLE}}",       title)
            .replace("{{TEAM}}",        html.escape(team))
            .replace("{{ORG}}",         html.escape(org))
            .replace("{{SCAN_TIME}}",   html.escape(scan_time))
            .replace("{{RESULTS_DIR}}", html.escape(str(results_dir)))
            .replace("{{REPO_COUNT}}",  str(len(doc.get("repos", []))))
            .replace("{{SCANNERS}}",    html.escape(", ".join(doc.get("scanners") or scanners) or "—"))
            .replace("{{TOTAL}}",       str(total))
            .replace("{{CARDS}}",       cards_html)
            .replace("{{RUNINFO}}",     _runinfo_html(doc))
            .replace("{{AUDIT}}",       audit_report.render_html(doc) + baseline.render_html(doc))
            .replace("{{FILTERS}}",     filters_html)
            .replace("{{ROWS}}",        rows_html))

    Path(output_path).write_text(head + page, encoding="utf-8")
    print(f"  📄 HTML report → {output_path}")
    return output_path


def write_reports(doc, config, out_dir, results_dir=None):
    """Write SUMMARY.md and security-report.{json (+ findings/ shards),md,html} for a report document, validate the JSON and return the paths.
    Used by this script and by triage.py apply (which regenerates the reports after verification)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    org = config.get("org", "unknown")
    run = doc.get("run") or {}
    workspace = run.get("repos_root") or run.get("workspace") or "."   # file links: <repos root>/<repo>/<file>
    paths = [out_dir / "security-report.md", out_dir / "security-report.json", out_dir / "security-report.html",
             out_dir / "SUMMARY.md"]
    report_store.save(doc, out_dir)
    paths[0].write_text(report_formats.render_markdown(doc), encoding="utf-8")
    build_html(doc, config, results_dir or out_dir, str(paths[2]), org, workspace)
    paths[3].write_text(report_formats.render_summary(doc), encoding="utf-8")
    errors = report_schema.validate(doc)
    if errors:
        sys.stderr.write("  warning: security-report.json failed validation:\n%s\n"
                         % "\n".join("    - " + e for e in errors[:20]))
    return paths, errors


# ─── Main ─────────────────────────────────────────────────────────────────────

def discover_repos(results_dir):
    """Repo result folders in a run folder (hidden folders and loose files are not repos)."""
    d = Path(results_dir)
    return sorted(x.name for x in d.iterdir() if x.is_dir() and not x.name.startswith(".")) if d.exists() else []


def relativize(findings, repos_root):
    """Repo findings with an absolute path inside their repo (Semgrep, OSV) get a repo-relative path, so file
    names and fingerprints do not depend on where the workspace sits on disk."""
    for f in findings:
        path = f.get("file") or ""
        if not os.path.isabs(path) or f.get("repo") in report_locate.HOST_REPO_LABELS:
            continue
        root = os.path.realpath(os.path.join(repos_root, f["repo"]))
        real = os.path.realpath(path)
        if real.startswith(root + os.sep):
            f["file"] = os.path.relpath(real, root).replace(os.sep, "/")


def scanner_coverage(results_dir, repos, profile="standard"):
    """{repo label: {scanner: mode}} for every scanner whose raw output exists — what actually ran per repo."""
    dast = load_dast_status(results_dir, repos)
    cov = {}
    for r in repos:
        d = Path(results_dir) / r
        ran = sorted({name for fname, name in report_model.RAW_FILES.items() if (d / fname).is_file()})
        modes = report_model.scanner_modes(ran, profile)
        if "osv" in modes:  # lockfile scan and SBOM fallback both report as "osv" but cover different inputs
            modes["osv"] = "+".join(m for m, f in (("lockfile", "osv.json"), ("sbom", "osv-sbom.json"))
                                    if (d / f).is_file())
        dast_row = dast.get(r) or {}
        dast_mode = str(dast_row.get("mode") or "")
        if "zap" in modes and not (dast_row.get("status") == "completed" and dast_mode in ("baseline", "full", "api")):
            modes.pop("zap", None)
        elif "zap" in modes:
            modes["zap"] = dast_mode
        cov[r] = modes
    return cov


def load_source_refs(results_dir):
    """{repo: {commit, dirty, branch}} from run-metadata.json (written by run-scan.sh), else None."""
    try:
        with open(Path(results_dir) / "run-metadata.json", encoding="utf-8") as fh:
            refs = json.load(fh).get("source_refs")
    except (OSError, ValueError, AttributeError):
        return None
    return refs if isinstance(refs, dict) and refs else None


def _as_int(value, default=0, minimum=0):
    try:
        num = int(value)
    except (TypeError, ValueError):
        num = default
    return num if num >= minimum else minimum


def _iso_seconds(started_at, ended_at):
    try:
        start = datetime.fromisoformat(str(started_at).replace("Z", "+00:00"))
        end = datetime.fromisoformat(str(ended_at).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return max(0, int((end - start).total_seconds()))


def load_dast_status(results_dir, repos):
    """{repo: status row} from dast-meta.json files in the run output."""
    out = {}
    for repo in repos:
        meta_path = Path(results_dir) / repo / "dast-meta.json"
        if not meta_path.is_file() and not meta_path.with_name("zap.json").exists():
            continue
        try:
            meta = json.loads(meta_path.read_text())
        except (ValueError, OSError):
            meta = {}
        if not isinstance(meta, dict):
            meta = {}
        row = {
            "mode": str(meta.get("mode") or ""),
            "service": str(meta.get("service") or ""),
            "port": _as_int(meta.get("port"), default=0, minimum=0),
            "duration_seconds": _as_int(meta.get("duration_seconds"), default=0, minimum=0),
            "urls_crawled": _as_int(meta.get("urls_crawled"), default=0, minimum=0),
            "auth_used": bool(meta.get("auth_used")),
            "status": str(meta.get("status") or "scanner error"),
        }
        if row["duration_seconds"] == 0:
            secs = _iso_seconds(meta.get("started_at"), meta.get("ended_at"))
            if secs is not None:
                row["duration_seconds"] = secs
        reason = str(meta.get("reason") or "").strip()
        if reason:
            row["reason"] = reason[:500]
        artifact = Path(results_dir) / repo / "zap.html"
        if row["status"] == "completed":
            try:
                validate_report(json.loads(meta_path.with_name("zap.json").read_text()),
                                "http://%s:%s" % (row["service"], row["port"]))
                if not row["urls_crawled"]:
                    raise ValueError("no observed target URLs")
                if not valid_html(artifact.read_text()):
                    raise ValueError("incomplete HTML")
                if row["mode"] not in ("baseline", "full", "api"):
                    raise ValueError("unknown scan mode")
            except (OSError, ValueError):
                row.update(status="scanner error", reason="Missing or invalid ZAP report")
        if artifact.is_file():
            row["artifact"] = "%s/zap.html" % repo
        out[repo] = row
    return out


def main():
    ap = argparse.ArgumentParser(description="Generate the security reports for one scan run")
    ap.add_argument("--results-dir", required=True,   help="Directory containing scanner outputs ({repo}/...)")
    ap.add_argument("--config",      required=True,   help="Path to repository.md config file")
    ap.add_argument("--out-dir",     default=None,    help="Write security-report.{md,json,html} here")
    ap.add_argument("--output",      default=None,    help="HTML-only output file (legacy)")
    ap.add_argument("--workspace",   default=".",     help="Workspace root for file links")
    ap.add_argument("--repos-root",  default=None,    help="Folder holding the scanned repos (default: --workspace)")
    ap.add_argument("--home",        default=None,    help="Home folder for host-mode (~/...) paths (default: $HOME)")
    ap.add_argument("--profile",     default="standard", choices=report_model.PROFILES, help="Scan profile")
    ap.add_argument("--since",       default=None,    help="Git ref the run was scoped to (partial run)")
    ap.add_argument("--changed-files", default=None,
                    help="JSON file {repo: [changed paths]} from run-scan.sh --since; findings elsewhere are dropped")
    ap.add_argument("--partial",     action="store_true", help="Scope was limited (--scanner/--repo): no 'fixed' list")
    ap.add_argument("--baseline", default=None,
                    help="Accepted-findings file (security-baseline.json): listed in their own section, not counted")
    ap.add_argument("--keep-verdicts", action="store_true",
                    help="Regenerating this run's own reports: keep the Phase 9 verdicts already in "
                         "<out-dir>/security-report.json (used after the deep audit finishes)")
    ap.add_argument("--previous",    default="auto",
                    help="Earlier run folder to compare with: auto (newest older security-run-* beside --out-dir), "
                         "a folder, or none")
    args = ap.parse_args()
    if not args.out_dir and not args.output:
        args.output = "security-report.html"

    config    = parse_config(args.config)
    team      = config.get("team", "unknown")
    org       = config.get("org", "unknown")
    workspace = os.path.abspath(args.workspace)
    repos_root = os.path.abspath(args.repos_root or args.workspace)
    home       = os.path.abspath(args.home or str(Path.home()))

    repos = discover_repos(args.results_dir)
    print(f"\n  Generating reports for team [{team}] / org [{org}]")
    print(f"  Repos found in results: {repos}")

    findings = collect_findings(args.results_dir, repos, workspace)
    audit_findings, audit_summaries = collect_audit(args.results_dir, repos, workspace)
    findings.extend(audit_findings)
    report_locate.apply(findings, repos_root, home)
    relativize(findings, repos_root)
    if args.changed_files:
        findings = report_scope.filter_changed(findings, report_scope.load_changed(args.changed_files))
    located = sum(1 for f in findings if f.get("line"))
    print(f"  Total findings parsed: {len(findings)} ({located} located to a line)")

    out_dir = Path(args.out_dir) if args.out_dir else Path(args.output).resolve().parent
    previous, previous_dir, previous_error = None, None, None
    if args.previous == "auto":
        previous, previous_dir, previous_error = report_model.find_previous(out_dir)
    elif args.previous != "none":
        previous_dir = Path(args.previous).resolve()
        try:
            previous = report_model.load_report(previous_dir)
        except report_store.ReportError as exc:
            previous_error = str(exc)
    if previous_error:
        sys.stderr.write("  warning: cannot compare with %s: %s\n" % (previous_dir, previous_error))
    if previous is not None:
        previous = dict(previous, run_dir=str(previous_dir))
        print(f"  Comparing with previous run: {previous_dir}")

    dast = load_dast_status(args.results_dir, repos)
    coverage = scanner_coverage(args.results_dir, repos, args.profile)
    for repo, summary in audit_summaries.items():
        if summary["valid"]:       # an unfinished or invalid audit did not review the code: it can fix nothing
            coverage.setdefault(repo, {})["audit"] = \
                report_model.scanner_modes(["audit"], summary.get("profile") or args.profile)["audit"]
    meta = {
        "team": team, "org": org, "config": os.path.abspath(args.config),
        "run_dir": str(out_dir.resolve()),
        "scanners": sorted({f["scanner"] for f in findings} | {s for v in coverage.values() for s in v}),
        "repos": list(repos),
        "skipped": [],
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "profile": args.profile, "since": args.since, "partial": args.partial,
        "coverage": coverage,
        "dast": dast,
        "baseline": baseline.load(args.baseline) if args.baseline else None,
        "audit": audit_report.build(audit_summaries),
        "source_refs": load_source_refs(args.results_dir),
    }
    doc = report_model.build_document(findings, meta, previous=previous)
    if args.keep_verdicts and args.out_dir:
        try:
            existing = report_model.load_report(out_dir)
        except report_store.ReportMissing:
            existing = None
        except report_store.ReportError as exc:
            sys.stderr.write("generate-report: cannot keep verdicts: %s\n" % exc)
            return 1
        report_model.keep_verdicts(doc, existing)
    doc["run"].update(workspace=workspace, repos_root=repos_root, home=home, previous_error=previous_error)

    outputs, errors = [], []
    if args.out_dir:
        outputs, errors = write_reports(doc, config, out_dir, args.results_dir)
    if args.output:
        outputs.append(Path(build_html(doc, config, args.results_dir, args.output, org, repos_root)))

    c = doc["counts"]
    v = doc["verification"]
    print(f"\n  Summary: CRITICAL={c['CRITICAL']} HIGH={c['HIGH']} MEDIUM={c['MEDIUM']} LOW={c['LOW']}")
    print(f"  Verification: {v['queued']} queued for review ({v['pending']} pending) — profile {args.profile}")
    for o in outputs:
        print(f"  Report:  {o}")
    return 1 if errors else 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # surface any failure to run-scan.sh, never a silent empty report
        sys.stderr.write("generate-report: failed: %s: %s\n" % (type(exc).__name__, exc))
        sys.exit(1)
