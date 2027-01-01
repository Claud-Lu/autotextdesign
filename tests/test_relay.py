import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.api.routes import monitoring
from app.main import app
from app.telemetry import BATCH_PATH

ORIGIN = "https://site.example.test"
EVENT = {"platform": "web", "type": "performance", "name": "upload", "value": 1}


@pytest.fixture
def relay(monkeypatch):
    monkeypatch.delenv("HEALTHGUARD_INGEST_KEY", raising=False)
    monkeypatch.setenv("HEALTHGUARD_ENABLED", "true")
    monkeypatch.setenv("HEALTHGUARD_APP_KEY", "web_test_server")
    monkeypatch.setenv("HEALTHGUARD_SITE_ORIGIN", ORIGIN)
    monkeypatch.setenv("HEALTHGUARD_COLLECTOR_PORT", "9999")
    factory = Mock()
    response = factory.return_value.getresponse.return_value
    response.status = 202
    response.read.return_value = b'{"accepted":1}'
    monkeypatch.setattr(monitoring, "HTTPConnection", factory)
    monkeypatch.setattr(app, "middleware_stack", None)
    with TestClient(app, base_url=ORIGIN, headers={"origin": ORIGIN}) as client:
        yield client, factory


@pytest.mark.parametrize("name,value", [
    ("ENABLED", "false"), ("APP_KEY", ""), ("SITE_ORIGIN", "http://site.example.test"),
    ("SITE_ORIGIN", ""), ("SITE_ORIGIN", ORIGIN + "/path"), ("COLLECTOR_PORT", "0"),
    ("COLLECTOR_PORT", "99999"), ("COLLECTOR_PORT", "https://other.example.test"),
])
def test_incomplete_config_is_disabled(relay, monkeypatch, name, value):
    client, factory = relay
    monkeypatch.setenv("HEALTHGUARD_" + name, value)
    assert client.post(BATCH_PATH, json={"events": [EVENT]}).status_code == 404
    assert "monitoring-config.js" not in client.get("/").text
    assert "web_test_server" not in client.get("/api/monitoring-config.js").text
    factory.assert_not_called()


@pytest.mark.parametrize("headers", [
    {"origin": "null"}, {"origin": ORIGIN + ".other.test"}, {"origin": "http://site.example.test"},
    {"host": "other.example.test"}, {"sec-fetch-site": "same-site"},
    {"referer": ORIGIN + ".other.test/"}, {"sec-fetch-site": "cross-site"},
    {"origin": ORIGIN + ":8443"}, {"origin": ""},
])
def test_origin_checks(relay, headers):
    client, factory = relay
    assert client.post(BATCH_PATH, json={"events": [EVENT]}, headers=headers).status_code == 403
    factory.assert_not_called()


def test_missing_origin_and_duplicate_origins(relay):
    client, factory = relay
    del client.headers["origin"]
    for headers in ([], [("origin", ORIGIN), ("origin", ORIGIN)]):
        assert client.post(BATCH_PATH, json={"events": [EVENT]}, headers=headers).status_code == 403
    factory.assert_not_called()


def test_private_delivery(relay):
    client, factory = relay
    for path in ("/", "/api/monitoring-config.js", "/monitoring-v1.js"):
        assert "web_test_server" not in client.get(path).text
    for data in ({"events": [EVENT]}, {"appKey": "wrong", "endpoint": "external",
                                      "events": [dict(EVENT, appKey="wrong")]}):
        response = client.post(BATCH_PATH, json=data, headers={
            "cookie": "local=test", "authorization": "private", "referer": ORIGIN + "/",
            "sec-fetch-site": "same-origin",
        })
        assert response.status_code == 202 and response.json() == {"accepted": 1}
        factory.assert_called_with("127.0.0.1", 9999, timeout=3)
        method, path, body, headers = factory.return_value.request.call_args.args
        assert (method, path, headers) == ("POST", "/api/events/batch",
                                          {"Content-Type": "application/json"})
        assert json.loads(body) == {"appKey": "web_test_server",
                                    "events": [dict(EVENT, appKey="web_test_server")]}
        assert "web_test_server" not in response.text
        assert factory.return_value.close.called


def test_untrusted_body(relay):
    client, factory = relay
    for obj in ([], {}, {"events": []}, {"events": [EVENT] * 51}, {"events": [None]},
                {"events": [dict(EVENT, platform="android")]}, {"events": [dict(EVENT, type="x")]}):
        assert client.post(BATCH_PATH, json=obj).status_code == 400
    assert client.post(BATCH_PATH, content="bad").status_code == 415
    for raw, status in [(b"{", 400), (b"x" * 1048577, 413)]:
        assert client.post(BATCH_PATH, content=raw,
                           headers={"content-type": "application/json"}).status_code == status
    factory.assert_not_called()


@pytest.mark.parametrize("status,expected", [(302, 502), (400, 400), (429, 429),
                                             (500, 502), (202, 502)])
def test_no_upstream_detail(relay, status, expected):
    client, factory = relay
    upstream = factory.return_value.getresponse.return_value
    upstream.status = status
    upstream.read.return_value = b'{"debug":"web_test_server"}'
    response = client.post(BATCH_PATH, json={"events": [EVENT]})
    assert response.status_code == expected
    assert "web_test_server" not in response.text


def test_offline(relay):
    client, factory = relay
    factory.return_value.request.side_effect = TimeoutError
    assert client.post(BATCH_PATH, json={"events": [EVENT]}).status_code == 502
    assert client.get("/api/health").status_code == 200


def test_limit_ignores_untrusted_proxy_headers(relay):
    client, factory = relay
    for i in range(31):
        ip = f"192.0.2.{i}"
        response = client.post(BATCH_PATH, json={"events": [EVENT]},
                               headers={"cf-connecting-ip": ip, "x-forwarded-for": ip})
        assert response.status_code == (202 if i < 30 else 429)
    assert factory.call_count == 30
    assert "retry-after" in response.headers
    assert client.get("/api/health").status_code == 200


def test_ingest_key_never_exposed_or_taken_from_client(relay, monkeypatch):
    client, factory = relay
    secret = "a" * 64
    monkeypatch.setenv("HEALTHGUARD_INGEST_KEY", secret)
    for path in ("/", "/api/monitoring-config.js", "/monitoring-v1.js"):
        assert secret not in client.get(path).text
    result = client.post(BATCH_PATH, headers={"X-HealthGuard-Ingest-Key": "wrong"},
                         json={"events": [EVENT]})
    assert result.status_code == 202 and secret not in result.text
    _, _, body, headers = factory.return_value.request.call_args.args
    assert headers["X-HealthGuard-Ingest-Key"] == secret and secret.encode() not in body
    monkeypatch.setenv("HEALTHGUARD_INGEST_KEY", "bad")
    assert client.post(BATCH_PATH, json={"events": [EVENT]}).status_code == 503
    assert factory.return_value.request.call_count == 1
