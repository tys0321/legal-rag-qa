"""Scanned legal PDFs may contain intentionally blank pages."""
import numpy as np

from app.services.library_reader import _blank_page


def test_blank_pdf_page_does_not_require_ocr() -> None:
    assert _blank_page(np.full((200, 120, 3), 255, dtype=np.uint8))
    assert _blank_page(np.full((200, 120, 3), 250, dtype=np.uint8))
    dusty = np.full((200, 120, 3), 255, dtype=np.uint8)
    dusty[50, 50] = 20
    assert _blank_page(dusty)


def test_page_with_text_marks_is_not_blank() -> None:
    pixels = np.full((200, 120, 3), 255, dtype=np.uint8)
    pixels[80:83, 20:100] = 0
    assert not _blank_page(pixels)
