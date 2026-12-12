#!/usr/bin/env python3
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts" / "lib"))
PARSE_CONFIG = SKILL_DIR / "scripts" / "parse-config.py"
DAST_PREFLIGHT = SKILL_DIR / "scripts" / "dast-preflight.py"
DAST_ZAP_RUNNER = SKILL_DIR / "scripts" / "dast-zap-runner.py"
RUN_SCAN = SKILL_DIR / "scripts" / "run-scan.sh"
TRIAGE = SKILL_DIR / "scripts" / "triage.py"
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
      health-path: /ready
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
        self.assertEqual(payload["health-path"], "/ready")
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

    def test_expanded_volume_allowed_but_explicit_source_name_rejected(self):
        config = self.safe_config()
        config["volumes"] = {"cache": {"name": "scan-net_cache"}}
        self.mod.validate_compose_config(config, "scan-net", self.repo_root)
        with self.assertRaises(self.mod.UnsafeComposeError):
            self.mod.validate_source(config, self.repo_root)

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

    def test_namespace_and_hostconfig_ports(self):
        records = json.loads((DAST_FIXTURES / "inspect-safe.json").read_text())
        records[0]["Id"] = "app-id"
        records.extend([{"HostConfig": {"NetworkMode": "none"}, "NetworkSettings": {"Networks": {"none": {}}}},
                        {"HostConfig": {"NetworkMode": "container:app-id"}, "NetworkSettings": {"Networks": {}}}])
        network = {"Internal": True}
        self.mod.validate_runtime(records, network, "scan-net")
        for field, value in [("NetworkMode", "container:outsider"), ("PortBindings", {"80/tcp": [{}]})]:
            with self.subTest(field=field), self.assertRaises(self.mod.UnsafeComposeError):
                self.mod.validate_runtime(records[:-1] + [dict(records[-1], HostConfig={
                    **records[-1]["HostConfig"], field: value})], network, "scan-net")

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

    def test_serialized_and_nested_encoded_cookie_is_not_persisted(self):
        secret = 'session="a&b"'
        for ext, raw in [("json", json.dumps({"v": secret, "nested": "session=&quot;a&amp;b&quot;"})),
                         ("html", "<html>session=&#34;a&#38;b&#34;</html>")]:
            p = self.tmp / ("test." + ext)
            p.write_text(raw)
            self.mod.redact_outputs([p], secret)
            self.assertNotIn("session", p.read_text())

    def test_bad_json_redaction_discards_all_artifacts(self):
        paths = [self.tmp / "one.html", self.tmp / "bad.json"]
        for path in paths:
            path.write_text("<html>session=secret</html>")
        with self.assertRaises(ValueError):
            self.mod.redact_outputs(paths, "session=secret")
        self.assertFalse(any(p.exists() for p in paths))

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

    def test_cli_redact_stream_never_emits_auth_value(self):
        r = subprocess.run(
            [sys.executable, "-I", str(DAST_PREFLIGHT), "redact-stream"],
            input="before Bearer value-123 after",
            capture_output=True,
            text=True,
            cwd=str(self.tmp),
            env={**os.environ, "JOB_SECURITY_SCAN_DAST_AUTH_VALUE": "Bearer value-123"},
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, "before [REDACTED] after")


class ZapRunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)

    def test_redacts_before_exposing_artifacts_and_records_crawler_coverage(self):
        scan = self.tmp / "scan.py"
        scan.write_text(
            """import os
from pathlib import Path
secret = os.environ["ZAP_AUTH_HEADER_VALUE"]
Path("zap.json").write_text('{"site":[{"@name":"http://app:8080","alerts":[]}],"secret": "%s"}' % secret)
Path("zap.html").write_text("<html>%s</html>" % secret)
Path("urls-crawled.txt").write_text("7")
print(secret)
"""
        )
        r = subprocess.run(
            [sys.executable, "-I", str(DAST_ZAP_RUNNER), "--", sys.executable, str(scan)],
            input=b"Authorization\0Bearer secret-value\0app\0",
            capture_output=True,
            cwd=str(self.tmp),
            env={**os.environ, "JOB_SECURITY_SCAN_DAST_WORK_DIR": str(self.tmp)},
        )
        self.assertEqual(r.returncode, 0, r.stderr.decode())
        for name in ("zap.json", "zap.html", "zap-output.log"):
            text = (self.tmp / name).read_text()
            self.assertNotIn("Bearer secret-value", text)
            self.assertIn("[REDACTED]", text)
        result = json.loads((self.tmp / "result.json").read_text())
        self.assertTrue(result["redaction_ok"])
        self.assertEqual(result["urls_crawled"], 7)

    def test_deadline_kills_stalled_scan_without_publishing(self):
        started = time.monotonic()
        subprocess.run([sys.executable, "-I", str(DAST_ZAP_RUNNER), "--", sys.executable, "-c",
                        "import time; time.sleep(20)"], input=b"", check=True, timeout=5,
                       env={**os.environ, "JOB_SECURITY_SCAN_DAST_WORK_DIR": str(self.tmp),
                            "DAST_DEADLINE_SECONDS": "1"})
        self.assertLess(time.monotonic() - started, 5)
        result = json.loads((self.tmp / "result.json").read_text())
        self.assertEqual(result["error"], "scan:TimeoutExpired")
        self.assertFalse(result["redaction_ok"])
        self.assertFalse((self.tmp / "zap-output.log").exists())


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.repo = self.tmp / "svc"
        self.repo.mkdir()
        (self.repo / "compose.yml").write_text(
            "services:\n  app:\n    image: example/app\n    ports:\n      - 8080:8080\n"
        )
        self.config = self.tmp / "repository.md"
        self.fake_bin = self.tmp / "bin"
        self.fake_bin.mkdir()
        self.docker_log = self.tmp / "docker.jsonl"
        self.write_config(with_dast=True)
        self.write_fake_docker()
        self.write_fake_sleep()

    def write_config(self, with_dast=True):
        dast = """
    dast:
      compose-file: compose.yml
      service: app
      port: 8080
      timeout-minutes: 1
      exclude-paths: [/logout]
""" if with_dast else ""
        self.config.write_text(
            """---
team: test
org: example
monorepo-root: %s
repos:
  - name: svc
    active: true
    has-dockerfile: true
%s
---
""" % (self.tmp, dast)
        )

    def write_dockerfile_config(self):
        (self.repo / "Dockerfile").write_text("FROM scratch\n")
        self.config.write_text(
            """---
team: test
org: example
monorepo-root: %s
repos:
  - name: svc
    active: true
    has-dockerfile: true
    dast:
      port: 8080
---
""" % self.tmp
        )

    def write_openapi_config(self):
        (self.repo / "api.yaml").write_text("openapi: 3.0.0\n")
        self.config.write_text(
            """---
team: test
org: example
monorepo-root: %s
repos:
  - name: svc
    active: true
    has-dockerfile: true
    dast:
      compose-file: compose.yml
      service: app
      port: 8080
      openapi: api.yaml
---
""" % self.tmp
        )

    def write_health_config(self):
        self.config.write_text(
            """---
team: test
org: example
monorepo-root: %s
repos:
  - name: svc
    active: true
    has-dockerfile: true
    dast:
      compose-file: compose.yml
      service: app
      port: 8080
      health-path: /health/ready
---
""" % self.tmp
        )

    def write_failing_redactor_python(self):
        python = self.fake_bin / "python3"
        python.write_text(
            """#!/bin/sh
case "$*" in
  *dast-preflight.py*redact*) exit 9 ;;
esac
exec %s "$@"
""" % sys.executable
        )
        python.chmod(0o755)

    def write_fake_sleep(self):
        sleep = self.fake_bin / "sleep"
        sleep.write_text("#!/bin/sh\nexit 0\n")
        sleep.chmod(0o755)

    def write_fake_docker(self):
        docker = self.fake_bin / "docker"
        docker.write_text(
            """#!/usr/bin/env python3
import json
import os
import signal
import sys
import time
from pathlib import Path

args = sys.argv[1:]
base = Path(__file__).resolve().parent.parent
scenario_path = base / "fake-scenario"
scenario = scenario_path.read_text().strip() if scenario_path.exists() else "success"
log_path = base / "docker.jsonl"
project = args[args.index("-p") + 1] if "-p" in args else ""
record = {
    "args": args,
    "env": {
        key: os.environ.get(key)
        for key in (
            "HOST_SENTINEL",
            "JOB_SECURITY_SCAN_DAST_AUTH_HEADER",
            "JOB_SECURITY_SCAN_DAST_AUTH_VALUE",
        )
        if key in os.environ
    },
}
with log_path.open("a") as handle:
    handle.write(json.dumps(record) + "\\n")

def has(value):
    return value in args

if args[:3] == ["compose", "version", "--short"]:
    print("2.23.0" if scenario == "old-compose" else "2.24.4")
elif args[:2] == ["network", "create"]:
    (base / "fake-network").write_text(args[-1])
    print(args[-1])
elif args[:2] == ["network", "rm"]:
    pass
elif args[:2] == ["ps", "-aq"]:
    print("owned-container")
elif args[:2] in (["volume", "ls"], ["network", "ls"]):
    pass
elif args[:2] == ["network", "inspect"]:
    print(json.dumps([{"Name": args[-1], "Internal": True}]))
elif args and args[0] == "inspect":
    network = (base / "fake-network").read_text().strip()
    print(json.dumps([{
        "Name": "/app",
        "HostConfig": {"PublishAllPorts": False},
        "NetworkSettings": {"Ports": {}, "Networks": {network: {}}},
    }]))
elif args and args[0] == "compose" and has("config"):
    merged = args.count("-f") > 1
    override = Path(args[args.index("-f", args.index("-f") + 1) + 1]) if merged else None
    reset_ports = bool(override and "!reset" in override.read_text())
    config = {
        "services": {
            "app": {
                "image": "example/app",
                "ports": (
                    ["127.0.0.1:8080:8080"]
                    if not merged or scenario == "unsafe" or not reset_ports
                    else []
                ),
                "networks": {"default": {}},
            }
        },
        "networks": {
            "default": {
                "external": True,
                "name": project or "scan-net",
            }
        },
        "volumes": {},
    }
    if scenario == "outside-env":
        config["services"]["app"]["env_file"] = [{"path": "../outside.env"}]
    if scenario == "named-volume":
        config["volumes"] = {"cache": {"name": "unowned-volume"}}
    print(json.dumps(config))
elif args and args[0] == "compose" and has("ps"):
    print("container-app")
elif args and args[0] == "compose" and has("logs"):
    print("\\n".join("target log %d" % i for i in range(50)))
elif args and args[0] == "compose":
    pass
elif args and args[0] == "create":
    (base / "fake-container").mkdir(exist_ok=True)
    print("fake-zap-container")
elif args and args[0] == "start":
    pass
elif args and args[0] == "cp":
    source, destination = args[1], args[2]
    container = base / "fake-container"
    container.mkdir(exist_ok=True)
    if ":" not in source:
        (container / Path(destination.split(":", 1)[1]).name).write_bytes(Path(source).read_bytes())
elif args and args[0] == "exec":
    container = base / "fake-container"
    container.mkdir(exist_ok=True)
    if "-i" in args and 'umask 077; cat > "$1"' in args:
        destination = Path(args[-1]).name
        (container / destination).write_bytes(sys.stdin.buffer.read())
    elif "-i" in args and any(value.endswith("/dast-zap-runner.py") for value in args):
        secret_input = sys.stdin.buffer.read().split(b"\\0")
        secret = secret_input[1].decode(errors="ignore") if len(secret_input) > 1 else ""
        if scenario == "interrupt":
            (base / "scan-started").write_text("started")
            (container / "in-memory-secret").write_text(secret)
            time.sleep(30)
        zap_rc = 3 if scenario == "zap-error" else 0
        report_exists = scenario != "missing-report"
        if report_exists:
            redacted = "[REDACTED]" if secret else ""
            (container / "zap.json").write_text(json.dumps({"site": [{"@name":"http://app:8080", "alerts": []}], "echo": redacted}) + "\\n")
            (container / "zap.html").write_text("<html>%s</html>\\n" % redacted)
            (container / "zap-output.log").write_text(redacted + "\\n")
        (container / "result.json").write_text(json.dumps({
            "zap_rc": zap_rc,
            "redaction_ok": True,
            "report_exists": report_exists,
            "urls_crawled": 7 if scenario == "coverage" else 1,
        }))
    elif "cat" in args:
        name = Path(args[-1]).name
        path = container / name
        if not path.exists():
            sys.exit(1)
        sys.stdout.buffer.write(path.read_bytes())
elif args and args[0] == "run":
    if "curl" in args:
        print("503" if scenario == "timeout" else "200")
    elif any(name in args for name in ("zap-baseline.py", "zap-full-scan.py", "zap-api-scan.py")):
        mount = next((args[i + 1] for i, value in enumerate(args[:-1]) if value == "-v"), "")
        work = Path(mount.split(":", 1)[0]) if mount else None
        if work and scenario != "missing-report":
            secret = os.environ.get("ZAP_AUTH_HEADER_VALUE", "")
            (work / "zap.json").write_text(json.dumps({"site": [], "echo": secret}) + "\\n")
            (work / "zap.html").write_text("<html>%s</html>\\n" % secret)
            if scenario == "coverage":
                (work / "urls-crawled.txt").write_text("7\\n")
            print(secret, flush=True)
        if scenario == "interrupt":
            (base / "scan-started").write_text("started")
            time.sleep(30)
        sys.exit(3 if scenario == "zap-error" else 0)
elif args[:2] in (["rm", "-f"], ["image", "inspect"]):
    pass
"""
        )
        docker.chmod(0o755)

    def runner_env(self, scenario="success", include_docker=True, opt_in=True):
        (self.tmp / "fake-scenario").write_text(scenario)
        path_parts = [str(self.fake_bin)] if include_docker else []
        path_parts.extend(["/usr/bin", "/bin"])
        env = {
            "PATH": ":".join(path_parts),
            "HOME": str(self.tmp),
            "SECURITY_RUN_ROOT": str(self.tmp / "runs"),
            "JOB_SECURITY_SCAN_CACHE": str(self.tmp / "cache"),
            "HOST_SENTINEL": "must-not-reach-compose",
            "JOB_SECURITY_SCAN_DAST_AUTH_HEADER": "Authorization",
            "JOB_SECURITY_SCAN_DAST_AUTH_VALUE": "Bearer secret-value",
        }
        if opt_in:
            env["JOB_SECURITY_SCAN_DAST"] = "1"
        return env

    def run_scan(self, *args, scenario="success", include_docker=True, opt_in=True):
        env = self.runner_env(scenario, include_docker, opt_in)
        return subprocess.run(
            [
                "/bin/bash",
                str(RUN_SCAN),
                "--config",
                str(self.config),
                "--repo",
                "svc",
            ] + list(args),
            cwd=str(self.tmp),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def run_dir(self):
        runs = sorted((self.tmp / "runs").glob("security-run-*"))
        self.assertTrue(runs)
        return runs[-1]

    def metadata(self):
        return json.loads((self.run_dir() / "svc" / "dast-meta.json").read_text())

    def docker_records(self):
        if not self.docker_log.exists():
            return []
        return [json.loads(line) for line in self.docker_log.read_text().splitlines()]

    def assert_teardown(self):
        records = self.docker_records()
        self.assertTrue(any(r["args"][:2] == ["network", "rm"] for r in records), records)
        self.assertTrue(
            any(r["args"] and (r["args"][0] == "rm" or (r["args"][0] == "compose" and "down" in r["args"])) for r in records),
            records,
        )

    def test_missing_opt_in_records_status_without_starting_target(self):
        self.run_scan("--scanner", "dast", opt_in=False)
        self.assertEqual(self.metadata()["status"], "opt-in required")
        self.assertFalse(any("up" in r["args"] for r in self.docker_records()))

    def test_missing_docker_records_status_without_starting_target(self):
        self.run_scan("--scanner", "dast", include_docker=False)
        self.assertEqual(self.metadata()["status"], "docker missing")
        self.assertEqual(self.docker_records(), [])

    def test_old_compose_records_docker_missing_without_starting_target(self):
        self.run_scan("--scanner", "dast", scenario="old-compose")
        meta = self.metadata()
        self.assertEqual(meta["status"], "docker missing")
        self.assertEqual(meta["reason"], "compose >= 2.24.4 required")
        self.assertFalse(any("up" in r["args"] for r in self.docker_records()))

    def test_missing_config_records_status_without_starting_target(self):
        self.write_config(with_dast=False)
        self.run_scan("--scanner", "dast")
        self.assertEqual(self.metadata()["status"], "not configured")
        self.assertFalse(any("up" in r["args"] for r in self.docker_records()))

    def test_quick_all_records_not_scanned_without_starting_target(self):
        self.run_scan("--scanner", "all", "--profile", "quick")
        meta = self.metadata()
        self.assertEqual(meta["status"], "not scanned")
        self.assertEqual(meta["reason"], "quick profile")
        self.assertFalse(any("up" in r["args"] for r in self.docker_records()))

    def test_compose_uses_allowlisted_environment_and_unsafe_config_stops_before_up(self):
        self.run_scan("--scanner", "dast", scenario="unsafe")
        self.assertEqual(self.metadata()["status"], "unsafe compose")
        compose = [r for r in self.docker_records() if r["args"] and r["args"][0] == "compose"]
        self.assertTrue(compose)
        for record in compose:
            self.assertEqual(record["env"], {})
        self.assertFalse(any("up" in r["args"] for r in compose))
        self.assertFalse(any("down" in r["args"] or r["args"][:1] == ["rm"] for r in self.docker_records()))
        self.assertTrue(all("--no-env-resolution" in r["args"] for r in compose if "config" in r["args"]))

    def test_compose_override_resets_declared_ports_before_start(self):
        self.run_scan("--scanner", "dast")
        override = self.run_dir() / "svc" / "dast-compose.override.yml"
        self.assertIn("ports: !reset []", override.read_text())
        self.assertEqual(self.metadata()["status"], "completed")

    def test_source_refusal_never_resolves_env_or_tears_down_unowned_resources(self):
        for scenario in ("outside-env", "named-volume"):
            with self.subTest(scenario=scenario):
                self.run_scan("--scanner", "dast", scenario=scenario)
                self.assertEqual(self.metadata()["status"], "unsafe compose")
                args = [r["args"] for r in self.docker_records()]
                configs = [a for a in args if "config" in a]
                self.assertTrue(configs)
                self.assertTrue(all("--no-env-resolution" in a and a.count("-f") == 1 for a in configs))
                self.assertFalse(any("up" in a or "down" in a or a[:2] == ["volume", "rm"] for a in args))
                self.docker_log.unlink()

    def test_readiness_timeout_records_error_logs_and_tears_down(self):
        self.run_scan("--scanner", "dast", scenario="timeout")
        self.assertEqual(self.metadata()["status"], "app not ready")
        lines = (self.run_dir() / "svc" / "dast-target.log").read_text().splitlines()
        self.assertEqual(len(lines), 50)
        self.assert_teardown()

    def test_configured_health_path_is_used_for_readiness(self):
        self.write_health_config()
        self.run_scan("--scanner", "dast")
        probes = [r["args"] for r in self.docker_records() if "curl" in r["args"]]
        self.assertTrue(probes)
        self.assertEqual(probes[0][-1], "http://app:8080/health/ready")
        scan = next(r["args"] for r in self.docker_records() if "zap-baseline.py" in r["args"])
        self.assertEqual(scan[scan.index("-t") + 1], "http://app:8080/")

    def test_zap_exit_three_records_error_and_tears_down(self):
        self.run_scan("--scanner", "dast", scenario="zap-error")
        self.assertEqual(self.metadata()["status"], "scanner error")
        self.assert_teardown()

    def test_missing_zap_json_records_error_and_tears_down(self):
        self.run_scan("--scanner", "dast", scenario="missing-report")
        self.assertEqual(self.metadata()["status"], "scanner error")
        self.assert_teardown()

    def test_standard_and_deep_choose_expected_zap_commands(self):
        self.run_scan("--scanner", "dast", "--profile", "standard")
        self.assertTrue(any("zap-baseline.py" in r["args"] for r in self.docker_records()))
        shutil.rmtree(self.tmp / "runs")
        self.docker_log.unlink()
        self.run_scan("--scanner", "dast", "--profile", "deep")
        self.assertTrue(any("zap-full-scan.py" in r["args"] for r in self.docker_records()))

    def test_deep_openapi_uses_api_scan_and_copies_spec(self):
        self.write_openapi_config()
        self.run_scan("--scanner", "dast", "--profile", "deep")
        api_runs = [r["args"] for r in self.docker_records() if "zap-api-scan.py" in r["args"]]
        self.assertEqual(len(api_runs), 1)
        self.assertIn("openapi", api_runs[0])
        self.assertIn("-T", api_runs[0])
        self.assertNotIn("-m", api_runs[0])
        self.assertEqual((self.run_dir() / "svc" / "openapi.yaml").read_text(), "openapi: 3.0.0\n")
        self.assertEqual((self.tmp / "fake-container" / "openapi.yaml").read_text(), "openapi: 3.0.0\n")
        self.assertFalse(any(r["args"] and r["args"][0] == "cp" for r in self.docker_records()))
        self.assertEqual(self.metadata()["mode"], "api")

    def test_dockerfile_target_uses_its_container_name_for_readiness(self):
        self.write_dockerfile_config()
        self.run_scan("--scanner", "dast")
        probes = [r["args"] for r in self.docker_records() if "curl" in r["args"]]
        self.assertTrue(probes)
        self.assertRegex(probes[0][-1], r"http://jss-dast-.+-target:8080/")

    def test_explicit_dast_runs_with_quick_profile(self):
        self.run_scan("--scanner", "dast", "--profile", "quick")
        self.assertEqual(self.metadata()["status"], "completed")
        self.assertTrue(any("zap-baseline.py" in r["args"] for r in self.docker_records()))

    def test_auth_value_is_redacted_and_never_appears_in_docker_arguments(self):
        self.run_scan("--scanner", "dast")
        out = self.run_dir() / "svc"
        for name in ("zap.json", "zap.html", "zap-output.log"):
            text = (out / name).read_text()
            self.assertNotIn("Bearer secret-value", text)
            self.assertIn("[REDACTED]", text)
        for record in self.docker_records():
            self.assertNotIn("Bearer secret-value", record["args"])

    def test_redactor_failure_records_scanner_error_without_persisted_artifacts(self):
        self.write_failing_redactor_python()
        self.run_scan("--scanner", "dast")
        self.assertEqual(self.metadata()["status"], "scanner error")
        out = self.run_dir() / "svc"
        self.assertFalse((out / "zap.json").exists())
        self.assertFalse((out / "zap.html").exists())
        self.assertFalse((out / "zap-output.log").exists())

    def test_clean_scan_records_crawled_url_count(self):
        self.run_scan("--scanner", "dast", scenario="coverage")
        self.assertEqual(self.metadata()["urls_crawled"], 7)

    def test_interrupt_records_error_and_tears_down(self):
        env = self.runner_env("interrupt")
        proc = subprocess.Popen(
            [
                "/bin/bash",
                str(RUN_SCAN),
                "--config",
                str(self.config),
                "--repo",
                "svc",
                "--scanner",
                "dast",
            ],
            cwd=str(self.tmp),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        marker = self.tmp / "scan-started"
        for _ in range(100):
            if marker.exists():
                break
            time.sleep(0.05)
        self.assertTrue(marker.exists())
        os.killpg(proc.pid, signal.SIGINT)
        proc.communicate(timeout=10)
        self.assertEqual(self.metadata()["status"], "scanner error")
        out = self.run_dir() / "svc"
        for name in ("zap.json", "zap.html", "zap-output.log"):
            path = out / name
            if path.exists():
                self.assertNotIn("Bearer secret-value", path.read_text())
        self.assert_teardown()

    def test_sigkill_cannot_leave_auth_value_in_persisted_artifacts(self):
        env = self.runner_env("interrupt")
        proc = subprocess.Popen(
            [
                "/bin/bash",
                str(RUN_SCAN),
                "--config",
                str(self.config),
                "--repo",
                "svc",
                "--scanner",
                "dast",
            ],
            cwd=str(self.tmp),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        marker = self.tmp / "scan-started"
        for _ in range(100):
            if marker.exists():
                break
            time.sleep(0.05)
        self.assertTrue(marker.exists())
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate(timeout=10)
        out = self.run_dir() / "svc"
        for path in out.glob("zap*"):
            if path.is_file():
                self.assertNotIn("Bearer secret-value", path.read_text(errors="ignore"))


class ReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gen_spec = importlib.util.spec_from_file_location("generate_report", str(SKILL_DIR / "scripts" / "generate-report.py"))
        cls.generate_report = importlib.util.module_from_spec(gen_spec)
        gen_spec.loader.exec_module(cls.generate_report)
        import report_model
        cls.report_model = report_model

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.results = self.tmp / "results"

    def write_dast_meta(self, repo, status, mode="baseline", reason=None, with_zap=False):
        out = self.results / repo
        out.mkdir(parents=True, exist_ok=True)
        payload = {
            "mode": mode,
            "service": "app",
            "port": 8080,
            "started_at": "2026-12-11T00:00:00Z",
            "ended_at": "2026-12-11T00:00:06Z",
            "urls_crawled": 7 if status == "completed" else 0,
            "auth_used": status == "completed",
            "status": status,
        }
        if reason:
            payload["reason"] = reason
        (out / "dast-meta.json").write_text(json.dumps(payload))
        if with_zap:
            (out / "zap.json").write_text('{"site":[{"@name":"http://app:8080","alerts":[]}]}')
            (out / "zap.html").write_text("<html>zap</html>\n")

    def test_scanner_coverage_uses_completed_dast_meta_only(self):
        status_repos = {
            "svc-not-configured": ("not configured", "baseline"),
            "svc-opt-in": ("opt-in required", "baseline"),
            "svc-docker-missing": ("docker missing", "baseline"),
            "svc-unsafe": ("unsafe compose", "baseline"),
            "svc-not-ready": ("app not ready", "baseline"),
            "svc-scanner-error": ("scanner error", "baseline"),
            "svc-not-scanned": ("not scanned", "baseline"),
            "svc-completed-baseline": ("completed", "baseline"),
            "svc-completed-full": ("completed", "full"),
            "svc-completed-api": ("completed", "api"),
        }
        for repo, (status, mode) in status_repos.items():
            self.write_dast_meta(repo, status=status, mode=mode, reason="x", with_zap=True)

        coverage = self.generate_report.scanner_coverage(str(self.results), sorted(status_repos), profile="standard")
        for repo, (status, mode) in status_repos.items():
            if status == "completed":
                self.assertEqual(coverage[repo].get("zap"), mode)
            else:
                self.assertNotIn("zap", coverage[repo], (repo, coverage[repo]))

    def test_malformed_report_never_contributes_coverage(self):
        for name, value in [("zap.json", "{"), ("zap.json", '{"site":[]}'), ("zap.json", '{"site":[{}]}'),
                            ("zap.json", '{"site":[{"@name":"http://other:8080","alerts":[]}]}'), ("zap.html", "<html>")]:
            with self.subTest(value=value):
                self.write_dast_meta("svc", "completed", with_zap=True)
                (self.results / "svc" / name).write_text(value)
                self.assertNotIn("zap", self.generate_report.scanner_coverage(self.results, ["svc"])["svc"])
                self.assertEqual(self.generate_report.load_dast_status(self.results, ["svc"])["svc"]["status"],
                                 "scanner error")

    def test_non_completed_dast_does_not_mark_previous_zap_finding_fixed(self):
        repo = "svc"
        self.write_dast_meta(repo, status="app not ready", mode="full", reason="readiness probe timed out", with_zap=True)
        coverage = self.generate_report.scanner_coverage(str(self.results), [repo], profile="deep")
        previous_meta = {
            "team": "t",
            "org": "o",
            "config": "repository.md",
            "run_dir": str(self.tmp / "security-run-prev"),
            "scanners": ["zap"],
            "repos": [repo],
            "skipped": [],
            "generated_at": "2026-12-11T00:00:00Z",
            "coverage": {repo: {"zap": "full"}},
        }
        previous_finding = {
            "repo": repo,
            "scanner": "zap",
            "type": "dast",
            "severity": "HIGH",
            "file": "GET /api/users/{num}",
            "line": 0,
            "code": "",
            "package": "",
            "installed_version": "",
            "fixed_version": "",
            "rule_id": "ZAP-10010",
            "title": "SQL Injection",
            "description": "",
            "url": "",
            "http": {"method": "GET", "path": "/api/users/{num}", "param": "id", "cwe": 89, "wasc": 19, "instance_count": 1},
        }
        previous = self.report_model.build_document([previous_finding], previous_meta)
        current_meta = dict(previous_meta, run_dir=str(self.tmp / "security-run-now"), coverage=coverage)
        doc = self.report_model.build_document([], current_meta, previous=previous)
        self.assertEqual(doc["fixed"], [])


class ParserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gen_spec = importlib.util.spec_from_file_location("generate_report", str(SKILL_DIR / "scripts" / "generate-report.py"))
        cls.generate_report = importlib.util.module_from_spec(gen_spec)
        gen_spec.loader.exec_module(cls.generate_report)
        import report_model
        import report_schema
        cls.report_model = report_model
        cls.report_schema = report_schema
        cls.fixture = json.loads((SKILL_DIR / "tests" / "fixtures" / "payloads" / "zap-baseline.json").read_text())

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.results = self.tmp / "results"
        self.repo = "svc"

    def write_payload(self, payload):
        out = self.results / self.repo
        out.mkdir(parents=True, exist_ok=True)
        (out / "zap.json").write_text(json.dumps(payload) + "\n")

    def parse(self, payload):
        self.write_payload(payload)
        return self.generate_report.parse_zap(self.repo, str(self.results), str(self.tmp))

    def _dast_meta(self, baseline=None):
        return {
            "team": "t",
            "org": "o",
            "config": "repository.md",
            "run_dir": str(self.tmp / "security-run-1"),
            "scanners": ["zap"],
            "repos": [self.repo],
            "skipped": [],
            "generated_at": "2026-12-11T00:00:00Z",
            "coverage": {self.repo: ["zap"]},
            "baseline": baseline,
        }

    def test_parse_zap_normalizes_dast_findings(self):
        rows = self.parse(self.fixture)
        self.assertEqual(len(rows), 5)
        by_rule = {f["rule_id"]: f for f in rows}

        self.assertEqual(by_rule["ZAP-10010"]["severity"], "HIGH")
        self.assertEqual(by_rule["ZAP-10011"]["severity"], "MEDIUM")
        self.assertEqual(by_rule["ZAP-10012"]["severity"], "LOW")
        self.assertEqual(by_rule["ZAP-10013"]["severity"], "INFO")
        self.assertEqual(by_rule["ZAP-10014"]["severity"], "MEDIUM")

        sql = by_rule["ZAP-10010"]
        self.assertEqual(sql["scanner"], "zap")
        self.assertEqual(sql["type"], "dast")
        self.assertEqual(sql["line"], 0)
        self.assertEqual(sql["file"], "GET /api/users/{id}")
        self.assertEqual(sql["http"]["path"], "/api/users/{id}")
        self.assertIn("Use parameterized queries.", sql["description"])
        self.assertIn("Possible SQL injection", sql["description"])
        self.assertEqual(sql["url"], "https://www.zaproxy.org/docs/alerts/10010/")
        self.assertIn(sql, self.generate_report.report_scope.filter_changed(rows, {self.repo: {"README.md"}}))
        self.assertEqual(sql["http"]["method"], "GET")
        self.assertEqual(sql["http"]["param"], "id")
        self.assertEqual(sql["http"]["instance_count"], 2)
        self.assertNotIn("token", sql["file"].lower())
        self.assertNotIn("False Positive", "\n".join(f["title"] for f in rows))

        uuid_row = by_rule["ZAP-10011"]
        self.assertEqual(uuid_row["file"], "POST /api/orders/{id}/confirm")
        hex_row = by_rule["ZAP-10012"]
        self.assertEqual(hex_row["file"], "GET /api/download/{id}/file")

    def test_capped_title_and_text_low_confidence(self):
        fixture = json.loads(json.dumps(self.fixture))
        alert = fixture["site"][0]["alerts"][0]
        alert.update(alert="Missing header " * 20, confidence="Low")
        finding = self.parse(fixture)[0]
        self.assertLessEqual(len(finding["title"]), 120)
        self.assertEqual(finding["severity"], "MEDIUM")

    def test_parse_zap_sanitizes_and_truncates_code(self):
        rows = self.parse(self.fixture)
        sql = [r for r in rows if r["rule_id"] == "ZAP-10010"][0]
        self.assertLessEqual(len(sql["code"]), 120)
        self.assertEqual(sql["code"], "Database error near token=*** and ***")
        self.assertNotIn("Bearer secret-value", sql["code"])
        self.assertNotIn("Possible SQL injection was detected on user lookup.", sql["code"])
        self.assertNotIn("Use parameterized queries.", sql["code"])

    def test_dast_fingerprint_ignores_evidence_text(self):
        base = json.loads(json.dumps(self.fixture))
        changed = json.loads(json.dumps(self.fixture))
        changed["site"][0]["alerts"][0]["instances"][0]["evidence"] = "completely different details"
        first = [f for f in self.parse(base) if f["rule_id"] == "ZAP-10010"][0]
        second = [f for f in self.parse(changed) if f["rule_id"] == "ZAP-10010"][0]
        self.assertEqual(self.report_model.fingerprint(first), self.report_model.fingerprint(second))

    def test_baseline_accepts_dast_by_fingerprint(self):
        finding = [f for f in self.parse(self.fixture) if f["rule_id"] == "ZAP-10010"][0]
        fp = self.report_model.fingerprint(finding)
        baseline = {
            "path": "security-baseline.json",
            "active": {fp: {"fingerprint": fp, "reason": "accepted"}},
            "expired": [],
            "invalid": [],
        }
        doc = self.report_model.build_document([finding], self._dast_meta(baseline=baseline))
        self.assertEqual(doc["findings"], [])
        self.assertEqual(doc["baseline"]["accepted"][0]["fingerprint"], fp)

    def test_report_schema_accepts_dast_line_zero_http(self):
        finding = [f for f in self.parse(self.fixture) if f["rule_id"] == "ZAP-10010"][0]
        doc = self.report_model.build_document([finding], self._dast_meta())
        self.assertEqual(self.report_schema.validate(doc), [])


class VerificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import report_model
        import report_store
        cls.report_model = report_model
        cls.report_store = report_store

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.ws = self.tmp / "ws"
        self.ws.mkdir()

    def dast(self, severity, rule_id, method, path, param, code):
        return {
            "repo": "svc",
            "scanner": "zap",
            "type": "dast",
            "severity": severity,
            "file": "%s %s" % (method, path),
            "line": 0,
            "code": code,
            "package": "",
            "installed_version": "",
            "fixed_version": "",
            "rule_id": rule_id,
            "title": rule_id,
            "description": "",
            "url": "",
            "http": {
                "method": method,
                "path": path,
                "param": param,
                "cwe": 693,
                "wasc": 15,
                "instance_count": 1,
            },
        }

    def make_run(self, profile, findings, name):
        run_dir = self.ws / name
        meta = {
            "team": "t",
            "org": "o",
            "config": "repository.md",
            "run_dir": str(run_dir),
            "scanners": ["zap"],
            "repos": ["svc"],
            "skipped": [],
            "generated_at": "2026-12-11T00:00:00Z",
            "profile": profile,
            "since": None,
            "coverage": {"svc": {"zap": "baseline"}},
        }
        doc = self.report_model.build_document(findings, meta)
        self.report_store.save(doc, run_dir)
        return run_dir

    def queue(self, run_dir):
        result = subprocess.run(
            [sys.executable, "-I", str(TRIAGE), "queue", str(run_dir), "--all"],
            capture_output=True,
            text=True,
            cwd=str(self.tmp),
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        index = json.loads((run_dir / "triage" / "queue-index.json").read_text())
        by_batch = {}
        for entry in index["items"]:
            by_batch.setdefault(entry["batch"], []).append(entry["fingerprint"])
        items = []
        for batch, fps in sorted(by_batch.items()):
            batch_items = {
                item["fingerprint"]: item
                for item in json.loads((run_dir / "triage" / batch).read_text())["items"]
            }
            items.extend(batch_items[fp] for fp in fps)
        return items

    def test_queue_keeps_http_and_profile_thresholds_for_dast(self):
        findings = [
            self.dast("HIGH", "ZAP-10010", "GET", "/api/users/{num}", "id", "DB error token=***"),
            self.dast("MEDIUM", "ZAP-10011", "POST", "/api/orders/{uuid}/confirm", "orderId", "Validation failed"),
            self.dast("LOW", "ZAP-10012", "GET", "/api/debug", "", "debug stack trace"),
        ]
        standard = self.queue(self.make_run("standard", findings, "security-run-std"))
        self.assertEqual([item["rule_id"] for item in standard], ["ZAP-10010"])
        self.assertEqual(standard[0].get("http"), findings[0]["http"])

        deep = self.queue(self.make_run("deep", findings, "security-run-deep"))
        self.assertEqual(sorted(item["rule_id"] for item in deep), ["ZAP-10010", "ZAP-10011"])

    def test_active_routes_do_not_share_verdict(self):
        findings = [self.dast("HIGH", "ZAP-40018", "GET", path, "id", "sample")
                    for path in ("/users", "/invoices")]
        queued = self.queue(self.make_run("standard", findings, "security-run-active"))
        self.assertEqual(len(queued), 2)
        self.assertTrue(all("group" not in item for item in queued))

    def test_queue_groups_passive_dast_and_keeps_all_routes_params_and_evidence(self):
        import sanitize

        findings = [
            self.dast("MEDIUM", "ZAP-10015", "GET", "/api/users/{num}", "id",
                      "Missing header for user lookup token=Bearer secret-token-12345678"),
            self.dast("MEDIUM", "ZAP-10015", "POST", "/api/orders/{uuid}", "orderId",
                      "Missing header for order update key=abc12345678901234567890123456789012345"),
            self.dast("MEDIUM", "ZAP-10015", "GET", "/api/invoices/{num}", "invoiceId",
                      "Missing header for invoice list ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456"),
        ]
        run_dir = self.make_run("deep", findings, "security-run-grouped")
        queued = self.queue(run_dir)
        self.assertEqual(len(queued), 1)
        item = queued[0]
        self.assertEqual(item["rule_id"], "ZAP-10015")
        self.assertEqual(item.get("group", {}).get("size"), 3)
        expected = sorted(f["fingerprint"] for f in self.report_store.load_full(run_dir)["findings"])
        self.assertEqual(sorted(item["group"]["fingerprints"]), expected)
        locations = item["group"]["locations"]
        self.assertEqual(len(locations), 3)
        self.assertEqual(sorted((loc["http"]["path"], loc["http"]["param"]) for loc in locations),
                         sorted((f["http"]["path"], f["http"]["param"]) for f in findings))
        self.assertIn(item["code"], [sanitize.redact(f["code"]) for f in findings])
        self.assertEqual(sorted(loc["code"] for loc in locations),
                         sorted(sanitize.redact(f["code"]) for f in findings))
        queue_text = json.dumps(item)
        self.assertNotIn("secret-token-12345678", queue_text)
        self.assertNotIn("abc12345678901234567890123456789012345", queue_text)
        self.assertNotIn("ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ123456", queue_text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
