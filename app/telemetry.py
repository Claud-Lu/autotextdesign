"""Optional deployment telemetry. Public builds never choose an operator's service."""

import os
import re
from html import escape
from urllib.parse import urlsplit

BATCH_PATH = "/api/healthguard/events/batch"


def _enabled(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() == "true"


def _safe_url(value: str) -> str:
    if not value or re.search(r"[\s<>\"'\\;]", value):
        return ""
    try:
        parsed = urlsplit(value)
        if parsed.query or parsed.fragment or parsed.username or parsed.password:
            return ""
        if value.startswith("/") and not value.startswith("//") and not parsed.netloc:
            return value
        if parsed.scheme != "https" or not parsed.hostname:
            return ""
        if not re.fullmatch(r"[a-zA-Z0-9.-]+", parsed.hostname):
            return ""
        _ = parsed.port
        return value
    except ValueError:
        return ""


def telemetry_config() -> dict:
    key = os.environ.get("HEALTHGUARD_APP_KEY", "").strip()
    origin = _safe_url(os.getenv("HEALTHGUARD_SITE_ORIGIN", "").strip())
    port = os.getenv("HEALTHGUARD_COLLECTOR_PORT", "")
    monitoring = (
        _enabled("HEALTHGUARD_ENABLED")
        and bool(re.fullmatch(r"web_[a-zA-Z0-9_-]+", key))
        and origin.startswith("https://")
        and not urlsplit(origin).path
        and bool(re.fullmatch("[0-9]{1,5}", port))
        and 0 < int(port) <= 65535
    )
    script = _safe_url(os.environ.get("OPS_ANALYTICS_SCRIPT_URL", "").strip())
    endpoint = _safe_url(os.environ.get("OPS_ANALYTICS_ENDPOINT", "").strip())
    project = os.environ.get("OPS_ANALYTICS_PROJECT", "").strip()
    analytics = (_enabled("OPS_ANALYTICS_ENABLED") and bool(script and endpoint)
                 and bool(re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", project)))
    return {
        "monitoring": monitoring,
        "origin": origin if monitoring else "",
        "collector_port": int(port) if monitoring else 0,
        "app_key": key if monitoring else "",
        "analytics": analytics,
        "script": script if analytics else "",
        "endpoint": endpoint if analytics else "",
        "project": project if analytics else "",
    }


def telemetry_head(config: dict) -> str:
    scripts = []
    if config["monitoring"]:
        scripts.extend([
            '<script src="/api/monitoring-config.js"></script>',
            '<script src="/vendor/healthguard-web-0.4.0.js"></script>',
            '<script src="/monitoring-v1.js?v=1.3.7"></script>',
        ])
    if config["analytics"]:
        scripts.append(
            '<script defer src="' + escape(config["script"], quote=True)
            + '" data-project="' + escape(config["project"], quote=True)
            + '" data-endpoint="' + escape(config["endpoint"], quote=True) + '"></script>'
        )
    return "\n    ".join(scripts)


def telemetry_status(config: dict) -> str:
    if not config["monitoring"] and not config["analytics"]:
        return "当前网站未启用错误监控或访问统计。"
    return ("当前网站：" + ("已启用错误监控" if config["monitoring"] else "未启用错误监控")
            + "；" + ("已启用访问统计" if config["analytics"] else "未启用访问统计") + "。")


def content_security_policy() -> str:
    config = telemetry_config()
    script_origins = ""
    connect_origins = ""
    if config["analytics"]:
        script = urlsplit(config["script"])
        endpoint = urlsplit(config["endpoint"])
        if script.netloc:
            script_origins = " " + script.scheme + "://" + script.netloc
        if endpoint.netloc:
            connect_origins = " " + endpoint.scheme + "://" + endpoint.netloc
    return (
        "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; "
        "script-src 'self' 'unsafe-inline'" + script_origins + "; "
        "style-src 'self' 'unsafe-inline'; font-src 'self' data: blob:; "
        "img-src 'self' data: blob:; connect-src 'self'" + connect_origins
    )
