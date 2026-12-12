#!/usr/bin/env python3
import argparse
import json
import os
import sys
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from dast_artifacts import clean_artifact

DOCKER_SOCKET_PATHS = {"/var/run/docker.sock", "/run/docker.sock"}


class UnsafeComposeError(ValueError):
    pass


def _service_network_names(networks):
    if networks is None:
        return []
    if isinstance(networks, dict):
        return list(networks.keys())
    if isinstance(networks, list):
        names = []
        for item in networks:
            if isinstance(item, str):
                names.append(item)
            elif isinstance(item, dict):
                names.extend(item.keys())
        return names
    return []


def _resolve_under_repo(path_value, repo_root, base_dir=None):
    if not isinstance(path_value, str) or not path_value.strip():
        raise UnsafeComposeError("path value must be a non-empty string")
    root = Path(repo_root).resolve()
    base = Path(base_dir).resolve() if base_dir else root
    candidate = Path(path_value).expanduser()
    resolved = candidate.resolve() if candidate.is_absolute() else (base / candidate).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise UnsafeComposeError("path resolves outside repo: %s" % path_value) from exc
    return resolved


def _is_path_like(source):
    if not isinstance(source, str):
        return False
    return source.startswith(("/", ".", "~")) or "/" in source


def _validate_build(service_name, build_cfg, repo_root):
    if isinstance(build_cfg, str):
        _resolve_under_repo(build_cfg, repo_root)
        return
    if not isinstance(build_cfg, dict):
        return
    context = build_cfg.get("context", ".")
    context_path = _resolve_under_repo(context, repo_root)
    dockerfile = build_cfg.get("dockerfile")
    if dockerfile:
        base = context_path if not Path(dockerfile).is_absolute() else repo_root
        _resolve_under_repo(dockerfile, repo_root, base_dir=base)


def _parse_mount_string(item):
    parts = item.split(":")
    if len(parts) == 1:
        return None, parts[0]
    return parts[0], parts[1]


def _validate_volume_mount(service_name, volume, repo_root):
    source = None
    target = None
    mount_type = None
    if isinstance(volume, str):
        source, target = _parse_mount_string(volume)
    elif isinstance(volume, dict):
        source = volume.get("source") or volume.get("src")
        target = volume.get("target") or volume.get("dst") or volume.get("destination")
        mount_type = volume.get("type")
    else:
        return

    if target in DOCKER_SOCKET_PATHS or source in DOCKER_SOCKET_PATHS:
        raise UnsafeComposeError("service %s mounts docker socket" % service_name)

    is_bind = mount_type == "bind" or _is_path_like(source)
    if is_bind and source:
        _resolve_under_repo(source, repo_root)


def _validate_env_file(service_name, env_file, repo_root):
    if env_file is None:
        return
    if isinstance(env_file, str):
        _resolve_under_repo(env_file, repo_root)
        return
    if isinstance(env_file, list):
        for item in env_file:
            _resolve_under_repo(item.get("path") if isinstance(item, dict) else item, repo_root)
        return
    raise UnsafeComposeError("invalid service env_file")


def build_compose_override(services: Dict[str, Dict[str, object]], network_name: str) -> str:
    override = {
        "services": {},
        "networks": {
            "default": {"external": True, "name": network_name},
        },
    }
    for service_name, service_cfg in services.items():
        service_cfg = service_cfg or {}
        entry = {"ports": []}
        mode = service_cfg.get("network_mode")
        if not (isinstance(mode, str) and (mode == "none" or mode.startswith("service:"))):
            entry["networks"] = ["default"]
        override["services"][service_name] = entry
    return json.dumps(override, indent=2, sort_keys=True)


def validate_source(config, repo_root):
    for name, cfg in (config.get("volumes") or {}).items():
        if cfg and ("name" in cfg or cfg.get("external")):
            raise UnsafeComposeError("explicit or external volume is not allowed")
    for name, service in config["services"].items():
        _validate_env_file(name, service.get("env_file"), repo_root)


def validate_compose_config(config: dict, network_name: str, repo_root: Path) -> None:
    services = config.get("services")
    if not isinstance(services, dict) or not services:
        raise UnsafeComposeError("services must be a non-empty object")

    networks = config.get("networks") or {}
    if not isinstance(networks, dict):
        raise UnsafeComposeError("networks must be an object")

    default_network = networks.get("default")
    if not isinstance(default_network, dict):
        raise UnsafeComposeError("default network mapping is required")
    if not default_network.get("external") or default_network.get("name") != network_name:
        raise UnsafeComposeError("default network must map to scan network")

    for name, net_cfg in networks.items():
        if not isinstance(net_cfg, dict):
            continue
        if name == "default":
            continue
        if net_cfg.get("external"):
            raise UnsafeComposeError("external network %s is not allowed" % name)

    volumes = config.get("volumes") or {}
    if not isinstance(volumes, dict):
        raise UnsafeComposeError("volumes must be an object")
    for name, volume_cfg in volumes.items():
        if not isinstance(volume_cfg, dict):
            continue
        if volume_cfg.get("external"):
            raise UnsafeComposeError("external volume %s is not allowed" % name)
        if "name" in volume_cfg and volume_cfg["name"] != "%s_%s" % (network_name, name):
            raise UnsafeComposeError("explicit volume name %s is not allowed" % name)

    for service_name, service in services.items():
        if not isinstance(service, dict):
            raise UnsafeComposeError("service %s must be an object" % service_name)
        mode = service.get("network_mode")
        allowed_network_mode = False
        if mode is not None:
            if mode == "none":
                allowed_network_mode = True
            elif isinstance(mode, str) and mode.startswith("service:"):
                target = mode.split(":", 1)[1]
                if target not in services:
                    raise UnsafeComposeError("service %s uses unknown service network_mode target" % service_name)
                allowed_network_mode = True
            else:
                raise UnsafeComposeError("service %s network_mode %r is not allowed" % (service_name, mode))

        if service.get("ports"):
            raise UnsafeComposeError("service %s publishes ports" % service_name)

        if not allowed_network_mode:
            names = _service_network_names(service.get("networks"))
            if names and set(names) != {"default"}:
                raise UnsafeComposeError("service %s is attached to disallowed networks" % service_name)

        if service.get("external_links"):
            raise UnsafeComposeError("service %s uses external_links" % service_name)
        if service.get("privileged"):
            raise UnsafeComposeError("service %s is privileged" % service_name)
        for field in ("pid", "ipc", "userns_mode"):
            if service.get(field) == "host":
                raise UnsafeComposeError("service %s uses host %s" % (service_name, field))
        if service.get("cap_add"):
            raise UnsafeComposeError("service %s adds capabilities" % service_name)
        if service.get("devices"):
            raise UnsafeComposeError("service %s adds devices" % service_name)
        if service.get("device_cgroup_rules"):
            raise UnsafeComposeError("service %s sets device cgroup rules" % service_name)
        if service.get("volumes_from"):
            raise UnsafeComposeError("service %s uses volumes_from" % service_name)

        for volume in service.get("volumes") or []:
            _validate_volume_mount(service_name, volume, repo_root)
        _validate_env_file(service_name, service.get("env_file"), repo_root)
        _validate_build(service_name, service.get("build"), repo_root)


def validate_runtime(containers: List[Dict[str, object]], scan_network: dict, network_name: str) -> None:
    if not isinstance(scan_network, dict) or not scan_network.get("Internal"):
        raise UnsafeComposeError("scan network must be internal")
    if scan_network.get("Name") not in (None, network_name):
        raise UnsafeComposeError("scan network name mismatch")

    for container in containers:
        name = container.get("Name", "<unknown>")
        host_cfg = container.get("HostConfig") or {}
        if host_cfg.get("PublishAllPorts"):
            raise UnsafeComposeError("container %s has PublishAllPorts enabled" % name)
        settings = container.get("NetworkSettings") or {}
        if any((host_cfg.get("PortBindings") or {}).values()) or any((settings.get("Ports") or {}).values()):
            raise UnsafeComposeError("container %s has host port bindings" % name)
        attached = ((container.get("NetworkSettings") or {}).get("Networks")) or {}
        network_keys = set(attached.keys())
        mode = host_cfg.get("NetworkMode") or ""
        if mode == "none":
            if network_keys in (set(), {"none"}):
                continue
            raise UnsafeComposeError("isolated container attached to a network")
        if mode.startswith("container:"):
            if not network_keys and any(other is not container and other.get("Id") == mode[10:] for other in containers):
                continue
            raise UnsafeComposeError("container shares an unknown network namespace")
        if mode not in ("", network_name) or network_keys != {network_name}:
            raise UnsafeComposeError("container %s is attached to disallowed networks" % name)


def redact_outputs(paths: List[Path], auth_value: str) -> None:
    if not auth_value:
        return
    for path in paths:
        p = Path(path)
        try:
            p.write_bytes(clean_artifact(p.read_bytes(), p.name, auth_value))
        except (ValueError, OSError):
            for artifact in paths:
                Path(artifact).unlink(missing_ok=True)
            raise


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _build_parser():
    parser = argparse.ArgumentParser(description="DAST preflight helpers")
    sub = parser.add_subparsers(dest="command", required=True)

    p_override = sub.add_parser("override")
    p_override.add_argument("--services-json", required=True)
    p_override.add_argument("--network", required=True)
    p_override.add_argument("--output", required=True)

    p_cfg = sub.add_parser("check-config")
    p_cfg.add_argument("--input", required=True)
    p_cfg.add_argument("--network", required=True)
    p_cfg.add_argument("--repo-root", required=True)
    sub.add_parser("source-services").add_argument("--repo-root", required=True)

    p_runtime = sub.add_parser("check-runtime")
    p_runtime.add_argument("--containers", required=True)
    p_runtime.add_argument("--network-json", required=True)
    p_runtime.add_argument("--network", required=True)

    p_redact = sub.add_parser("redact")
    p_redact.add_argument("--file", dest="files", action="append", required=True)
    sub.add_parser("redact-stream").add_argument("--artifact", default="log")
    return parser


def main(argv=None):
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "override":
            services = _read_json(args.services_json)
            output = build_compose_override(services, args.network)
            Path(args.output).write_text(output + "\n", encoding="utf-8")
            return 0
        if args.command == "check-config":
            config = json.load(sys.stdin) if args.input == "-" else _read_json(args.input)
            validate_compose_config(config, args.network, Path(args.repo_root))
            return 0
        if args.command == "source-services":
            config = json.load(sys.stdin)
            validate_source(config, Path(args.repo_root))
            print(json.dumps({k: {"network_mode": v.get("network_mode")} for k, v in config["services"].items()}))
            return 0
        if args.command == "check-runtime":
            containers = json.load(sys.stdin) if args.containers == "-" else _read_json(args.containers)
            network = _read_json(args.network_json)
            if isinstance(network, list):
                network = network[0] if network else {}
            validate_runtime(containers, network, args.network)
            return 0
        if args.command == "redact":
            auth_value = os.environ.get("JOB_SECURITY_SCAN_DAST_AUTH_VALUE", "")
            redact_outputs([Path(p) for p in args.files], auth_value)
            return 0
        if args.command == "redact-stream":
            auth_value = os.environ.get("JOB_SECURITY_SCAN_DAST_AUTH_VALUE", "")
            data = sys.stdin.buffer.read()
            sys.stdout.buffer.write(clean_artifact(data, args.artifact, auth_value))
            return 0
    except (UnsafeComposeError, ValueError, OSError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
