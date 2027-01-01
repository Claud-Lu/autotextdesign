"""Use only synthetic pixels, never real handwriting."""

import gzip
import io
import json
import secrets
import sqlite3

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

from app import feedback
from app.main import app


def blank():
    buf = io.BytesIO()
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Comment", "private caption")
    exif = Image.Exif()
    exif[315] = "private author"
    Image.new("RGBA", (35, 40), (230, 230, 230, 255)).save(buf, "PNG", pnginfo=metadata, exif=exif)
    return buf.getvalue()


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "middleware_stack", None)
    tmp_path.chmod(0o700)
    monkeypatch.setenv("FONT_FEEDBACK_DIR", str(tmp_path))
    monkeypatch.setenv("FONT_FEEDBACK_KEY", secrets.token_hex(32))
    monkeypatch.setenv("FONT_INK_STATS", "true")
    monkeypatch.setenv("FONT_INK_SAMPLES", "true")
    return tmp_path


def fail(client, image=None, strategy="original"):
    return client.post(
        "/api/preprocess",
        files={"file": ("private-name.png", gzip.compress(image or blank()), "image/png")},
        data={"strategy": strategy, "transport": "gzip"},
    )


def send(client, token, body=None, consent="ink-v1"):
    return client.post(
        "/api/ink-samples",
        content=body or blank(),
        headers={
            "X-Ink-Receipt": token,
            "X-Ink-Consent": consent,
            "Content-Type": "application/octet-stream",
        },
    )


def test_off_and_unsafe_paths(store, monkeypatch):
    with TestClient(app) as c:
        monkeypatch.delenv("FONT_INK_SAMPLES")
        monkeypatch.delenv("FONT_INK_STATS")
        assert "X-Ink-Receipt" not in fail(c).headers
        assert send(c, "x").status_code == 404
        assert not list(store.iterdir())
        monkeypatch.setenv("FONT_INK_SAMPLES", "true")
        monkeypatch.setenv("FONT_FEEDBACK_DIR", str(feedback.PROJECT / "app/static"))
        assert not feedback.enabled("SAMPLES")
        monkeypatch.setenv("FONT_FEEDBACK_DIR", str(store))
        monkeypatch.delenv("FONT_FEEDBACK_KEY")
        assert not feedback.enabled("SAMPLES")


def test_only_counters_before_consent(store, image_bytes):
    with TestClient(app) as c:
        for _ in range(2):
            r = fail(c)
            assert r.status_code == 400 and r.json() == {"detail": "未检测到有效墨迹"}
            assert "X-Ink-Receipt" in r.headers
        assert "X-Ink-Receipt" not in fail(c, b"not a picture").headers
        ok = fail(c, image_bytes)
        assert ok.status_code == 200 and "X-Ink-Receipt" not in ok.headers
        assert not feedback.inventory()
        assert sum(row["count"] for row in feedback.stats()) == 2
        assert feedback.stats()[0]["stage"] == "no_contrast"
        for path in store.iterdir():
            data = path.read_bytes()
            for word in (b"private", b"PNG", r.headers["X-Ink-Receipt"].encode()):
                assert word not in data


def test_consent_binding_duplicate_and_expiry(store, monkeypatch):
    t = 1900000000
    monkeypatch.setattr(feedback, "now", lambda: t)
    with TestClient(app) as c:
        token = fail(c).headers["X-Ink-Receipt"]
        assert send(c, token, consent="").status_code == 403
        assert send(c, token, body=b"different").status_code == 403
        assert send(c, token + "a").status_code == 403
        assert not feedback.inventory()
        assert send(c, token).status_code == 201
        assert send(c, token).status_code == 200
        assert c.get("/api/ink-samples").status_code in (404, 405)
        [sample] = feedback.inventory()
        assert sample["expires"] == t + 7 * 86400
        png = feedback.read_sample(sample["id"])
        assert b"private" not in png
        with Image.open(io.BytesIO(png)) as image:
            assert not image.getexif() and not image.info
            assert image.tobytes() == Image.open(io.BytesIO(blank())).tobytes()
        t += 1801
        assert send(c, token).status_code == 403
        t = sample["expires"] - 120
        assert len(feedback.inventory()) == 1
        t = sample["expires"]
        assert not feedback.inventory()
        with pytest.raises(LookupError):
            feedback.read_sample(sample["id"])
        monkeypatch.setenv("FONT_INK_SAMPLES", "false")
        feedback.purge()
        with sqlite3.connect(store / "ink.sqlite3") as db:
            assert db.execute("SELECT COUNT(*) FROM samples").fetchone() == (0,)
        assert png not in (store / "ink.sqlite3").read_bytes()


def test_modes_and_privacy(store, monkeypatch):
    with TestClient(app) as c:
        monkeypatch.setenv("FONT_INK_SAMPLES", "false")
        html = c.get("/").text
        assert "已启用失败特征分组统计" in html
        assert "问题样本仅在你单独确认后保存" not in html
        assert "X-Ink-Receipt" not in fail(c).headers
        assert not feedback.inventory()
        monkeypatch.setenv("FONT_INK_STATS", "false")
        monkeypatch.setenv("FONT_INK_SAMPLES", "true")
        assert "X-Ink-Receipt" in fail(c).headers
        html = c.get("/index.html").text
        assert "已启用失败特征分组统计" not in html
        assert "问题样本仅在你单独确认后保存" in html
        assert str(store) not in html
        assert sum(i["count"] for i in feedback.stats()) == 1


def test_capacity_and_stats_failure_do_not_affect_preprocessing(store, monkeypatch, image_bytes):
    def broken(data):
        raise OSError

    monkeypatch.setattr(feedback, "_features", broken)
    monkeypatch.setattr(feedback, "CAPACITY", 2)
    with TestClient(app) as c:
        err = fail(c)
        assert err.status_code == 400 and err.json()["detail"] == "未检测到有效墨迹"
        token = err.headers["X-Ink-Receipt"]
        assert send(c, token).status_code == 503
        monkeypatch.setattr(feedback, "CAPACITY", 999999)
        monkeypatch.setattr(feedback, "MAX_SAMPLES", 0)
        assert send(c, token).status_code == 503
        assert not feedback.inventory()
        assert fail(c, image_bytes).status_code == 200


def test_air_gap_between_browser_and_private_store(store):
    with TestClient(app) as c:
        token = fail(c).headers["X-Ink-Receipt"]
        r = c.post(
            "/api/ink-samples",
            content=blank(),
            headers={
                "Sec-Fetch-Site": "cross-site",
                "X-Ink-Receipt": token,
                "X-Ink-Consent": "ink-v1",
                "Content-Type": "application/octet-stream",
            },
        )
        assert r.status_code == 403
        assert c.get("/ink.sqlite3").status_code == 404
        assert c.get("/api/ink-samples/anything").status_code == 404
        assert not feedback.inventory()
        assert "/api/ink-samples" not in c.get("/openapi.json").json()["paths"]


def test_transparent_failure_and_metadata(store):
    buf = io.BytesIO()
    im = Image.new("RGBA", (22, 31), (11, 12, 13, 0))
    im.save(buf, format="PNG")
    with TestClient(app) as c:
        token = fail(c, buf.getvalue(), "strong").headers["X-Ink-Receipt"]
        assert send(c, token, buf.getvalue()).status_code == 201
        [sample] = feedback.inventory()
        assert sample["stage"] == "transparent" and sample["strategy"] == "strong"
        assert json.loads(feedback.stats()[0]["features"])["alpha"] == 4
        assert Image.open(io.BytesIO(feedback.read_sample(sample["id"]))).tobytes() == im.tobytes()


def test_expiry_runs_on_startup_when_collection_disabled(store, monkeypatch):
    import time

    with TestClient(app) as c:
        token = fail(c).headers["X-Ink-Receipt"]
        assert send(c, token).status_code == 201
    monkeypatch.setenv("FONT_INK_SAMPLES", "false")
    monkeypatch.setenv("FONT_INK_STATS", "false")
    with sqlite3.connect(store / "ink.sqlite3") as db:
        db.execute("UPDATE samples SET expires=0")
        db.execute("UPDATE counters SET day=0")
    with TestClient(app):
        with sqlite3.connect(store / "ink.sqlite3") as db:
            for _ in range(50):
                if not db.execute("SELECT COUNT(*) FROM samples").fetchone()[0]:
                    break
                time.sleep(0.02)
            assert db.execute("SELECT COUNT(*) FROM samples").fetchone() == (0,)
            assert db.execute("SELECT COUNT(*) FROM counters").fetchone() == (0,)


def test_private_review_is_local_only(store, monkeypatch):
    with TestClient(app) as c:
        token = fail(c).headers["X-Ink-Receipt"]
        assert send(c, token).status_code == 201
        [sample] = feedback.inventory()
        assert feedback.review(sample["id"]).size == (1200, 306)
        assert c.get("/api/ink-samples/" + sample["id"]).status_code == 404
        monkeypatch.setattr(feedback, "now", lambda: sample["expires"])
        with pytest.raises(LookupError):
            feedback.review(sample["id"])


def test_failure_rate_limit_is_independent(store, image_bytes):
    with TestClient(app) as c:
        for _ in range(6):
            assert send(c, "bad").status_code == 403
        assert send(c, "bad").status_code == 429
        assert fail(c, image_bytes).status_code == 200


def test_replay_does_not_extend_retention(store, monkeypatch):
    stamp = 1900000000
    monkeypatch.setattr(feedback, "now", lambda: stamp)
    with TestClient(app) as c:
        token = fail(c).headers["X-Ink-Receipt"]
        assert send(c, token).status_code == 201
        first = feedback.inventory()
        stamp += 600
        assert send(c, token).status_code == 200
        assert feedback.inventory() == first
