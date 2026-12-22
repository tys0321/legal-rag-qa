"""从公开发布页按条号构建独立、可离线校验的法规选编。"""
from __future__ import annotations

import argparse
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.citation_verify import article_key

CATALOG = ROOT / "configs" / "public_laws.json"
DEFAULT = ROOT / "data" / "public_laws"
_HEADING = re.compile(r"^第[零〇一二三四五六七八九十百千0-9]+(?:分编|[条编章节])")
_BREAKS = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "td"}


class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"style", "script", "noscript"}:
            self.hidden += 1
        if tag in _BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"style", "script", "noscript"}:
            self.hidden = max(0, self.hidden - 1)
        if tag in _BREAKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data.replace("\n", " "))


def articles(html):
    parser = Paragraphs()
    parser.feed(html)
    parser.close()
    data = {}
    current = None
    for line in "".join(parser.parts).splitlines():
        line = re.sub(r"\s+", "", line)
        if not line:
            continue
        match = _HEADING.match(line)
        if match:
            current = None
            if match[0].endswith("条"):
                key = article_key(match[0])
                if key:
                    current = []
                    data.setdefault(key[0], []).append(current)
                    line = line[:match.end()] + " " + line[match.end():]
        if current is not None:
            current.append(line)
    return data


def select(html, item):
    available = articles(html)
    if set(available) != set(range(1, item["count"] + 1)):
        raise ValueError(f"{item['title']} 全文条号不连续或版本改变")
    selected = []
    for section in item["ranges"].split(","):
        ends = [int(n) for n in section.split("-")]
        for num in range(ends[0], ends[-1] + 1):
            matches = available[num]
            if len(matches) != 1:
                raise ValueError(f"{item['title']} 第{num}条重复")
            line = "".join(matches[0])
            if not line.endswith("。") or "�" in line or len(line) > (760 if item.get("official_docx") else 600):
                raise ValueError(f"{item['title']} 第{num}条正文或边界异常")
            selected.append(line)
    return ("\n\n".join(selected) + "\n").encode("utf-8")


def relative_path(item):
    for field in ("category", "title"):
        if not item[field] or re.search(r'[\\/:*?"<>|]|^\.{1,2}$', item[field]):
            raise ValueError("选编文件名非法")
    return Path(item["category"]) / (item["title"] + ".md")


def check(directory, catalog):
    paths = {relative_path(item) for item in catalog}
    if not paths or len(paths) != len(catalog):
        raise ValueError("选编目录为空或存在重复文件名")
    if not directory.is_dir() or paths != {p.relative_to(directory) for p in directory.rglob("*") if p.is_file()}:
        raise ValueError("选编文件不完整或含有其他文档")
    count = 0
    for item in catalog:
        data = (directory / relative_path(item)).read_bytes()
        if (directory / relative_path(item)).is_symlink() or hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError(f"{item['title']} 与已记录的选编不同，需人工复核")
        count += len(data.split(b"\n\n"))
    return count


def docx_html(path):
    from html import escape
    from app.services.library_reader import _office

    text = _office(path).replace("\u200b", "")
    return "".join(f"<p>{escape(line)}</p>" for line in text.splitlines())


def compare_official(directory, catalog, official):
    """将已校验选编和国家法律法规数据库下载的 DOCX 逐条对照。不能据此更新有效日期。"""

    def comparable(data):
        return data.decode("utf8").translate(str.maketrans("：（）", ":()"))

    for item in catalog:
        path = directory / relative_path(item)
        html = docx_html(official / (item["title"] + ".docx"))
        local = comparable(path.read_bytes()).split("\n\n")
        other = comparable(select(html, item)).split("\n\n")
        if local != other:
            raise ValueError(f"{item['title']} 选编与国家法律法规数据库下载件不一致，需逐条复核")


def download(url):
    import httpx
    from urllib.parse import urlsplit

    parsed = urlsplit(url)
    if parsed.scheme != "https" or not (parsed.hostname or "").endswith(".gov.cn"):
        raise ValueError("公开选编仅从目录指定的政府 HTTPS 页面获取")
    response = httpx.get(url, timeout=30)
    response.raise_for_status()
    raw = response.content
    legacy = re.search(br"gb2312|gbk", raw[:1600], re.I)
    return raw.decode("gb18030" if legacy else "utf-8")


def build(directory, catalog, fetch=download, *, official=None):
    if directory.exists():
        raise FileExistsError("输出目录已存在，请用 check 复核或改用空路径")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".law-build-", dir=directory.parent) as temp:
        root = Path(temp) / "kb"
        for item in catalog:
            path = root / relative_path(item)
            path.parent.mkdir(parents=True, exist_ok=True)
            html = (docx_html(official / (item["title"] + ".docx"))
                    if item.get("official_docx") else fetch(item["url"]))
            path.write_bytes(select(html, item))
        count = check(root, catalog)
        root.rename(directory)
    return count


def verify_index(store, directory, catalog):
    """逐条检查选编与索引相符，防止误连其他索引或混入演示资料。"""
    expected = {}
    for item in catalog:
        data = (directory / relative_path(item)).read_text(encoding="utf-8")
        for line in data.strip().split("\n\n"):
            expected[item["title"], line.split(" ", 1)[0]] = line
    rows = store._metas
    if not expected or len(rows) != len(expected) or {
            (r["title"], r["article"]): r["text"] for r in rows
    } != expected:
        raise ValueError("索引与选编内容不一致，请使用独立的新索引重新入库")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("fetch", "check", "index", "query"))
    parser.add_argument("--dir", type=Path, default=DEFAULT)
    parser.add_argument("--official-dir", type=Path, help="按完整法名保存的官方 DOCX 目录，fetch 时增加选编，check 时比对正文")
    parser.add_argument("--index-dir", type=Path, help="index 需要尚不存在的新索引目录")
    parser.add_argument("--question", help="query 使用的检索问题")
    args = parser.parse_args()
    if args.official_dir and args.action not in ("check", "fetch"):
        parser.error("--official-dir 仅用于 check 或 fetch")
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    if args.action == "fetch":
        if not args.official_dir:
            catalog = [item for item in catalog if not item.get("official_docx")]
        count = build(args.dir, catalog, official=args.official_dir)
    else:
        # 允许校验未安装增补文件的旧目录。新下载仍须包含并核验全部文件。
        catalog = [item for item in catalog
                   if not item.get("optional") or (args.dir / relative_path(item)).exists()]
        count = check(args.dir, catalog)
    print(f"verified documents={len(catalog)} articles={count}")
    if args.official_dir and args.action == "check":
        compare_official(args.dir, catalog, args.official_dir)
        print(f"matched official text articles={count}")
    if args.action not in {"index", "query"}:
        return
    if args.index_dir is None or args.dir.resolve() in args.index_dir.resolve().parents:
        parser.error("--index-dir 需要选编目录外的新路径")
    import os
    os.environ["HF_HUB_OFFLINE"] = "1"
    from app.core.config import settings
    from app.services.ingest import ingest_documents
    from app.repositories.vector_store import get_store
    from app.services.embeddings import is_embedder_ready

    if not is_embedder_ready():
        parser.error("请先准备本地嵌入模型")
    settings.kb_source_dir = args.dir.resolve()
    settings.vector_store_dir = args.index_dir.resolve()
    if args.action == "query":
        from app.services.effective import normalize_hit
        if not args.index_dir.is_dir() or not (args.question or "").strip():
            parser.error("query 需要已有的 --index-dir 和非空的 --question")
        settings.rerank_mode = "heuristic"
        store = get_store()
        verify_index(store, args.dir, catalog)
        urls = {item["title"]: item["url"] for item in catalog}
        for hit in map(normalize_hit, store.search(args.question, top_k=3)):
            print(f"《{hit['title']}》 {hit['effective_status']}\n{hit['text']}\n{urls[hit['title']]}")
        return
    if args.index_dir.exists():
        parser.error("index 只写入全新的目录")
    settings.vector_store_dir.mkdir(parents=True)
    stats = ingest_documents(settings.kb_source_dir)
    store = get_store()
    if stats["parsed_fail"] or stats["chunks_added"] != count:
        raise SystemExit("入库或条号完整性检查失败，请勿启用该索引")
    verify_index(store, args.dir, catalog)
    print(f"indexed articles={count} directory={settings.vector_store_dir}")


if __name__ == "__main__":
    main()
