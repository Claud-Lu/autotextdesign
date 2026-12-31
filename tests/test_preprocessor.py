import io

import numpy as np
import pytest
from PIL import Image

from app.config import GLYPH_SIZE
from app.services.preprocessor import preprocess_single_char


@pytest.mark.parametrize("strategy", ["auto", "strong", "bgsub", "original"])
def test_preprocess_supported_strategies(image_bytes: bytes, strategy: str) -> None:
    result = preprocess_single_char(image_bytes, strategy)

    assert result.mode == "L"
    assert result.size == (GLYPH_SIZE, GLYPH_SIZE)
    pixels = np.asarray(result)
    assert pixels.min() == 0
    assert pixels.max() == 255


def test_preprocess_rejects_blank_image() -> None:
    image = Image.new("L", (128, 128), 255)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")

    with pytest.raises(ValueError, match="未检测到有效墨迹"):
        preprocess_single_char(buffer.getvalue())


def test_preprocess_rejects_invalid_bytes() -> None:
    with pytest.raises(ValueError, match="无法识别图片格式"):
        preprocess_single_char(b"not-an-image")


def test_only_auto_needs_texture_detection(monkeypatch, image_bytes):
    from app.services import preprocessor

    original = preprocessor.ndi.gaussian_filter
    calls = []

    def traced(arr, sigma):
        calls.append(sigma)
        return original(arr, sigma=sigma)

    monkeypatch.setattr(preprocessor.ndi, "gaussian_filter", traced)
    for strategy in ("original", "strong", "bgsub"):
        preprocess_single_char(image_bytes, strategy)
    assert preprocessor.TEXTURE_BG_SIGMA not in calls
    preprocess_single_char(image_bytes, "auto")
    assert calls.count(preprocessor.TEXTURE_BG_SIGMA) == 1


def _png(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.mark.parametrize("strategy", ["original", "auto"])
@pytest.mark.parametrize("paper,ink", [(255, 0), (255, 239), (8, 29)])
def test_recover_fine_strokes_without_filling_gaps(strategy, paper, ink):
    source = np.full((200, 200), paper, dtype=np.uint8)
    source[48, 50:150] = ink
    source[150, 28:172] = ink
    source[5, 5] = ink  # dust must not change the crop
    result = preprocess_single_char(_png(Image.fromarray(source)), strategy)
    pixels = np.asarray(result)
    assert pixels.min() < 30
    assert np.all(pixels[500:520] == 255)
    assert np.any(pixels[:300, 512] < 128)
    assert np.any(pixels[724:, 512] < 128)


def test_transparent_black_strokes_and_invisible_image():
    image = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    image.paste((0, 0, 0, 255), (30, 77, 130, 81))
    assert np.asarray(preprocess_single_char(_png(image))).min() == 0
    image.paste((255, 255, 255, 0), (30, 72, 130, 85))
    with pytest.raises(ValueError, match="未检测到有效墨迹"):
        preprocess_single_char(_png(image))


@pytest.mark.parametrize("strategy", ["auto", "original"])
def test_fallback_rejects_specks_and_almost_blank_scans(strategy):
    dust = np.full((256, 256), 255, dtype=np.uint8)
    dust[::15, ::15] = 0
    faint = np.full_like(dust, 255)
    faint[80, 40:216] = 254
    for arr in (dust, faint, np.zeros_like(dust)):
        with pytest.raises(ValueError, match="未检测到有效墨迹"):
            preprocess_single_char(_png(Image.fromarray(arr)), strategy)


@pytest.mark.parametrize("size,width", [(180, 2), (1000, 1), (2200, 1)])
def test_recovered_stroke_exports_as_nonempty_font(size, width):
    import base64

    from fontTools.ttLib import TTFont

    from app.services.font_builder import build_font_from_data

    arr = np.full((size, size), 255, dtype=np.uint8)
    arr[size // 2 : size // 2 + width, 25:-25] = 228
    processed = preprocess_single_char(_png(Image.fromarray(arr)))
    encoded = base64.b64encode(_png(processed)).decode()
    data = build_font_from_data([{"char": "一", "image_base64": encoded}], "细笔画")
    with TTFont(io.BytesIO(data)) as font:
        name = font.getBestCmap()[ord("一")]
        assert font["glyf"][name].numberOfContours > 0
        assert font["hmtx"][name][0] > 0


@pytest.mark.parametrize("strategy", ["auto", "original", "strong", "bgsub"])
@pytest.mark.parametrize("color", [0, 255])
def test_broad_alpha_strokes_keep_counters_and_spacing(strategy, color):
    pixels = np.zeros((192, 192, 4), dtype=np.uint8)
    pixels[:, :, :3] = color
    pixels[24:168, 24:168, 3] = 255
    pixels[60:132, 60:132, 3] = 0
    result = np.asarray(preprocess_single_char(_png(Image.fromarray(pixels)), strategy))
    assert result[512, 512] == 255
    assert result[512, 200] == 0
    assert result[512, 824] == 0
    assert result[10, 10] == 255


@pytest.mark.parametrize("strategy", ["strong", "bgsub"])
def test_denoising_recovers_clean_hairlines_only_when_empty(strategy):
    pixels = np.full((192, 192), 255, dtype=np.uint8)
    pixels[60, 24:168] = 0
    pixels[130, 24:168] = 0
    result = np.asarray(preprocess_single_char(_png(Image.fromarray(pixels)), strategy))
    assert (result[:450, 512] < 128).any()
    assert (result[574:, 512] < 128).any()
    assert result[512, 512] == 255


@pytest.mark.parametrize("strategy", ["auto", "original", "strong", "bgsub"])
def test_no_recovery_for_empty_or_uniform_translucent_images(strategy):
    for opacity in (0, 140, 255):
        image = Image.new("RGBA", (128, 128), (0, 0, 0, opacity))
        with pytest.raises(ValueError, match="未检测到有效墨迹"):
            preprocess_single_char(_png(image), strategy)


def test_partial_transparency_preserves_existing_grayscale_recovery():
    ink = np.full((192, 192), 255, dtype=np.uint8)
    ink[96, 20:172] = 0
    gray = Image.fromarray(ink)
    layered = gray.convert("RGBA")
    layered.putalpha(Image.fromarray(np.pad(np.full((144, 168), 255, dtype=np.uint8),
                                           ((24, 24), (12, 12)))))
    expected = preprocess_single_char(_png(gray)).tobytes()
    assert expected == preprocess_single_char(_png(layered)).tobytes()
