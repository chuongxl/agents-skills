"""Validation and credential filtering shared by the host and isolated ZAP worker."""
import base64
import html
import json
import re
from urllib.parse import quote_plus, unquote, urlsplit


def _origin(url):
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("invalid scanned URL")
    return p.scheme, p.hostname.lower(), p.port or (80 if p.scheme == "http" else 443)


def validate_report(doc, origin=None):
    sites = doc.get("site") if isinstance(doc, dict) else None
    if not isinstance(sites, list) or not sites:
        raise ValueError("missing scanned site")
    for site in sites:
        if not isinstance(site, dict) or not isinstance(site.get("alerts"), list):
            raise ValueError("missing site alerts")
        name = site.get("@name") or site.get("name")
        if not isinstance(name, str):
            raise ValueError("missing scanned site URL")
        _origin(name)
        for alert in site["alerts"]:
            if (not isinstance(alert, dict) or not str(alert.get("pluginid", alert.get("pluginId", ""))).isdigit()
                    or str(alert.get("riskcode")) not in ("0", "1", "2", "3")
                    or not isinstance(alert.get("instances"), list) or not alert["instances"]
                    or not all(isinstance(i, dict) and isinstance(i.get("uri"), str) and i["uri"]
                               and isinstance(i.get("method"), str) and i["method"] for i in alert["instances"])):
                raise ValueError("invalid ZAP alert")
            for instance in alert["instances"]:
                _origin(instance["uri"])
    if origin and not any(_origin(s.get("@name") or s.get("name")) == _origin(origin) for s in sites):
        raise ValueError("configured target absent from ZAP report")
    return doc


def clean_text(text, secret):
    if not secret:
        return text
    raw = secret.encode("utf-8")
    variants = {secret, quote_plus(secret), html.escape(secret), json.dumps(secret)[1:-1],
                json.dumps(secret, ensure_ascii=False)[1:-1]}
    for encode in (base64.b64encode, base64.urlsafe_b64encode):
        encoded = encode(raw).decode("ascii")
        variants.update((encoded, encoded.rstrip("=")))
    result = text
    for variant in sorted(variants, key=len, reverse=True):
        result = result.replace(variant, "[REDACTED]")
    decoded = result
    for _ in range(8):
        decoded_next = html.unescape(unquote(decoded))
        decoded_next = re.sub(r'\\(?:u[0-9a-fA-F]{4}|["\\/bfnrt])',
                              lambda m: json.loads('"' + m.group() + '"'), decoded_next)
        if any(v in decoded_next for v in variants):
            return "[REDACTED]"
        if decoded_next == decoded:
            return result
        decoded = decoded_next
    raise ValueError("excessive encoding depth")


def clean_artifact(data, name, secret):
    text = data.decode("utf-8")
    if name.endswith(".json"):
        def walk(v):
            if isinstance(v, str):
                return clean_text(v, secret)
            if isinstance(v, list):
                return [walk(x) for x in v]
            if isinstance(v, dict):
                return {clean_text(k, secret): walk(x) for k, x in v.items()}
            return v
        doc = walk(json.loads(text))
        if name == "zap.json":
            validate_report(doc)
        text = json.dumps(doc, ensure_ascii=False)
    else:
        if name.endswith(".html") and not valid_html(text):
            raise ValueError("incomplete HTML report")
        safe = clean_text(text, secret)
        text = "<html><body>[REDACTED]</body></html>" if name.endswith(".html") and safe == "[REDACTED]" else safe
    if secret and secret in text:
        raise ValueError("credential could not be removed")
    return text.encode("utf-8")


def valid_html(text):
    return bool(re.search(r"<html(?:\s[^>]*)?>.*</html\s*>\s*$", text, re.I | re.S))
