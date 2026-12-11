#!/usr/bin/env python3
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
PARSE_CONFIG = SKILL_DIR / "scripts" / "parse-config.py"


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def write_config(self, body):
        path = self.tmp / "repository.md"
        path.write_text("---\n%s\n---\n" % body)
        return path

    def run_parse(self, body, *extra):
        cfg = self.write_config(body)
        return subprocess.run(
            [sys.executable, "-I", str(PARSE_CONFIG), str(cfg)] + list(extra),
            capture_output=True,
            text=True,
            cwd=str(self.tmp),
        )

    def test_valid_nested_dast_map_returns_typed_json(self):
        repo_root = self.tmp / "repo"
        repo_root.mkdir()
        (repo_root / "compose.yml").write_text("services: {}\n")
        (repo_root / "openapi.yaml").write_text("openapi: 3.0.0\n")
        r = self.run_parse(
            """team: t
repos:
  - name: svc
    active: true
    dast:
      compose-file: compose.yml
      service: app
      port: 8080
      timeout-minutes: 12
      openapi: openapi.yaml
      exclude-paths: [/health, /metrics]
""",
            "--dast-json",
            "svc",
            "--repo-path",
            str(repo_root),
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        payload = json.loads(r.stdout)
        self.assertEqual(payload["compose-file"], "compose.yml")
        self.assertEqual(payload["service"], "app")
        self.assertEqual(payload["port"], 8080)
        self.assertEqual(payload["timeout-minutes"], 12)
        self.assertEqual(payload["openapi"], "openapi.yaml")
        self.assertEqual(payload["exclude-paths"], ["/health", "/metrics"])

    def test_repo_without_dast_returns_null(self):
        repo_root = self.tmp / "repo"
        repo_root.mkdir()
        r = self.run_parse(
            "team: t\nrepos:\n  - name: svc\n    active: true",
            "--dast-json",
            "svc",
            "--repo-path",
            str(repo_root),
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "null")

    def test_shell_output_exports_dast_repos_and_key_mode(self):
        r = self.run_parse(
            """team: t
repos:
  - name: svc
    active: true
    dast:
      port: 8080
  - name: worker
    active: true
  - name: ignored
    active: false
    dast:
      port: 8081
"""
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DAST_REPOS=(svc)", r.stdout)

        key = self.run_parse(
            """team: t
repos:
  - name: svc
    active: true
    dast:
      port: 8080
  - name: worker
    active: true
""",
            "--key",
            "dast-repos",
        )
        self.assertEqual(key.returncode, 0, key.stderr)
        self.assertEqual(key.stdout.strip(), "svc")

    def test_compose_file_requires_service(self):
        repo_root = self.tmp / "repo"
        repo_root.mkdir()
        (repo_root / "compose.yml").write_text("services: {}\n")
        r = self.run_parse(
            """team: t
repos:
  - name: svc
    active: true
    dast:
      compose-file: compose.yml
""",
            "--dast-json",
            "svc",
            "--repo-path",
            str(repo_root),
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("service", r.stderr)

    def test_rejects_unknown_dast_field(self):
        repo_root = self.tmp / "repo"
        repo_root.mkdir()
        r = self.run_parse(
            """team: t
repos:
  - name: svc
    active: true
    dast:
      target-url: https://example.com
""",
            "--dast-json",
            "svc",
            "--repo-path",
            str(repo_root),
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("unknown dast key target-url", r.stderr)

    def test_port_must_be_integer_in_range(self):
        repo_root = self.tmp / "repo"
        repo_root.mkdir()
        for port in ("abc", "0", "65536"):
            with self.subTest(port=port):
                r = self.run_parse(
                    """team: t
repos:
  - name: svc
    active: true
    dast:
      port: %s
""" % port,
                    "--dast-json",
                    "svc",
                    "--repo-path",
                    str(repo_root),
                )
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("port", r.stderr)

    def test_rejects_parent_path_escape(self):
        repo_root = self.tmp / "repo"
        repo_root.mkdir()
        r = self.run_parse(
            """team: t
repos:
  - name: svc
    active: true
    dast:
      compose-file: ../compose.yml
      service: app
""",
            "--dast-json",
            "svc",
            "--repo-path",
            str(repo_root),
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--repo-path", r.stderr)

    def test_rejects_absolute_path(self):
        repo_root = self.tmp / "repo"
        repo_root.mkdir()
        absolute = str((self.tmp / "elsewhere" / "openapi.yaml").resolve())
        r = self.run_parse(
            """team: t
repos:
  - name: svc
    active: true
    dast:
      openapi: %s
""" % absolute,
            "--dast-json",
            "svc",
            "--repo-path",
            str(repo_root),
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--repo-path", r.stderr)

    def test_rejects_symlink_escape(self):
        repo_root = self.tmp / "repo"
        repo_root.mkdir()
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "openapi.yaml").write_text("openapi: 3.0.0\n")
        (repo_root / "spec-link.yaml").symlink_to(outside / "openapi.yaml")
        r = self.run_parse(
            """team: t
repos:
  - name: svc
    active: true
    dast:
      openapi: spec-link.yaml
""",
            "--dast-json",
            "svc",
            "--repo-path",
            str(repo_root),
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("outside", r.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
