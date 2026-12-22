"""Build a resumable, local, supplemental FTS index without rewriting the vector store."""
import argparse
import os
import re
import sqlite3
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import settings
from app.services.chunker import chunk_document
from app.services.library_reader import read_local
from app.services.effective import status_for_index


def terms(text):
    return " ".join(re.findall(r"(?=([\w]{2}))", text.lower()))


def setup(db):
    db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;
        CREATE TABLE IF NOT EXISTS files(
            id TEXT PRIMARY KEY, stamp TEXT, state TEXT, chunks INTEGER, missing INTEGER, error TEXT
        );
        CREATE TABLE IF NOT EXISTS sections(
            id INTEGER PRIMARY KEY, file TEXT, title TEXT, category TEXT,
            article TEXT, page INTEGER, text TEXT, status TEXT
        );
        CREATE INDEX IF NOT EXISTS by_file ON sections(file);
        CREATE INDEX IF NOT EXISTS by_title ON sections(title,article);
        CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(name,body,detail=none);
    """)


def save(db, key, stamp, doc, error="", ocr=False):
    chunks = chunk_document(doc) if doc else []
    missing = len(doc.meta["missing"]) if doc else 0
    state = "failed" if error else "ocr" if missing and not ocr else "partial" if missing and chunks else "ok" if chunks else "empty"
    if doc:
        status = status_for_index(doc.title, "\n".join(doc.paragraphs[:6])).status
    with db:
        db.execute("DELETE FROM terms WHERE rowid IN (SELECT id FROM sections WHERE file=?)", (key,))
        db.execute("DELETE FROM sections WHERE file=?", (key,))
        for part in chunks:
            row = db.execute("INSERT INTO sections VALUES(NULL,?,?,?,?,?,?,?)",
                             (key, part.title, part.category, part.article, part.page, part.text, status))
            db.execute("INSERT INTO terms(rowid,name,body) VALUES(?,?,?)",
                       (row.lastrowid, terms(part.title), terms(part.text)))
        db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?)",
                   (key, stamp, state, len(chunks), missing, error))


def _init_ocr():
    # RapidOCR 1.2.3 doesn't expose ORT thread counts. Limit them only in these workers.
    dml_path = os.getenv("LAW_OCR_DML_PATH", "").strip()
    if dml_path and dml_path not in sys.path:
        sys.path.insert(0, dml_path)
    import cv2
    import onnxruntime as ort
    import rapidocr_onnxruntime.utils as utils

    def options():
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        return opts

    cv2.setNumThreads(1)
    utils.SessionOptions = options


def _read(job):
    root, key, stamp = job
    try:
        return key, stamp, read_local(root / key, root, True), ""
    except Exception as exc:
        return key, stamp, None, type(exc).__name__


def run(root, target, retry=False, skip_ocr=False, workers=2):
    if not root.is_dir():
        raise SystemExit("Missing source folder")
    target.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(target, timeout=30)
    setup(db)
    files = sorted((p for p in root.rglob("*") if p.suffix.lower() in {".docx", ".pdf"} and p.is_file()),
                   key=lambda p: (p.suffix.lower() == ".pdf", p.relative_to(root).parts[0] == "地方法规", str(p)))
    start = time.monotonic()
    print("source files", len(files), flush=True)
    def index_text():
        for i, path in enumerate(files, 1):
            key = path.relative_to(root).as_posix()
            st = path.stat()
            stamp = f"{st.st_mtime_ns}-{st.st_size}"
            before = db.execute("SELECT stamp,state FROM files WHERE id=?", (key,)).fetchone()
            if before and before[0] == stamp and (not retry or before[1] in ("ok", "ocr")):
                continue
            try:
                doc = read_local(path, root)
            except Exception as exc:
                save(db, key, stamp, None, type(exc).__name__)
            else:
                save(db, key, stamp, doc)
            if i % 250 == 0:
                print("text", i, round(time.monotonic()-start), flush=True)

    index_text()
    if not skip_ocr:
        jobs = [(root, key, stamp) for key, stamp in db.execute(
            "SELECT id,stamp FROM files WHERE state='ocr' ORDER BY missing")]
        with ProcessPoolExecutor(max_workers=workers, initializer=_init_ocr) as pool:
            for i, (key, stamp, doc, error) in enumerate(pool.map(_read, jobs), 1):
                if error:
                    with db:
                        db.execute("UPDATE files SET state='partial', error=? WHERE id=?", (error, key))
                else:
                    save(db, key, stamp, doc, ocr=True)
                if i % 10 == 0:
                    print("ocr", i, len(jobs), round(time.monotonic()-start), flush=True)
    print(db.execute("SELECT state,count(*),sum(chunks),sum(missing) FROM files GROUP BY state").fetchall(), flush=True)
    db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=settings.kb_source_dir)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--retry", action="store_true")
    parser.add_argument("--skip-ocr", action="store_true")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    run(args.root, args.db, args.retry, args.skip_ocr, args.workers)
