"""FastAPI 主应用入口"""
import json
import os
from pathlib import Path

from fastapi import FastAPI, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Message, Receive, Scope, Send

from app.api.routes import font, preprocess
from app.config import APP_VERSION
from app.middleware.request_guard import RequestGuardMiddleware
from app.telemetry import telemetry_config, telemetry_head, telemetry_status

# 创建 FastAPI 应用
app = FastAPI(
    title="书法字体制作器",
    description="将手写字体转换为可使用的 TTF 字体文件",
    version=APP_VERSION,
)

# Web 与 API 同源，不开放跨域；中间件负责体积、频率和安全响应头。
app.add_middleware(RequestGuardMiddleware)


# 健康检查
@app.get("/api/health")
async def health_check():
    return {"status": "ok", "message": "服务运行正常"}


# Public browser ingestion settings only; credentials remain deployment-side.
@app.get("/api/monitoring-config.js", include_in_schema=False)
async def monitoring_config():
    settings = telemetry_config()
    config = {
        "enabled": settings["monitoring"],
        "appKey": settings["app_key"],
        "endpoint": "/api/healthguard/events/batch",
        "release": os.environ.get("HEALTHGUARD_RELEASE", APP_VERSION),
        "buildRelease": os.environ.get("HEALTHGUARD_BUILD_RELEASE", ""),
    }
    return Response(
        "window.fontMonitoringConfig = " + json.dumps(config, ensure_ascii=True) + ";",
        media_type="application/javascript",
        headers={"Cache-Control": "no-store"},
    )


# 注册路由（无状态 API）
app.include_router(preprocess.router)
app.include_router(font.router)


class CachedStaticFiles(StaticFiles):
    """按资源类型附加 Cache-Control，让浏览器与 CDN 边缘缓存静态资源。

    - 字体文件内容不变，允许长缓存；
    - 页面 HTML 给短浏览器缓存与 s-maxage，方便后续接入边缘整页缓存；
    - 其余静态文件缓存一天，兼顾更新时效。
    """

    _IMMUTABLE_EXTENSIONS = (".woff2",)
    _DAILY_EXTENSIONS = (".css", ".js", ".png", ".jpg", ".svg", ".ico", ".txt", ".xml")
    _HTML_CACHE_CONTROL = b"public, max-age=300, s-maxage=3600"

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("method", "GET").upper() != "GET":
            await super().__call__(scope, receive, send)
            return

        cache_control = self._cache_control_for(scope.get("path", ""))

        async def send_with_cache(message: Message) -> None:
            if message["type"] == "http.response.start" and cache_control:
                headers = list(message.get("headers", []))
                if not any(key.lower() == b"cache-control" for key, _ in headers):
                    headers.append((b"cache-control", cache_control))
                message["headers"] = headers
            await send(message)

        await super().__call__(scope, receive, send_with_cache)

    @classmethod
    def _cache_control_for(cls, path: str) -> bytes | None:
        if path.startswith("/fonts/") or path.endswith(cls._IMMUTABLE_EXTENSIONS):
            return b"public, max-age=31536000, immutable"
        if path.endswith(cls._DAILY_EXTENSIONS):
            return b"public, max-age=86400"
        if path == "/" or path.endswith(".html"):
            return cls._HTML_CACHE_CONTROL
        return None


# 挂载静态文件
BASE_DIR = Path(__file__).parent.parent
static_dir = BASE_DIR / "app" / "static"
static_dir.mkdir(exist_ok=True)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
@app.get("/index.html", response_class=HTMLResponse, include_in_schema=False)
async def home_page():
    settings = telemetry_config()
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    html = html.replace("<!-- deployment-telemetry -->", telemetry_head(settings))
    html = html.replace("当前网站未启用错误监控或访问统计。", telemetry_status(settings))
    return HTMLResponse(html, headers={"Cache-Control": "private, no-store, no-transform"})


app.mount("/", CachedStaticFiles(directory=str(static_dir), html=True), name="static")
