"""Compare a local archive with exported NPC metadata. Never certify a file by title."""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata
from zipfile import BadZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services.library_reader import _office


def key(title):
    return re.sub(r"\s+", "", title)


def dates(text):
    text = key(unicodedata.normalize("NFKC", text))
    # Only inspect the preamble. Dates from operative articles may describe unrelated events.
    head = re.split(r"第一条(?!之)|目录", text, maxsplit=1)[0][:2400]
    found = set()
    for y, m, d in re.findall(r"(\d{4})年(\d{1,2})月(\d{1,2})日", head):
        try:
            found.add(date(int(y), int(m), int(d)).isoformat())
        except ValueError:
            pass
    return found


def classify(matches, found, stamp, checked):
    valid = [r for r in matches if r["sxx"] == 3]
    if not matches:
        return "未匹配", None
    if all(r["sxx"] == 1 for r in matches):
        return "同名版本均已废止", None
    if not valid:
        return "无同名有效版本", None
    if len(valid) > 1:
        return "多个同名有效版本", None
    current = valid[0]
    if current.get("sxrq") and current["sxrq"] > checked:
        return "尚未施行", current
    published = current.get("gbrq")
    if published and published > stamp:
        return "公布晚于本地文件", current
    if published and published in found:
        return "题注含现版公布日", current
    if any(r["sxx"] in (1, 2) and r.get("gbrq") in found for r in matches):
        return "题注仅匹配旧版", current
    return "仅法名分类匹配", current


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "db", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--catalog", type=Path, nargs="+", required=True)
    parser.add_argument("--expected", type=int, required=True)
    parser.add_argument("--checked", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    items = {}
    for folder in args.catalog:
        for page in folder.glob("*.json"):
            for r in json.loads(page.read_text("utf-8-sig")):
                if items.setdefault(r["bbbs"], r) != r:
                    raise ValueError("Official metadata conflict")
    if len(items) != args.expected:
        raise ValueError(f"Expected {args.expected} unique versions, received {len(items)}")
    by_name = defaultdict(list)
    for row in items.values():
        by_name[row["flxz"], key(row["title"])].append(row)
    checked = str(args.checked)
    db = sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)
    files = db.execute("SELECT id,stamp,state,chunks,missing FROM files ORDER BY id").fetchall()
    local = {p.relative_to(args.root).as_posix() for p in args.root.rglob("*") if p.is_file()}
    if local != {r[0] for r in files}:
        raise ValueError("File list changed")
    counts = Counter()
    blocked = {}
    args.out.mkdir(exist_ok=True, parents=True)
    with (args.out / "files.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["文件", "索引状态", "片段", "缺页", "识别条号", "目录核对", "题注日期线索",
                         "有效版公布日", "有效版施行日", "有效版编号", "全部匹配版本及状态", "核对日期"])
        for filename, stamp, state, chunks, missing in files:
            p = args.root / filename
            st = p.stat()
            if stamp != f"{st.st_mtime_ns}-{st.st_size}":
                raise ValueError(f"File changed: {filename}")
            category = filename.split("/")[0]
            matches = by_name[category, key(p.stem)]
            first = db.execute("SELECT text FROM sections WHERE file=? ORDER BY id LIMIT 6", (filename,))
            header = "".join(r[0] for r in first)
            if p.suffix.lower() == ".docx":
                try:
                    header = _office(p)
                except (ValueError, OSError, BadZipFile, SyntaxError, KeyError):
                    pass
            found = dates(header)
            modified = datetime.fromtimestamp(st.st_mtime, timezone(timedelta(hours=8))).date()
            label, current = classify(matches, found, str(modified), checked)
            counts[label] += 1
            current = current or {}
            if label not in {"题注含现版公布日", "仅法名分类匹配"}:
                blocked[filename] = label
            has_article = db.execute("SELECT 1 FROM sections WHERE file=? AND article!='' LIMIT 1",
                                     (filename,)).fetchone()
            writer.writerow([filename, state, chunks, missing, int(bool(has_article)), label,
                             "|".join(sorted(found)), current.get("gbrq"), current.get("sxrq"), current.get("bbbs"),
                             "|".join(f"{r['bbbs']}={r['sxx']}" for r in matches), checked])
    db.close()
    (args.out / "restrictions.json").write_text(json.dumps(
        dict(checked=checked, blocked=blocked), ensure_ascii=False, indent=2), "utf8")
    print(counts)


if __name__ == "__main__":
    main()
