"""本地法规批量读取。根据文件内容识别格式，不启动 Office 或执行宏。"""
import re
import struct
from pathlib import Path
from zipfile import ZipFile

from lxml import etree
import numpy as np
from app.services.chunker import ParsedDoc, detect_category


def _blank_page(pixels):
    """Treat white pages with only scan dust as empty, rather than missing legal text."""
    luminance = np.min(pixels[..., :3], axis=2)
    return float(np.mean(luminance < 245)) < 0.0005 and float(np.std(luminance)) < 2.0


def _word_binary(path):
    import olefile

    with olefile.OleFileIO(str(path)) as doc:
        word = doc.openstream("WordDocument").read()
        flags = struct.unpack_from("<H", word, 10)[0]
        if flags & 0x100 or word[:2] != b"\xec\xa5":
            raise ValueError("unsupported_word")
        table = doc.openstream("1Table" if flags & 512 else "0Table").read()
    # Word 97+ FIB, fcClx / lcbClx. 只读取正文范围，不读批注和文件残留。
    size = struct.unpack_from("<I", word, 76)[0]
    start, length = struct.unpack_from("<II", word, 418)
    clx = table[start:start+length]
    pos = 0
    while clx[pos] == 1:
        pos += 3 + struct.unpack_from("<H", clx, pos+1)[0]
    if clx[pos] != 2:
        raise ValueError("invalid_clx")
    n = struct.unpack_from("<I", clx, pos+1)[0]
    data = clx[pos+5:pos+5+n]
    if n < 16 or n != len(data) or (n-4) % 12:
        raise ValueError("invalid_piece_table")
    count = (n-4)//12
    cp = struct.unpack_from(f"<{count+1}I", data)
    pieces = []
    for i in range(count):
        if cp[i] >= size:
            break
        offset = struct.unpack_from("<I", data, (count+1)*4 + i*8 + 2)[0]
        compressed = offset & 0x40000000
        offset &= 0x3fffffff
        if compressed:
            offset //= 2
        width = 1 if compressed else 2
        end = offset + width * (min(size, cp[i+1]) - cp[i])
        if not offset <= end <= len(word):
            raise ValueError("invalid_piece")
        pieces.append(word[offset:end].decode("cp1252" if compressed else "utf-16le", errors="replace"))
    return re.sub(r"[\x00-\x06\x08\x0e-\x1f]", "", "".join(pieces).replace("\x07", "\n"))


def _office(path):
    with path.open("rb") as f:
        head = f.read(16)
    if head.startswith(b"\xd0\xcf"):
        return _word_binary(path)
    if head.startswith(b"{\\rtf"):
        from striprtf.striprtf import rtf_to_text
        return rtf_to_text(path.read_bytes().decode("latin1"), encoding="gbk", errors="replace")
    if head.startswith(b"<!DOCTYPE"):
        from lxml import html
        return "\n".join(html.fromstring(path.read_bytes()).itertext())
    if head.startswith(b"PK"):
        with ZipFile(path) as doc:
            raw = doc.read("word/document.xml")
    else:
        raw = path.read_bytes()
    tree = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True))
    return "\n".join("".join(t.text or "" for t in p.iter("{*}t")) for p in tree.iter("{*}p"))


def read_local(path: Path, root: Path, ocr=False):
    doc = ParsedDoc(path.relative_to(root).as_posix(), path.stem, detect_category(path, root))
    missing = []
    def append(text, page):
        for line in text.splitlines():
            if line.strip():
                doc.paragraphs.append(line.strip())
                doc.page_of_para.append(page)

    if path.suffix.lower() != ".pdf":
        append(_office(path), 0)
    else:
        import pypdfium2 as pdf
        with pdf.PdfDocument(path) as file:
            for i in range(len(file)):
                page = file[i]
                try:
                    layer = page.get_textpage()
                    text = layer.get_text_bounded().strip()
                    layer.close()
                    blank = False
                    if not text and ocr:
                        from app.services.ocr import ocr_array
                        image = page.render(scale=min(2.0, 1800/max(page.get_size())))
                        pixels = image.to_numpy()
                        blank = _blank_page(pixels)
                        if not blank:
                            text = "\n".join(ocr_array(pixels))
                        image.close()
                    if not text and not blank:
                        missing.append(i+1)
                    append(text, i+1)
                finally:
                    page.close()
    doc.meta["missing"] = missing
    return doc
