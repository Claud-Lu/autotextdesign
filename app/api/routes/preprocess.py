"""图片预处理 API 路由"""
import base64
import io
import logging
import zlib
from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.api.limits import processing_slot, read_upload_limited
from app.config import MAX_IMAGE_UPLOAD_BYTES
from app.services.preprocessor import preprocess_single_char

router = APIRouter(prefix="/api", tags=["preprocess"])
logger = logging.getLogger(__name__)

SUPPORTED_STRATEGIES = {"auto", "strong", "bgsub", "original"}
SUPPORTED_IMAGE_TYPES = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/bmp",
    "application/octet-stream",
}


def _unpack(data: bytes) -> bytes:
    """Decode a single complete gzip member, bounded even for untrusted inputs."""
    stream = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)
    try:
        original = stream.decompress(data, MAX_IMAGE_UPLOAD_BYTES + 1)
    except zlib.error as exc:
        raise ValueError("图片传输校验失败，请重新上传") from exc
    if len(original) > MAX_IMAGE_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="图片还原后超过上传上限")
    if not stream.eof or stream.unused_data or not original:
        raise ValueError("图片传输不完整，请重新上传")
    return original


def _process(data: bytes, strategy: str, transport: str) -> str:
    if transport == "gzip":
        data = _unpack(data)
    processed = preprocess_single_char(data, strategy)
    buf = io.BytesIO()
    processed.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


@router.post("/preprocess")
async def preprocess_image(
    response: Response,
    file: Annotated[UploadFile, File()],
    strategy: Annotated[str | None, Form()] = None,
    transport: Annotated[str, Form()] = "identity",
) -> dict:
    """预处理单字图片，返回 base64 编码的处理后图片"""
    if file.content_type and file.content_type.lower() not in SUPPORTED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="仅支持 PNG、JPG、WebP 或 BMP 图片",
        )
    selected_strategy = (strategy or "original").lower()
    if selected_strategy not in SUPPORTED_STRATEGIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不支持的图片处理策略",
        )

    if transport not in {"identity", "gzip"}:
        raise HTTPException(status_code=400, detail="不支持的传输格式")
    image_bytes = await read_upload_limited(file, MAX_IMAGE_UPLOAD_BYTES)
    queued = perf_counter()

    async with processing_slot():
        started = perf_counter()

        def timing() -> str:
            wait_ms = (started - queued) * 1000
            work_ms = (perf_counter() - started) * 1000
            return f"queue;dur={wait_ms:.1f}, process;dur={work_ms:.1f}"

        try:
            encoded = await run_in_threadpool(_process, image_bytes, selected_strategy, transport)
        except HTTPException:
            raise
        except ValueError as exc:
            raise HTTPException(
                status_code=400, detail=str(exc), headers={"Server-Timing": timing()}
            ) from exc
        except Exception as exc:
            logger.exception("Image preprocessing failed")
            raise HTTPException(
                status_code=400,
                detail="图片处理失败，请确认文件完整且格式受支持",
                headers={"Server-Timing": timing()},
            ) from exc

    response.headers["Server-Timing"] = timing()
    return {"image_base64": encoded}
