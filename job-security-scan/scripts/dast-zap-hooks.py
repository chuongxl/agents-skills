#!/usr/bin/env python3
from pathlib import Path


def zap_pre_shutdown(zap):
    try:
        urls = set(zap.core.urls or [])
    except Exception:
        urls = set()
    Path("/zap/wrk/urls-crawled.txt").write_text(str(len(urls)), encoding="utf-8")
