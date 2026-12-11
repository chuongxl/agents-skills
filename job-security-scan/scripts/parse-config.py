#!/usr/bin/env python3
"""
parse-config.py — Parse repository.md frontmatter into shell-compatible output.

Usage:
  python3 parse-config.py <repository.md> [--key KEY]
  python3 parse-config.py <repository.md> --dast-json REPO --repo-path PATH

With no --key: prints all keys as shell export statements (source-able).
With --key KEY: prints only the value of that key (plain text, one item per line for lists).

Examples:
  source <(python3 scripts/parse-config.py assets/repository.md)
  REPOS=$(python3 scripts/parse-config.py assets/repository.md --key active-repos)
"""

import json
import re
import shlex
import sys
from pathlib import Path

# A repo name becomes a directory under monorepo-root and under the run folder: no separators, no '..',
# no leading '-' or '.', nothing a shell or Python string could misread.
REPO_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,99}$")

DAST_INT_FIELDS = {"port", "timeout-minutes"}
DAST_LIST_FIELDS = {"exclude-paths"}
DAST_ALLOWED_FIELDS = {
    "compose-file",
    "exclude-paths",
    "health-path",
    "openapi",
    "port",
    "service",
    "timeout-minutes",
}


def _clean_scalar(raw):
    value = raw.strip()
    value = re.sub(r"\s+#.*$", "", value).strip()
    return value.strip('"').strip("'").strip()


def _parse_inline_list(raw):
    text = _clean_scalar(raw)
    if not text.startswith("[") or not text.endswith("]"):
        raise ValueError("exclude-paths must be a YAML list")
    inner = text[1:-1].strip()
    if inner == "":
        return []
    out = []
    for item in inner.split(","):
        cleaned = _clean_scalar(item)
        if cleaned:
            out.append(cleaned)
    return out


def parse_frontmatter(filepath):
    with open(filepath, "r") as f:
        content = f.read()

    match = re.match(r"^---\n(.*?)\n---", content, re.DOTALL)
    if not match:
        raise ValueError("No YAML frontmatter found in %s" % filepath)

    yaml_text = match.group(1)

    data = {}
    current_key = None
    current_list = None
    in_repo_block = False
    current_repo = {}
    repos = []
    in_dast_block = False
    current_dast_list = None

    for raw_line in yaml_text.splitlines():
        line = raw_line.rstrip()
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue

        indent = len(line) - len(stripped)

        if in_dast_block and current_dast_list and indent == 8 and stripped.startswith("- "):
            current_repo["dast"][current_dast_list].append(_clean_scalar(stripped[2:]))
            continue

        if indent == 0 and ":" in line and not stripped.startswith("-"):
            if in_repo_block and current_repo:
                repos.append(current_repo)
                current_repo = {}
            in_repo_block = False
            in_dast_block = False
            current_dast_list = None

            key, _, val = line.partition(":")
            key = key.strip()
            val = _clean_scalar(val)
            if val == "":
                current_key = key
                current_list = []
            else:
                data[key] = val
                current_key = key
                current_list = None
            continue

        if indent == 2 and stripped.startswith("- ") and current_key and current_key != "repos":
            if current_list is not None:
                current_list.append(_clean_scalar(stripped[2:]))
                data[current_key] = current_list
            continue

        if indent == 2 and stripped.startswith("- name:") and current_key == "repos":
            if in_repo_block and current_repo:
                repos.append(current_repo)
            current_repo = {"name": _clean_scalar(stripped.split("name:", 1)[1])}
            in_repo_block = True
            in_dast_block = False
            current_dast_list = None
            continue

        if indent == 4 and in_repo_block and ":" in stripped:
            k, _, v_raw = stripped.partition(":")
            k = k.strip()
            v = _clean_scalar(v_raw)
            if k == "dast":
                if v != "":
                    raise ValueError("repo %s: dast must be a nested map" % current_repo.get("name", "<unknown>"))
                if "dast" in current_repo:
                    raise ValueError("repo %s: duplicate dast block" % current_repo.get("name", "<unknown>"))
                current_repo["dast"] = {}
                in_dast_block = True
                current_dast_list = None
                continue

            in_dast_block = False
            current_dast_list = None
            if v.lower() == "true":
                v = "true"
            elif v.lower() == "false":
                v = "false"
            current_repo[k] = v
            continue

        if indent == 6 and in_repo_block and in_dast_block and ":" in stripped:
            k, _, v_raw = stripped.partition(":")
            k = k.strip()
            v = _clean_scalar(v_raw)
            if k not in DAST_ALLOWED_FIELDS:
                raise ValueError("repo %s: unknown dast key %s" % (current_repo.get("name", "<unknown>"), k))
            if k in current_repo["dast"]:
                raise ValueError("repo %s: duplicate dast key %s" % (current_repo.get("name", "<unknown>"), k))
            if k in DAST_LIST_FIELDS:
                if v == "":
                    current_repo["dast"][k] = []
                    current_dast_list = k
                else:
                    current_repo["dast"][k] = _parse_inline_list(v)
                    current_dast_list = None
                continue

            current_dast_list = None
            if v == "":
                raise ValueError("repo %s: dast key %s requires a value" % (current_repo.get("name", "<unknown>"), k))
            if k in DAST_INT_FIELDS:
                try:
                    current_repo["dast"][k] = int(v)
                except ValueError:
                    raise ValueError("repo %s: dast key %s must be an integer" % (current_repo.get("name", "<unknown>"), k))
            else:
                current_repo["dast"][k] = v
            continue

        if in_dast_block and indent >= 6 and stripped:
            raise ValueError("repo %s: malformed dast configuration" % current_repo.get("name", "<unknown>"))

    if in_repo_block and current_repo:
        repos.append(current_repo)

    data["_repos"] = repos
    return data


def active_repos(data):
    return [r["name"] for r in data.get("_repos", []) if r.get("active") == "true"]


def dockerfile_repos(data):
    return [r["name"] for r in data.get("_repos", []) if r.get("active") == "true" and r.get("has-dockerfile") == "true"]


def dast_repos(data):
    return [r["name"] for r in data.get("_repos", []) if r.get("active") == "true" and isinstance(r.get("dast"), dict)]


def semgrep_rulesets(data):
    """Base rulesets plus any from the deprecated 'stack' field.

    Rulesets for the languages actually present in each repo are added at scan time by
    scripts/detect-ecosystems.py, so a repo needs no 'stack' entry.
    """
    stack_map = {
        "typescript": "p/typescript",
        "nodejs": "p/nodejs",
        "nestjs": "p/nestjs",
        "nextjs": "p/typescript",
    }
    stack = data.get("stack", [])
    rulesets = {stack_map[s] for s in stack if s in stack_map}
    rulesets.update(["p/owasp-top-ten", "p/secrets"])
    return sorted(rulesets)


def allowlist_paths(data):
    return data.get("secret-allowlist-paths", [])


def _validate_repo_local_path(repo_name, key, value, repo_path):
    raw = Path(value)
    if raw.is_absolute():
        raise ValueError("repo %s: dast %s path %r must be relative to --repo-path" % (repo_name, key, value))
    if ".." in raw.parts:
        raise ValueError("repo %s: dast %s path %r escapes --repo-path" % (repo_name, key, value))

    root = Path(repo_path).resolve()
    resolved = (root / raw).resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        raise ValueError("repo %s: dast %s path %r resolves outside --repo-path" % (repo_name, key, value))


def validate_dast(data, repo_path=None):
    for repo in data.get("_repos", []):
        repo_name = repo.get("name", "<unknown>")
        dast = repo.get("dast")
        if dast is None:
            continue
        if not isinstance(dast, dict):
            raise ValueError("repo %s: dast must be a map" % repo_name)

        if "compose-file" in dast and not dast.get("service"):
            raise ValueError("repo %s: dast.service is required when dast.compose-file is set" % repo_name)

        if "port" in dast and not (1 <= dast["port"] <= 65535):
            raise ValueError("repo %s: dast.port must be between 1 and 65535" % repo_name)

        health_path = dast.get("health-path", "/")
        if not health_path.startswith("/") or any(ch.isspace() for ch in health_path):
            raise ValueError("repo %s: dast.health-path must start with '/' and contain no whitespace" % repo_name)

        if repo_path:
            for path_key in ("compose-file", "openapi"):
                if path_key in dast:
                    _validate_repo_local_path(repo_name, path_key, dast[path_key], repo_path)


def _usage():
    return "Usage: parse-config.py <repository.md> [--key KEY] [--dast-json REPO --repo-path PATH]"


def _parse_args(argv):
    if len(argv) < 2:
        raise ValueError(_usage())

    filepath = argv[1]
    key_filter = None
    dast_repo = None
    repo_path = None

    i = 2
    while i < len(argv):
        arg = argv[i]
        if arg == "--key":
            if i + 1 >= len(argv):
                raise ValueError("--key requires a value")
            key_filter = argv[i + 1]
            i += 2
            continue
        if arg == "--dast-json":
            if i + 1 >= len(argv):
                raise ValueError("--dast-json requires a repo name")
            dast_repo = argv[i + 1]
            i += 2
            continue
        if arg == "--repo-path":
            if i + 1 >= len(argv):
                raise ValueError("--repo-path requires a path")
            repo_path = argv[i + 1]
            i += 2
            continue
        raise ValueError("Unknown argument: %s" % arg)

    if dast_repo and not repo_path:
        raise ValueError("--dast-json requires --repo-path")
    if dast_repo and key_filter:
        raise ValueError("--dast-json cannot be combined with --key")

    return filepath, key_filter, dast_repo, repo_path


if __name__ == "__main__":
    try:
        filepath, key_filter, dast_repo, repo_path = _parse_args(sys.argv)
        data = parse_frontmatter(filepath)

        bad = [r.get("name", "") for r in data.get("_repos", []) if not REPO_NAME_RE.match(r.get("name", ""))]
        if bad:
            raise ValueError("unsafe repo name(s) in %s: %s - a repo name may only use letters, digits, '.', '_' and '-', "
                             "and may not start with '.' or '-'."
                             % (filepath, ", ".join(repr(b) for b in bad)))

        validate_dast(data, repo_path=repo_path if dast_repo else None)

        for legacy, why in (("package-manager", "lockfiles are now detected automatically"),
                            ("stack", "Semgrep rulesets now follow the languages detected in each repo")):
            if legacy in data:
                print("WARNING: '%s' in %s is deprecated - %s. Remove it; support will be dropped in a future release."
                      % (legacy, filepath, why), file=sys.stderr)
        if "output-dir" in data and "cache-dir" not in data:
            print("WARNING: 'output-dir' in %s is deprecated - reports now go to security-run-<datetime>/ in the workspace "
                  "folder and this folder is only used for caches. Rename it to 'cache-dir' (or remove it to use "
                  "~/.cache/job-security-scan)." % filepath, file=sys.stderr)

        data["active-repos"] = active_repos(data)
        data["dockerfile-repos"] = dockerfile_repos(data)
        data["dast-repos"] = dast_repos(data)
        data["semgrep-rulesets"] = semgrep_rulesets(data)
        data["allowlist-paths"] = allowlist_paths(data)

        if dast_repo:
            match = next((r for r in data.get("_repos", []) if r.get("name") == dast_repo), None)
            if not match:
                raise ValueError("repo %s not found in %s" % (dast_repo, filepath))
            print(json.dumps(match.get("dast"), separators=(",", ":")))
            sys.exit(0)

        if key_filter:
            val = data.get(key_filter, "")
            if isinstance(val, list):
                print("\n".join(val))
            else:
                print(val)
        else:
            scalar_keys = ["team", "org", "monorepo-root", "ci-runner", "package-manager", "fail-on-severity",
                           "output-dir", "cache-dir"]
            list_keys = ["active-repos", "dockerfile-repos", "dast-repos", "semgrep-rulesets", "ci-branches",
                         "allowlist-paths"]

            for k in scalar_keys:
                v = data.get(k, "")
                shell_key = k.replace("-", "_").upper()
                print("export %s=%s" % (shell_key, shlex.quote(str(v))))

            for k in list_keys:
                v = data.get(k, [])
                shell_key = k.replace("-", "_").upper()
                if isinstance(v, list):
                    arr = " ".join(shlex.quote(str(x)) for x in v)
                    print("%s=(%s)" % (shell_key, arr))
    except ValueError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        sys.exit(1)
