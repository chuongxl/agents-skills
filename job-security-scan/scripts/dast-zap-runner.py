#!/usr/bin/env python3
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from dast_artifacts import clean_artifact, validate_report


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["--"]:
        args = args[1:]
    if not args:
        print("ZAP command is required", file=sys.stderr)
        return 2

    work = Path(os.environ.get("JOB_SECURITY_SCAN_DAST_WORK_DIR", "/zap/wrk"))
    parts = sys.stdin.buffer.read().split(b"\0")
    header = parts[0].decode("utf-8", "surrogateescape") if len(parts) > 0 else ""
    value_bytes = parts[1] if len(parts) > 1 else b""
    value = value_bytes.decode("utf-8", "surrogateescape")
    site = parts[2].decode("utf-8", "surrogateescape") if len(parts) > 2 else ""
    env = os.environ.copy()
    if header and value:
        env.update(
            {
                "ZAP_AUTH_HEADER": header,
                "ZAP_AUTH_HEADER_VALUE": value,
                "ZAP_AUTH_HEADER_SITE": site,
            }
        )

    raw = work / "zap-output.raw"
    result = {
        "zap_rc": 3,
        "redaction_ok": False,
        "report_exists": False,
        "urls_crawled": 0,
    }
    stage = "scan"
    try:
        with raw.open("wb") as output:
            result["zap_rc"] = subprocess.run(
                args,
                cwd=str(work),
                env=env,
                stdout=output,
                stderr=subprocess.STDOUT,
                timeout=int(os.environ.get("DAST_DEADLINE_SECONDS", "1200")),
            ).returncode

        replacements = (
            ("zap.json", "zap.json"),
            ("zap.html", "zap.html"),
            ("zap-output.raw", "zap-output.log"),
        )
        for source_name, dest_name in replacements:
            stage = dest_name
            source = work / source_name
            data = clean_artifact(source.read_bytes(), dest_name, value)
            temp = work / (dest_name + ".safe")
            temp.write_bytes(data)
            os.replace(str(temp), str(work / dest_name))
        raw.unlink(missing_ok=True)
        report = work / "zap.json"
        validate_report(json.loads(report.read_bytes()), os.environ.get("DAST_ORIGIN"))
        result["report_exists"] = True
        count_file = work / "urls-crawled.txt"
        stage = "coverage"
        result["urls_crawled"] = int(count_file.read_text(encoding="utf-8").strip())
        if result["urls_crawled"] < 1:
            raise ValueError("no observed target URLs")
        result["redaction_ok"] = True
    except Exception as exc:
        for name in ("zap.json", "zap.html", "zap-output.raw", "zap-output.log"):
            try:
                (work / name).unlink()
            except OSError:
                pass
        result["error"] = stage + ":" + type(exc).__name__
    finally:
        (work / "result.json").write_text(json.dumps(result), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
