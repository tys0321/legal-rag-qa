"""OCR 服务：基于 RapidOCR（onnxruntime）识别扫描件 PDF。

惰性加载模型，首次使用下载；识别失败/未启用时回退文本模式。
"""
from __future__ import annotations

import logging
import os
import sys
from functools import lru_cache
from typing import Any

from app.core.config import settings

logger = logging.getLogger("service.ocr")
_cpu_fallback = None


def _cpu_engine():
    """Create a CPU-only RapidOCR engine for pages the DirectML path cannot run."""
    global _cpu_fallback
    if _cpu_fallback is not None:
        return _cpu_fallback
    from rapidocr_onnxruntime import RapidOCR
    import rapidocr_onnxruntime.utils as utils

    original = utils.InferenceSession

    def cpu_session(model, sess_options=None, providers=None, **kwargs):
        if sess_options is not None:
            sess_options.enable_mem_pattern = False
            import onnxruntime as ort
            sess_options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        return original(model, sess_options=sess_options, providers=["CPUExecutionProvider"], **kwargs)

    utils.InferenceSession = cpu_session
    try:
        _cpu_fallback = RapidOCR()
    finally:
        utils.InferenceSession = original
    return _cpu_fallback


@lru_cache(maxsize=1)
def get_ocr() -> Any | None:
    """惰性加载 RapidOCR 引擎；不可用时返回 None。"""
    if not settings.ocr_enabled:
        return None
    try:
        dml_path = os.getenv("LAW_OCR_DML_PATH", "").strip()
        if dml_path and dml_path not in sys.path:
            sys.path.insert(0, dml_path)
        import onnxruntime as ort
        from rapidocr_onnxruntime import RapidOCR

        if dml_path:
            import rapidocr_onnxruntime.utils as utils
            original = utils.InferenceSession

            def dml_session(model, sess_options=None, providers=None, **kwargs):
                sess_options.enable_mem_pattern = False
                sess_options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                return original(model, sess_options=sess_options,
                                providers=["DmlExecutionProvider", "CPUExecutionProvider"], **kwargs)

            utils.InferenceSession = dml_session

        logger.info("初始化 RapidOCR…")
        try:
            engine = RapidOCR()
        finally:
            if dml_path:
                utils.InferenceSession = original
        logger.info("RapidOCR 就绪")
        return engine
    except Exception as exc:  # noqa: BLE001
        logger.warning("OCR 初始化失败，回退文本模式: %s", exc)
        return None


def ocr_image(image_bytes: bytes) -> list[str]:
    """识别单张图片，返回文本行列表。"""
    engine = get_ocr()
    if engine is None:
        return []
    try:
        result, _ = engine(image_bytes)
        if not result:
            return []
        # result: [[box, text, score], ...]
        return [str(row[1]) for row in result if len(row) >= 2 and row[1]]
    except Exception as exc:  # noqa: BLE001
        logger.warning("OCR 单页识别失败: %s", exc)
        return []


def ocr_pdf_page(page: Any) -> list[str]:
    """对 pdfplumber 页面对象做 OCR（渲染为图片后识别）。"""
    engine = get_ocr()
    if engine is None:
        return []
    try:
        # 高 DPI 渲染保证识别质量
        img = page.to_image(resolution=220)
        pil_img = img.original.convert("RGB")
        # 用 numpy 转换到内存，避免依赖 PIL 的 png 编码器
        import io

        import numpy as np

        arr = np.asarray(pil_img)
        buf = io.BytesIO()
        np.save(buf, arr, allow_pickle=False)
        # RapidOCR 直接接收 ndarray 或 bytes
        return ocr_array(arr)
    except Exception as exc:  # noqa: BLE001
        logger.warning("OCR 页面渲染失败: %s", exc)
        return []


def ocr_array(arr) -> list[str]:
    """识别 numpy 数组图像。"""
    engine = get_ocr()
    if engine is None:
        return []
    import cv2

    height, width = arr.shape[:2]
    images = [arr]
    if max(height, width) > 900:
        # Large or unusually dense scans can exceed ONNX Runtime's temporary
        # allocation budget. Retry once at lower resolution before giving up.
        images.append(cv2.resize(arr, (max(1, round(width * 0.65)), max(1, round(height * 0.65))),
                                 interpolation=cv2.INTER_AREA))
    for image in images:
        try:
            result, _ = engine(image)
            lines = [str(row[1]) for row in (result or []) if len(row) >= 2 and row[1]]
            if lines:
                return lines
        except Exception as exc:  # noqa: BLE001
            logger.warning("OCR 数组识别失败: %s", exc)
            if os.getenv("LAW_OCR_DML_PATH"):
                try:
                    result, _ = _cpu_engine()(image)
                    lines = [str(row[1]) for row in (result or []) if len(row) >= 2 and row[1]]
                    if lines:
                        return lines
                except Exception as cpu_exc:  # noqa: BLE001
                    logger.warning("CPU OCR 回退失败: %s", cpu_exc)
    return []
