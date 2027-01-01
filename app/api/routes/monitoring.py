"""Same-origin Web SDK relay. Only the server supplies the project identity."""

import json
import os
import re
from http.client import HTTPConnection
from http.client import HTTPException as ProtocolError
from urllib.parse import urlsplit

from anyio import CapacityLimiter, to_thread
from fastapi import APIRouter, HTTPException, Request

from app.telemetry import BATCH_PATH, telemetry_config

router = APIRouter()
_MAX_BODY = 1024 * 1024
_slots = CapacityLimiter(4)


def _check_origin(request: Request, origin: str) -> None:
    headers = request.headers
    if (
        headers.getlist("origin") != [origin]
        or headers.getlist("host") != [urlsplit(origin).netloc]
        or headers.getlist("sec-fetch-site") not in ([], ["same-origin"])
        or any(not ref.startswith(origin + "/") for ref in headers.getlist("referer"))
    ):
        raise HTTPException(403)
    if (
        len(headers.getlist("content-type")) != 1
        or headers["content-type"].split(";")[0].strip().lower() != "application/json"
        or "content-encoding" in headers
    ):
        raise HTTPException(415)


async def _batch(request: Request, key: str) -> tuple[bytes, int]:
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > _MAX_BODY:
            raise HTTPException(413)
        raw.extend(chunk)
    try:
        batch = json.loads(raw.decode("utf-8"))
        events = batch.get("events") if isinstance(batch, dict) else None
        if not isinstance(events, list) or not 1 <= len(events) <= 50:
            raise ValueError
        for event in events:
            if (
                not isinstance(event, dict)
                or event.get("platform") != "web"
                or event.get("type") not in ("http", "performance", "error", "breadcrumb")
            ):
                raise ValueError
            # Old tabs can still send an appKey. Never trust either level.
            event["appKey"] = key
        payload = json.dumps(
            {"appKey": key, "events": events}, allow_nan=False, separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
    except (ValueError, RecursionError):
        raise HTTPException(400) from None
    if len(payload) > _MAX_BODY:
        raise HTTPException(413)
    return payload, len(events)


def _deliver(port: int, payload: bytes, count: int) -> None:
    # No user-selected destination, proxy environment, redirects or forwarded headers.
    conn = HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        headers = {"Content-Type": "application/json"}
        secret = os.getenv("HEALTHGUARD_INGEST_KEY")
        if secret is not None:
            if not re.fullmatch("[a-f0-9]{64}", secret):
                raise HTTPException(503)
            headers["X-HealthGuard-Ingest-Key"] = secret
        conn.request("POST", "/api/events/batch", payload, headers)
        response = conn.getresponse()
        if response.status in (400, 413, 429):
            raise HTTPException(response.status)
        if response.status != 202 or json.loads(response.read(1024)) != {"accepted": count}:
            raise HTTPException(502)
    except (OSError, ProtocolError, ValueError, RecursionError):
        raise HTTPException(502) from None
    finally:
        conn.close()


@router.post(BATCH_PATH, status_code=202, include_in_schema=False)
async def ingest(request: Request):
    settings = telemetry_config()
    if not settings["monitoring"]:
        raise HTTPException(404)
    _check_origin(request, settings["origin"])
    payload, count = await _batch(request, settings["app_key"])
    await to_thread.run_sync(_deliver, settings["collector_port"], payload, count, limiter=_slots)
    return {"accepted": count}
