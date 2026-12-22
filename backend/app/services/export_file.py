"""把 Markdown 草稿导出为 Word（.docx）或 PDF。"""
from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

if TYPE_CHECKING:
    from fpdf import FPDF

from app.core.errors import AppError

_FONT_CANDIDATES = [
    Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"),
    Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
    Path(r"C:\Windows\Fonts\msyh.ttc"),
    Path(r"C:\Windows\Fonts\msyh.ttf"),
    Path(r"C:\Windows\Fonts\simsun.ttc"),
]


_INLINE = re.compile(r"(?<!\*)\*\*([^*\n]+)\*\*(?!\*)|`([^`\n]+)`")


def _plain(line: str) -> str:
    return _INLINE.sub(lambda m: m[1] or m[2], line)


def _blocks(title: str, markdown: str):
    """只合并与主标题相同的首标题，保留文书抬头、后续同名小节和手写换行。"""
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", title + markdown):
        raise AppError("文书包含无法导出的控制字符，请检查正文", 422)
    title = title.strip() or "导出文档"
    yield "title", title
    at_start = True
    for raw in markdown.splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.fullmatch(r"-{3,}", line):
            yield "rule", ""
            continue
        if line == ">" or line.startswith("> "):
            if line[1:].strip():
                yield "quote", line[1:].strip()
            continue
        heading = re.fullmatch(r"(#{1,6})\s+(.+)", line)
        if heading:
            level, text = heading.groups()
            if not (at_start and _plain(text) == title):
                yield "h" + str(min(len(level), 3)), text
        elif re.fullmatch(r"\*\*[^*]{1,80}\*\*", line):
            yield "h3", line[2:-2]
        else:
            yield "p", line
        at_start = False


# 字号、行距、段前和段后间距，单位为磅。两种导出共享层级和留白。
_LAYOUT = {
    "title": (19, 30, 0, 10),
    "h1": (16, 25, 9, 5),
    "h2": (14, 23, 7, 4),
    "h3": (12, 21, 5, 3),
    "p": (11.5, 20, 0, 4),
    "sign": (11.5, 22, 3, 2),
    "quote": (10.5, 18, 0, 7),
}


def _word_styles(doc) -> dict:
    styles = {}
    for kind, (size, height, before, after) in _LAYOUT.items():
        style = doc.styles.add_style("Draft " + kind, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = doc.styles["Normal"]
        heading = kind.startswith("h") or kind == "title"
        style.font.name = "Arial"
        fonts = style.element.get_or_add_rPr().rFonts
        fonts.set(qn("w:eastAsia"), "微软雅黑" if heading else "宋体")
        style.font.size = Pt(size)
        style.font.bold = heading
        style.font.color.rgb = RGBColor.from_string("485A70" if kind == "quote" else "182331")
        fmt = style.paragraph_format
        fmt.alignment = WD_ALIGN_PARAGRAPH.CENTER if kind == "title" else WD_ALIGN_PARAGRAPH.LEFT
        if kind == "sign":
            fmt.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        fmt.space_before, fmt.space_after = Pt(before), Pt(after)
        fmt.line_spacing = Pt(height)
        fmt.keep_with_next = heading
        fmt.widow_control = True
        if kind == "quote":
            fmt.left_indent = Mm(4)
        if kind.startswith("h"):
            level = OxmlElement("w:outlineLvl")
            level.set(qn("w:val"), str(int(kind[1]) - 1))
            style.element.get_or_add_pPr().append(level)
        styles[kind] = style
    return styles


def _word_border(para, side: str) -> None:
    borders = OxmlElement("w:pBdr")
    edge = OxmlElement("w:" + side)
    for key, value in {"val": "single", "sz": "6", "space": "5", "color": "A6B5C6"}.items():
        edge.set(qn("w:" + key), value)
    borders.append(edge)
    para._p.get_or_add_pPr().append(borders)


def to_docx(title: str, markdown: str) -> bytes:
    return word_blocks(list(_blocks(title, markdown)), markdown=True)


def word_blocks(blocks: list[tuple[str, str]], *, markdown: bool = False) -> bytes:
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = Mm(25)
    section.top_margin = section.bottom_margin = Mm(22)
    styles = _word_styles(doc)
    separator = False
    for index, (kind, text) in enumerate(blocks):
        if kind == "rule":
            separator = True
            continue
        para = doc.add_paragraph(style=styles[kind])
        if separator:
            _word_border(para, "top")
            para.paragraph_format.space_before = Pt(12)
            separator = False
        elif kind == "quote":
            _word_border(para, "left")
        if kind == "sign":
            para.paragraph_format.keep_with_next = index + 1 < len(blocks)
        if not markdown or kind == "title":
            para.add_run(text)
            continue
        offset = 0
        for match in _INLINE.finditer(text):
            if match.start() > offset:
                para.add_run(text[offset:match.start()])
            run = para.add_run(match[1] or match[2])
            if match[1]:
                run.bold = True
            offset = match.end()
        if offset < len(text):
            para.add_run(text[offset:])
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _find_font() -> Path:
    for path in _FONT_CANDIDATES:
        if path.exists():
            return path
    raise AppError("服务器未安装中文字体，暂时无法导出 PDF", 503)


def _wrap_chinese(pdf: FPDF, text: str, width: float) -> str:
    """按本行字体的字宽折行，避免常见中文标点单独出现在行首。"""
    widths: dict[str, float] = {}
    lines = []
    start = 0
    while start < len(text):
        used = 0.0
        end = start
        while end < len(text):
            char = text[end]
            if char not in widths:
                widths[char] = pdf.get_string_width(char)
            used += widths[char]
            if used > width:
                break
            end += 1
        if end < len(text):
            limit = max(start + 1, end - 3)
            while end > limit and (
                text[end] in "。，：；、！？）】》”’" or text[end - 1] in "（【《“‘"
            ):
                end -= 1
        end = max(start + 1, end)
        lines.append(text[start:end])
        start = end
    return "\n".join(lines)


def to_pdf(title: str, markdown: str) -> bytes:
    return pdf_blocks(list(_blocks(title, markdown)), markdown=True)


def pdf_blocks(blocks: list[tuple[str, str]], *, markdown: bool = False) -> bytes:
    from fpdf import FPDF

    font = _find_font()
    pdf = FPDF(format="A4")
    pdf.set_margins(25, 22, 25)
    pdf.set_auto_page_break(auto=True, margin=22)
    pdf.add_font("zh", fname=str(font))
    bold = font.with_name("msyhbd.ttc") if font.name == "msyh.ttc" else None
    if bold and bold.exists():
        pdf.add_font("zh", style="B", fname=str(bold))
    else:
        bold = None
    pdf.add_page()
    separator = False
    for index, (kind, text) in enumerate(blocks):
        if kind == "rule":
            separator = True
            continue
        size, height, before, after = _LAYOUT[kind]
        heading = kind.startswith("h") or kind == "title"
        pdf.set_font("zh", style="B" if heading and bold else "", size=size)
        pdf.set_text_color(*(72, 90, 112) if kind == "quote" else (24, 35, 49))
        gap = (12 if separator else before) / pdf.k
        line_height = height / pdf.k
        # 小标题或分隔线后至少留一行正文，防止单独落在页底。
        reserve = 9 if heading or separator else 0
        if kind == "sign":
            reserve = (len(blocks) - index - 1) * (height + before + after) / pdf.k
        if pdf.will_page_break(gap + line_height + reserve):
            pdf.add_page()
        pdf.set_draw_color(166, 181, 198)
        if separator:
            pdf.line(pdf.l_margin, pdf.y + 1, pdf.w - pdf.r_margin, pdf.y + 1)
            separator = False
        if gap:
            pdf.ln(gap)
        if kind == "quote":
            pdf.line(pdf.x, pdf.y, pdf.x, pdf.y + line_height)
            pdf.set_x(pdf.x + 4)
        content = text if not markdown or kind == "title" else _plain(text)
        width = pdf.w - pdf.r_margin - pdf.x - 2 * pdf.c_margin
        # 默认两端对齐会把中英文间仅有的几个空格撑满整行。
        pdf.multi_cell(
            0, line_height, "\n".join(_wrap_chinese(pdf, line, width) for line in content.split("\n")),
            align={"title": "C", "sign": "R"}.get(kind, "L"), wrapmode="CHAR", new_x="LMARGIN",
        )
        pdf.ln(after / pdf.k)
    if not markdown and pdf.fonts["zh"].missing_glyphs:
        raise AppError("PDF 字体缺少部分字符，请下载 Word 并核对字体", 422)
    return bytes(pdf.output())
