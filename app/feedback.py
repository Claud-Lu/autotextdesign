"""Opt-in ink diagnostics. No public read endpoint, no client identity or file names."""

import asyncio
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from PIL import Image, ImageOps

from app.config import APP_VERSION, MAX_IMAGE_PIXELS

PROJECT = Path(__file__).resolve().parents[1]
TTL = 7 * 86400
CAPACITY = 256 * 1024 * 1024
MAX_SAMPLES = 250
TICKET_TTL = 1800
log = logging.getLogger(__name__)


def now() -> int:
    return int(time.time())


def directory() -> Path | None:
    raw = os.getenv("FONT_FEEDBACK_DIR", "")
    if not raw or not Path(raw).is_absolute():
        return None
    try:
        path = Path(raw).resolve(strict=True)
        if path.is_relative_to(PROJECT) or not path.is_dir() or path.stat().st_mode & 0o077:
            return None
        db = path / "ink.sqlite3"
        if db.is_symlink() or (db.exists() and not db.is_file()):
            return None
        return path
    except (OSError, RuntimeError):
        return None


def enabled(kind: str) -> bool:
    if os.getenv("FONT_INK_" + kind, "").lower() != "true" or not directory():
        return False
    return kind == "STATS" or (
        kind == "SAMPLES" and bool(re.fullmatch("[0-9a-f]{64}", os.getenv("FONT_FEEDBACK_KEY", "")))
    )


@contextmanager
def database():
    root = directory()
    if not root:
        raise OSError("Private feedback directory unavailable")
    path = root / "ink.sqlite3"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    os.close(fd)
    db = sqlite3.connect(path, timeout=2)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA secure_delete=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("""CREATE TABLE IF NOT EXISTS samples(
          id TEXT PRIMARY KEY, expires INTEGER, version TEXT, strategy TEXT,
          stage TEXT, png BLOB NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS counters(
          day INTEGER, version TEXT, strategy TEXT, stage TEXT, features TEXT, count INTEGER,
          PRIMARY KEY(day,version,strategy,stage,features))""")
        with db:
            yield db
    finally:
        db.close()


def purge():
    root = directory()
    if not root or not (root / "ink.sqlite3").is_file():
        return
    with database() as db:
        # Sweep slightly early so a normal 30s interval never extends retention.
        db.execute("DELETE FROM samples WHERE expires<=?", (now() + 60,))
        db.execute("DELETE FROM counters WHERE day<=?", ((now() - TTL) // 86400,))


async def janitor():
    while True:
        try:
            await asyncio.to_thread(purge)
        except (sqlite3.Error, OSError):
            log.error("Ink feedback cleanup failed")
        await asyncio.sleep(30)


def _bucket(value, limits):
    return next((i for i, n in enumerate(limits) if value <= n), len(limits))


def _features(data):
    with Image.open(io.BytesIO(data)) as original:
        image = ImageOps.exif_transpose(original)
    # Aggregate ranges only. No spatial map or per-upload row.
    gray = image.convert("L")
    hist = gray.histogram()
    size = image.width * image.height
    alpha = 0
    if "A" in image.getbands() or "transparency" in image.info:
        alpha = 1 - image.convert("RGBA").getchannel("A").histogram()[255] / size
    background = hist.index(max(hist))
    ink = 1 - sum(hist[max(0, background - 5) : background + 6]) / size
    lo, hi = gray.getextrema()
    return json.dumps(
        dict(
            width=_bucket(image.width, [256, 512, 1024, 2048, 4096]),
            height=_bucket(image.height, [256, 512, 1024, 2048, 4096]),
            alpha=_bucket(alpha, [0, 0.2, 0.8, 0.99]),
            contrast=_bucket(hi - lo, [0, 5, 20, 80, 160]),
            foreground=_bucket(ink, [0, 0.001, 0.01, 0.1, 0.5]),
        ),
        separators=(",", ":"),
    )


def _signature(meta: str, data: bytes) -> str:
    key = bytes.fromhex(os.environ["FONT_FEEDBACK_KEY"])
    return hmac.digest(key, meta.encode() + b"\x00" + hashlib.sha256(data).digest(), "sha256").hex()


def on_failure(data: bytes, strategy: str, stage: str) -> str | None:
    if enabled("STATS"):
        try:
            features = _features(data)
            with database() as db:
                db.execute(
                    """INSERT INTO counters VALUES(?,?,?,?,?,1)
                    ON CONFLICT(day,version,strategy,stage,features)
                    DO UPDATE SET count=count+1""",
                    (now() // 86400, APP_VERSION, strategy, stage, features),
                )
        except Exception:
            log.warning("Ink statistics unavailable")
    if not enabled("SAMPLES"):
        return None
    # Short-lived, stateless proof bound to this failed input. No file hash stored.
    meta = f"{now()}:{secrets.token_hex(16)}:{strategy}:{stage}:{APP_VERSION}"
    return meta + ":" + _signature(meta, data)


def _clean_png(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data)) as src:
        if (
            src.format not in {"PNG", "JPEG", "BMP", "WEBP"}
            or src.width * src.height > MAX_IMAGE_PIXELS
        ):
            raise ValueError
        image = ImageOps.exif_transpose(src)
    if image.mode not in {"L", "RGB", "RGBA"} or "transparency" in image.info:
        image = image.convert("RGBA")
    image.info.clear()
    result = io.BytesIO()
    image.save(result, format="PNG", compress_level=3)
    if result.tell() > 32 * 1024 * 1024:
        raise ValueError
    return result.getvalue()


def submit(data: bytes, token: str) -> bool:
    if not enabled("SAMPLES") or not re.fullmatch(
        r"[0-9]{10}:[a-f0-9]{32}:[a-z]+:[a-z_]+:[0-9.]+:[a-f0-9]{64}", token
    ):
        raise PermissionError
    stamp, key, strategy, stage, version, sig = token.split(":")
    if not 0 <= now() - int(stamp) < TICKET_TTL or not hmac.compare_digest(
        sig, _signature(token.rsplit(":", 1)[0], data)
    ):
        raise PermissionError
    png = _clean_png(data)
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM samples WHERE id=?", (key,)).fetchone():
            return False
        count, used = db.execute(
            "SELECT COUNT(*),coalesce(sum(length(png)),0) FROM samples"
        ).fetchone()
        if count >= MAX_SAMPLES or used + len(png) > CAPACITY:
            raise OverflowError
        db.execute(
            "INSERT INTO samples VALUES(?,?,?,?,?,?)",
            (key, now() + TTL, version, strategy, stage, png),
        )
    return True


def inventory():
    with database() as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT id,expires,version,strategy,stage FROM samples "
                "WHERE expires>? ORDER BY expires",
                (now(),),
            )
        ]


def stats():
    with database() as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT * FROM counters WHERE day>? ORDER BY day DESC,count DESC",
                ((now() - TTL) // 86400,),
            )
        ]


def read_sample(key):
    with database() as db:
        row = db.execute(
            "SELECT png FROM samples WHERE id=? AND expires>?", (key, now())
        ).fetchone()
        if not row:
            raise LookupError("Unknown or expired sample")
        return row[0]


def review(key):
    """Render a private comparison in memory. Uses the locally installed algorithm."""
    from PIL import ImageDraw

    from app.services.preprocessor import NoInkError, preprocess_single_char

    sample = next((x for x in inventory() if x["id"] == key), None)
    if not sample:
        raise LookupError("Unknown or expired sample")
    data = read_sample(key)
    sheet = Image.new("RGB", (1200, 306), "white")
    draw = ImageDraw.Draw(sheet)
    title = f"Failed on {sample['version']} / {sample['strategy']} / {sample['stage']}"
    draw.text((10, 7), title + f"   Replay: {APP_VERSION}", fill="black")
    for i, mode in enumerate(("source", "original", "auto", "strong", "bgsub")):
        x = i * 240 + 10
        draw.text((x, 33), mode, fill="black")
        try:
            if i:
                image = preprocess_single_char(data, mode)
            else:
                image = Image.open(io.BytesIO(data)).convert("RGBA")
            image.thumbnail((220, 230))
            sheet.paste(
                image,
                (x + (220 - image.width) // 2, 55 + (230 - image.height) // 2),
                image if image.mode == "RGBA" else None,
            )
        except NoInkError as error:
            draw.text((x, 152), error.stage, fill="#942a1c")
    if now() >= sample["expires"]:
        raise LookupError("Expired sample")
    return sheet


def main():
    import argparse
    import sys

    parser = argparse.ArgumentParser(description="Local operator tools for optional ink feedback")
    parser.add_argument("command", choices=["purge", "stats", "list", "review"])
    parser.add_argument("sample", nargs="?")
    args = parser.parse_args()
    if not directory():
        parser.error("Set FONT_FEEDBACK_DIR to a private directory outside the project.")
    purge()
    if args.command == "review":
        if not args.sample or sys.stdout.isatty():
            parser.error("Specify an ID and pipe the PNG to a private viewer.")
        try:
            review(args.sample).save(sys.stdout.buffer, format="PNG")
        except LookupError:
            parser.error("Unknown or expired sample")
    elif args.command != "purge":
        print(json.dumps(inventory() if args.command == "list" else stats(), indent=2))


if __name__ == "__main__":
    main()
