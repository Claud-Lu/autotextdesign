"""单字预处理服务"""
from io import BytesIO

import numpy as np
from PIL import Image, ImageOps
from scipy import ndimage as ndi
from skimage import filters, morphology

from app.config import (
    BG_CLOSING_RADIUS,
    BG_SIGMA,
    DEFAULT_PREPROCESS_STRATEGY,
    GLYPH_SIZE,
    MAX_IMAGE_PIXELS,
    MIN_SIZE_RATIO,
    OPENING_RADIUS,
    PRE_BLUR_SIGMA,
    STRONG_MIN_SIZE_RATIO,
    STRONG_OPENING_RADIUS,
    TEXTURE_BG_SIGMA,
    TEXTURE_THRESHOLD,
)
from app.services.contour_fitter import smooth_contour


class NoInkError(ValueError):
    """Stable diagnostic category without any image content."""
    def __init__(self, stage: str):
        super().__init__("未检测到有效墨迹")
        self.stage = stage


def _recover_strokes(ink: Image.Image, *, alpha_mask: bool = False) -> np.ndarray:
    """Recover coherent strokes lost to opening, using the pre-autocontrast intensities."""
    pixels = np.asarray(ink)
    # Require separation from the paper even when Otsu would stretch 1 level of noise.
    background = 0 if alpha_mask else int(np.argmax(ink.histogram()))
    threshold = max(background + 5, int(filters.threshold_otsu(pixels)))
    mask = pixels > threshold
    # A transparent margin distinguishes broad strokes from an opaque paper layer.
    if alpha_mask and mask.mean() > 0.2:
        border = np.concatenate((mask[0], mask[-1], mask[:, 0], mask[:, -1]))
        if border.mean() > 0.1:
            raise NoInkError("opaque_border")
    if not mask.any() or mask.mean() > (0.8 if alpha_mask else 0.2):
        raise NoInkError("no_contrast" if not mask.any() else "dense_background")

    # A diagonal one-pixel line is connected. Reject isolated specks and noisy scans
    # before computing component slices. Keep the original mask at this stage.
    labels, count = ndi.label(mask, structure=np.ones((3, 3), dtype=bool))
    if count > 2048:
        raise NoInkError("fragmented")
    min_span = max(12, min(mask.shape) // 30)
    keep = np.zeros(count + 1, dtype=bool)
    for index, (rows, cols) in enumerate(ndi.find_objects(labels), 1):
        span = max(rows.stop - rows.start, cols.stop - cols.start)
        keep[index] = span >= min_span
    return keep[labels]


def preprocess_single_char(
    image_bytes: bytes,
    strategy: str = DEFAULT_PREPROCESS_STRATEGY,
) -> Image.Image:
    """
    预处理单字图片

    Args:
        image_bytes: 图片字节数据

    Returns:
        PIL.Image: 处理后的正方形图片 (1024x1024)
    """
    if not image_bytes:
        raise ValueError("上传图片为空")

    try:
        image = Image.open(BytesIO(image_bytes))
    except Exception as exc:
        raise ValueError("无法识别图片格式") from exc

    width, height = image.size
    if width <= 0 or height <= 0:
        raise ValueError("图片尺寸无效")
    if width * height > MAX_IMAGE_PIXELS:
        raise ValueError("图片像素过大，请压缩到 2500 万像素以内")

    try:
        image = ImageOps.exif_transpose(image)
        image.load()
    except Exception as exc:
        raise ValueError("图片文件损坏或无法读取") from exc

    # Some transparent PNGs store both the background and the ink as black.
    alpha = None
    if "A" in image.getbands() or "transparency" in image.info:
        alpha = image.convert("RGBA").getchannel("A")
        if not alpha.getbbox():
            raise NoInkError("transparent")
        if alpha.getextrema()[0] == 255:
            alpha = None

    # 转换为灰度图
    if image.mode != "L":
        image = image.convert("L")

    # 反转颜色（假设墨迹是黑色的，背景是白色的）
    # 先自动判断是否需要反转
    arr = np.array(image)
    if arr.mean() > 128:  # 背景亮，需要反转
        image = ImageOps.invert(image)
        arr = np.array(image)

    original_ink = image

    # Autocontrast 增强对比度
    image = ImageOps.autocontrast(image, cutoff=1)

    # 准备数组
    arr = np.array(image)

    # 纹理强度检测：用大尺度高斯估计背景，计算细节层的标准差
    # 这可以检测纸张纹理/噪点强度，作为是否采用背景减法的依据
    def texture_strength(img_arr: np.ndarray, sigma: float = TEXTURE_BG_SIGMA) -> float:
        bg = ndi.gaussian_filter(img_arr.astype(float), sigma=sigma)
        detail = img_arr.astype(float) - bg
        return float(np.std(detail))

    def bg_subtract_and_binarize(img_arr: np.ndarray) -> np.ndarray:
        # 先做小幅高斯模糊以减少高频噪点
        blurred = ndi.gaussian_filter(img_arr.astype(float), sigma=PRE_BLUR_SIGMA)
        bg = ndi.gaussian_filter(blurred, sigma=BG_SIGMA)
        corrected = blurred - bg
        cmin, cmax = corrected.min(), corrected.max()
        if cmax - cmin > 0:
            corrected = 255 * (corrected - cmin) / (cmax - cmin)
        corrected = corrected.astype(np.uint8)
        thresh = filters.threshold_otsu(corrected)
        binary_local = corrected > thresh
        opened_local = morphology.opening(binary_local, morphology.disk(OPENING_RADIUS))
        # 小尺度 closing 用于修复因二值化/背景减法导致的断笔
        closed_local = morphology.closing(opened_local, morphology.disk(BG_CLOSING_RADIUS))
        min_size_local = max(64, int(MIN_SIZE_RATIO * img_arr.size))
        cleaned_local = morphology.remove_small_objects(
            closed_local,
            max_size=min_size_local - 1,
        )
        cleaned_local = morphology.remove_small_holes(
            cleaned_local,
            max_size=min_size_local - 1,
        )
        return cleaned_local

    # 支持 auto、strong、bgsub、original 四种预处理策略。
    strategy = strategy.lower() if strategy else "auto"

    if strategy == "strong":
        # 强去噪：更大的开运算 + 更高 min_size
        # 先小幅模糊，减少锯齿
        arr_blur = ndi.gaussian_filter(arr.astype(float), sigma=PRE_BLUR_SIGMA).astype(np.uint8)
        threshold = filters.threshold_otsu(arr_blur)
        binary0 = arr_blur > threshold
        opened0 = morphology.opening(binary0, morphology.disk(STRONG_OPENING_RADIUS))
        closed0 = morphology.closing(opened0, morphology.disk(1))
        min_size0 = max(128, int(STRONG_MIN_SIZE_RATIO * arr.size))
        cleaned0 = morphology.remove_small_objects(closed0, max_size=min_size0 - 1)
        cleaned0 = morphology.remove_small_holes(cleaned0, max_size=min_size0 - 1)
        binary = cleaned0

    elif strategy == "bgsub":
        binary = bg_subtract_and_binarize(arr)

    elif strategy == "original":
        # 先小幅模糊以减少锯齿
        arr_blur = ndi.gaussian_filter(arr.astype(float), sigma=PRE_BLUR_SIGMA).astype(np.uint8)
        threshold = filters.threshold_otsu(arr_blur)
        binary = arr_blur > threshold
        min_size = max(64, int(0.0005 * arr.size))
        opened = morphology.opening(binary, morphology.disk(2))
        closed = morphology.closing(opened, morphology.disk(1))
        cleaned = morphology.remove_small_objects(closed, max_size=min_size - 1)
        cleaned = morphology.remove_small_holes(cleaned, max_size=min_size - 1)
        binary = cleaned

    else:
        # 'auto'（默认）: 依据纹理强度选择 bg_subtract 路径或原始路径
        if texture_strength(arr) > TEXTURE_THRESHOLD:
            binary = bg_subtract_and_binarize(arr)
        else:
            arr_blur = ndi.gaussian_filter(arr.astype(float), sigma=PRE_BLUR_SIGMA).astype(np.uint8)
            threshold = filters.threshold_otsu(arr_blur)
            binary = arr_blur > threshold
            min_size = max(64, int(MIN_SIZE_RATIO * arr.size))
            opened = morphology.opening(binary, morphology.disk(OPENING_RADIUS))
            closed = morphology.closing(opened, morphology.disk(1))
            cleaned = morphology.remove_small_objects(closed, max_size=min_size - 1)
            cleaned = morphology.remove_small_holes(cleaned, max_size=min_size - 1)
            binary = cleaned

    # Preserve every successful result. Explicit denoising may erase even a
    # continuous stroke on flat paper, but must not bring back paper texture.
    recovered = not binary.any()
    if recovered:
        transparent = alpha.histogram()[0] / arr.size if alpha is not None else 0
        if transparent > 0.8:
            binary = _recover_strokes(alpha, alpha_mask=True)
        else:
            if strategy in {"original", "auto"} or max(original_ink.histogram()) >= 0.8 * arr.size:
                try:
                    binary = _recover_strokes(original_ink)
                except ValueError:
                    if transparent < 0.2:
                        raise
            if not binary.any() and transparent >= 0.2:
                binary = _recover_strokes(alpha, alpha_mask=True)

    # 找墨迹 bbox
    rows = np.any(binary, axis=1)
    cols = np.any(binary, axis=0)

    if not np.any(rows) or not np.any(cols):
        raise NoInkError("empty_after_filter")

    y0, y1 = np.where(rows)[0][[0, -1]]
    x0, x1 = np.where(cols)[0][[0, -1]]
    # numpy 切片右边界不包含末位像素。
    y1 += 1
    x1 += 1

    # 裁剪 + 10% 边距
    height = y1 - y0
    width = x1 - x0
    margin_y = int(height * 0.1)
    margin_x = int(width * 0.1)

    # 确保边界有效
    img_h, img_w = arr.shape
    y0 = max(0, y0 - margin_y)
    y1 = min(img_h, y1 + margin_y)
    x0 = max(0, x0 - margin_x)
    x1 = min(img_w, x1 + margin_x)

    # 裁剪墨迹区域
    cropped = binary[y0:y1, x0:x1]

    # 居中填充为正方形
    size = max(cropped.shape)
    padded = np.zeros((size, size), dtype=bool)
    y_offset = (size - cropped.shape[0]) // 2
    x_offset = (size - cropped.shape[1]) // 2
    padded[y_offset : y_offset + cropped.shape[0], x_offset : x_offset + cropped.shape[1]] = (
        cropped
    )

    # 缩放到 1024x1024
    # 先转换为 uint8
    padded_uint8 = (padded * 255).astype(np.uint8)
    image = Image.fromarray(padded_uint8, mode="L")
    image = image.resize((GLYPH_SIZE, GLYPH_SIZE), Image.Resampling.LANCZOS)

    # A very long hairline may disappear on the 1024 px grid or during TTF smoothing.
    # Only in that case project its centreline and give it a one-pixel margin.
    if recovered and not smooth_contour(np.asarray(image) >= 128).any():
        ys, xs = np.nonzero(padded)
        raster = np.zeros((GLYPH_SIZE, GLYPH_SIZE), dtype=bool)
        raster[ys * GLYPH_SIZE // size, xs * GLYPH_SIZE // size] = True
        raster = ndi.binary_dilation(raster, structure=morphology.disk(1))
        if not smooth_contour(raster).any():
            raise NoInkError("lost_after_smoothing")
        image = Image.fromarray(raster.astype(np.uint8) * 255)

    # 反转回来（背景白，墨迹黑）
    image = ImageOps.invert(image)

    return image
