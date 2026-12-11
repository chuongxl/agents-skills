#!/usr/bin/env python3
import json
import os
from pathlib import Path
from urllib.parse import urlsplit


def zap_started(zap, target):
    for path in json.loads(os.environ.get("DAST_EXCLUDE_PATHS", "[]")):
        pattern = r"^https?://[^/]+(?:%s).*" % path.lstrip("^")
        for component in (zap.spider, zap.ascan):
            if component.exclude_from_scan(pattern) != "OK":
                raise SystemExit(3)


def zap_pre_shutdown(zap):
    origin = urlsplit(os.environ["DAST_ORIGIN"])
    urls = set(zap.core.urls())
    local = [url for url in urls if urlsplit(url).hostname == origin.hostname and urlsplit(url).scheme == origin.scheme
             and (urlsplit(url).port or 80) == origin.port]
    if not local:
        raise SystemExit(3)
    Path("/zap/wrk/urls-crawled.txt").write_text(str(len(local)), encoding="utf-8")
