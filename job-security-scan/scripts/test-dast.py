#!/usr/bin/env python3
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
PARSE_CONFIG = SKILL_DIR / "scripts" / "parse-config.py"
DAST_PREFLIGHT = SKILL_DIR / "scripts" / "dast-preflight.py"
DAST_FIXTURES = SKILL_DIR / "tests" / "fixtures" / "dast"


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


class PreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("dast_preflight", str(DAST_PREFLIGHT))
        cls.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.mod)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.repo_root = self.tmp / "repo"
        self.repo_root.mkdir()

    def test_build_compose_override_resets_networks_and_ports(self):
        payload = self.mod.build_compose_override(
            {
                "app": {"image": "example/app", "ports": ["8080:80"], "networks": ["default", "other"]},
                "db": {"image": "postgres", "network_mode": "none", "ports": ["5432:5432"]},
                "sidecar": {"image": "redis", "network_mode": "service:app", "ports": ["6379:6379"]},
            },
            "scan-net",
        )
        override = json.loads(payload)
        self.assertEqual(override["networks"]["default"], {"external": True, "name": "scan-net"})
        self.assertEqual(override["services"]["app"]["ports"], [])
        self.assertEqual(override["services"]["app"]["networks"], ["default"])
        self.assertEqual(override["services"]["db"]["ports"], [])
        self.assertNotIn("networks", override["services"]["db"])
        self.assertEqual(override["services"]["sidecar"]["ports"], [])
        self.assertNotIn("networks", override["services"]["sidecar"])

    def safe_config(self):
        return {
            "services": {
                "app": {"image": "example/app", "networks": {"default": {}}, "expose": ["8080"]},
                "dep": {"image": "redis", "depends_on": ["app"], "networks": {"default": {}}},
            },
            "networks": {"default": {"external": True, "name": "scan-net"}, "unused": {}},
            "volumes": {},
        }

    def assert_unsafe_compose(self, service_patch=None, config_patch=None):
        config = self.safe_config()
        if service_patch:
            config["services"]["app"].update(service_patch)
        if config_patch:
            config_patch(config)
        with self.assertRaises(self.mod.UnsafeComposeError):
            self.mod.validate_compose_config(config, "scan-net", self.repo_root)

    def test_validate_compose_accepts_expose(self):
        self.mod.validate_compose_config(self.safe_config(), "scan-net", self.repo_root)

    def test_validate_compose_rejects_published_ports(self):
        self.assert_unsafe_compose({"ports": ["127.0.0.1:8080:8080"]})

    def test_validate_compose_rejects_extra_networks(self):
        self.assert_unsafe_compose({"networks": {"default": {}, "other": {}}})

    def test_validate_compose_rejects_wrong_default_network(self):
        self.assert_unsafe_compose(config_patch=lambda c: c["networks"].update({"default": {"external": True, "name": "other"}}))

    def test_validate_compose_rejects_network_mode_host_bridge_and_container(self):
        for mode in ("host", "bridge", "container:deadbeef"):
            with self.subTest(mode=mode):
                self.assert_unsafe_compose({"network_mode": mode})

    def test_validate_compose_allows_network_mode_none_and_service(self):
        config = self.safe_config()
        config["services"]["app"] = {"image": "example/app", "network_mode": "none", "ports": []}
        config["services"]["dep"] = {"image": "redis", "network_mode": "service:app", "ports": []}
        self.mod.validate_compose_config(config, "scan-net", self.repo_root)

    def test_validate_compose_rejects_external_links(self):
        self.assert_unsafe_compose({"external_links": ["db"]})

    def test_validate_compose_rejects_privileged(self):
        self.assert_unsafe_compose({"privileged": True})

    def test_validate_compose_rejects_host_pid_ipc_userns(self):
        for key in ("pid", "ipc", "userns_mode"):
            with self.subTest(key=key):
                self.assert_unsafe_compose({key: "host"})

    def test_validate_compose_rejects_cap_add_devices_device_rules_volumes_from(self):
        self.assert_unsafe_compose({"cap_add": ["NET_ADMIN"]})
        self.assert_unsafe_compose({"devices": ["/dev/net/tun:/dev/net/tun"]})
        self.assert_unsafe_compose({"device_cgroup_rules": ["c 1:3 mr"]})
        self.assert_unsafe_compose({"volumes_from": ["db"]})

    def test_validate_compose_rejects_external_or_explicitly_named_volumes(self):
        self.assert_unsafe_compose(config_patch=lambda c: c.update({"volumes": {"cache": {"external": True}}}))
        self.assert_unsafe_compose(config_patch=lambda c: c.update({"volumes": {"cache": {"name": "custom-cache"}}}))

    def test_validate_compose_rejects_docker_socket_mounts(self):
        self.assert_unsafe_compose({"volumes": ["/var/run/docker.sock:/var/run/docker.sock:ro"]})
        self.assert_unsafe_compose({"volumes": [{"type": "bind", "source": "/run/docker.sock", "target": "/run/docker.sock"}]})

    def test_validate_compose_rejects_outside_repo_bind_mounts(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        self.assert_unsafe_compose({"volumes": [str(outside) + ":/src:ro"]})

    def test_validate_compose_rejects_env_file_outside_repo(self):
        self.assert_unsafe_compose({"env_file": ["../outside.env"]})

    def test_validate_compose_rejects_build_paths_outside_repo(self):
        self.assert_unsafe_compose({"build": {"context": "../outside", "dockerfile": "Dockerfile"}})
        self.assert_unsafe_compose({"build": {"context": ".", "dockerfile": "../Dockerfile"}})

    def test_validate_compose_rejects_unsafe_depends_on_service(self):
        patches = [
            {"ports": ["8080:8080"]},
            {"network_mode": "host"},
            {"external_links": ["db"]},
            {"privileged": True},
            {"pid": "host"},
            {"ipc": "host"},
            {"userns_mode": "host"},
            {"cap_add": ["NET_ADMIN"]},
            {"devices": ["/dev/net/tun:/dev/net/tun"]},
            {"device_cgroup_rules": ["c 1:3 mr"]},
            {"volumes_from": ["app"]},
            {"env_file": ["../outside.env"]},
            {"build": {"context": "../outside", "dockerfile": "Dockerfile"}},
        ]
        for patch in patches:
            with self.subTest(patch=patch):
                config = self.safe_config()
                config["services"]["dep"].update(patch)
                with self.assertRaises(self.mod.UnsafeComposeError):
                    self.mod.validate_compose_config(config, "scan-net", self.repo_root)

    def test_validate_compose_rejects_unsafe_fixture(self):
        config = json.loads((DAST_FIXTURES / "compose-unsafe.json").read_text())
        with self.assertRaises(self.mod.UnsafeComposeError):
            self.mod.validate_compose_config(config, "scan-net", self.repo_root)

    def assert_unsafe_runtime(self, containers=None, network=None):
        records = containers or [
            {"Name": "/app", "HostConfig": {"PublishAllPorts": False}, "NetworkSettings": {"Ports": {}, "Networks": {"scan-net": {}}}}
        ]
        scan_network = network or {"Name": "scan-net", "Internal": True}
        with self.assertRaises(self.mod.UnsafeComposeError):
            self.mod.validate_runtime(records, scan_network, "scan-net")

    def test_validate_runtime_rejects_host_bindings(self):
        self.assert_unsafe_runtime(
            containers=[
                {
                    "Name": "/app",
                    "HostConfig": {"PublishAllPorts": False},
                    "NetworkSettings": {"Ports": {"8080/tcp": [{"HostIp": "127.0.0.1", "HostPort": "49152"}]}, "Networks": {"scan-net": {}}},
                }
            ]
        )

    def test_validate_runtime_rejects_publish_all_ports(self):
        self.assert_unsafe_runtime(
            containers=[
                {"Name": "/app", "HostConfig": {"PublishAllPorts": True}, "NetworkSettings": {"Ports": {}, "Networks": {"scan-net": {}}}}
            ]
        )

    def test_validate_runtime_rejects_extra_networks(self):
        self.assert_unsafe_runtime(
            containers=[
                {
                    "Name": "/app",
                    "HostConfig": {"PublishAllPorts": False},
                    "NetworkSettings": {"Ports": {}, "Networks": {"scan-net": {}, "bridge": {}}},
                }
            ]
        )

    def test_validate_runtime_rejects_non_internal_scan_network(self):
        self.assert_unsafe_runtime(network={"Name": "scan-net", "Internal": False})

    def test_validate_runtime_rejects_unsafe_fixture(self):
        records = json.loads((DAST_FIXTURES / "inspect-unsafe.json").read_text())
        with self.assertRaises(self.mod.UnsafeComposeError):
            self.mod.validate_runtime(records, {"Name": "scan-net", "Internal": True}, "scan-net")

    def test_redact_outputs_rewrites_json_and_html(self):
        auth = "Bearer top-secret-token"
        json_path = self.tmp / "artifact.json"
        html_path = self.tmp / "artifact.html"
        json_path.write_text((DAST_FIXTURES / "redact.json").read_text())
        html_path.write_text((DAST_FIXTURES / "redact.html").read_text())
        self.mod.redact_outputs([json_path, html_path], auth)
        self.assertNotIn(auth, json_path.read_text())
        self.assertNotIn(auth, html_path.read_text())
        self.assertIn("[REDACTED]", json_path.read_text())
        self.assertIn("[REDACTED]", html_path.read_text())

    def run_cli(self, *args, env=None):
        local_env = os.environ.copy()
        if env:
            local_env.update(env)
        return subprocess.run(
            [sys.executable, "-I", str(DAST_PREFLIGHT)] + list(args),
            capture_output=True,
            text=True,
            cwd=str(self.tmp),
            env=local_env,
        )

    def test_cli_override_check_config_check_runtime_and_redact(self):
        services_json = self.tmp / "services.json"
        services_json.write_text(json.dumps({"app": {"image": "example/app", "ports": ["8080:8080"], "networks": ["default"]}}))
        override_out = self.tmp / "override.json"
        r_override = self.run_cli("override", "--services-json", str(services_json), "--network", "scan-net", "--output", str(override_out))
        self.assertEqual(r_override.returncode, 0, r_override.stderr)
        override = json.loads(override_out.read_text())
        self.assertEqual(override["networks"]["default"]["name"], "scan-net")

        config = json.loads((DAST_FIXTURES / "compose-safe.json").read_text())
        config_path = self.tmp / "compose-safe.json"
        config_path.write_text(json.dumps(config))
        r_config = self.run_cli("check-config", "--input", str(config_path), "--network", "scan-net", "--repo-root", str(self.repo_root))
        self.assertEqual(r_config.returncode, 0, r_config.stderr)

        containers_path = self.tmp / "inspect-safe.json"
        network_path = self.tmp / "network-safe.json"
        containers_path.write_text((DAST_FIXTURES / "inspect-safe.json").read_text())
        network_path.write_text(json.dumps({"Name": "scan-net", "Internal": True}))
        r_runtime = self.run_cli("check-runtime", "--containers", str(containers_path), "--network-json", str(network_path), "--network", "scan-net")
        self.assertEqual(r_runtime.returncode, 0, r_runtime.stderr)

        report_json = self.tmp / "report.json"
        report_html = self.tmp / "report.html"
        report_json.write_text((DAST_FIXTURES / "inspect-safe.json").read_text().replace("scan-net", "Bearer value-123"))
        report_html.write_text("<html>Bearer value-123</html>")
        r_redact = self.run_cli(
            "redact",
            "--file",
            str(report_json),
            "--file",
            str(report_html),
            env={"JOB_SECURITY_SCAN_DAST_AUTH_VALUE": "Bearer value-123"},
        )
        self.assertEqual(r_redact.returncode, 0, r_redact.stderr)
        self.assertNotIn("Bearer value-123", report_json.read_text())
        self.assertNotIn("Bearer value-123", report_html.read_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
