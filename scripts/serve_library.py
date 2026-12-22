"""Run the web build with the verified vector index and the optional full-text supplement."""
import argparse
import os
import secrets
import subprocess
import time
from contextlib import closing, contextmanager, nullcontext
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def preview_database():
    """Fresh local-only MySQL for a temporary phone demonstration."""
    import pymysql
    name = "legal-preview-" + secrets.token_hex(5)
    os.environ.update(MYSQL_DATABASE="phone_demo", MYSQL_HOST="127.0.0.1", MYSQL_USER="preview",
                      MYSQL_PASSWORD=secrets.token_urlsafe(32), SOLE_ADMIN_USERNAME=secrets.token_hex(24))
    subprocess.run(["docker", "run", "-d", "--rm", "--name", name,
                    "-p", "127.0.0.1::3306", "-e", "MYSQL_DATABASE", "-e", "MYSQL_USER",
                    "-e", "MYSQL_PASSWORD", "-e", "MYSQL_ROOT_PASSWORD", "mysql:8.0",
                    "--innodb-buffer-pool-size=64M", "--character-set-server=utf8mb4",
                    "--collation-server=utf8mb4_unicode_ci"],
                   env={**os.environ, "MYSQL_ROOT_PASSWORD": secrets.token_urlsafe(32)}, check=True)
    try:
        port = subprocess.check_output(["docker", "port", name, "3306/tcp"], text=True).strip().split(":")[-1]
        os.environ["MYSQL_PORT"] = port
        for _ in range(90):
            try:
                with closing(pymysql.connect(host="127.0.0.1", port=int(port), user="preview",
                                             password=os.environ["MYSQL_PASSWORD"], database="phone_demo",
                                             connect_timeout=2, read_timeout=3)):
                    break
            except pymysql.MySQLError:
                time.sleep(1)
        else:
            raise SystemExit("Preview database did not start")
        yield
    finally:
        subprocess.run(["docker", "stop", name], check=False)


def main():
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--preview", action="store_true", help="use a temporary isolated MySQL container")
    parser.add_argument("--db", type=Path, default=ROOT / "data/library-full/laws.sqlite3")
    extended = ((ROOT / "data/public_laws_v3").is_dir()
                and (ROOT / "data/vector_public_v3/CURRENT.json").is_file())
    parser.add_argument("--source", type=Path, default=ROOT / ("data/public_laws_v3" if extended else "data/public_laws"))
    parser.add_argument("--vectors", type=Path, default=ROOT / ("data/vector_public_v3" if extended else "data/vector_public_v1"))
    args = parser.parse_args()
    if not (ROOT / "frontend/dist/index.html").is_file():
        parser.error("Build the frontend first")
    if not args.db.is_file() or not args.source.is_dir() or not args.vectors.is_dir():
        parser.error("Check --source, --vectors and --db")
    os.environ.update(KB_SOURCE_DIR=str(args.source.resolve()), VECTOR_STORE_DIR=str(args.vectors.resolve()),
                      LAW_LIBRARY_DB=str(args.db.resolve()), HF_HUB_OFFLINE="1", RERANK_MODE="heuristic")
    sys.path.insert(0, str(ROOT / "backend"))
    with preview_database() if args.preview else nullcontext():
        serve(args)


def serve(args):
    import uvicorn
    from app.services.library_search import _open
    from app.repositories.vector_store import get_store
    with closing(_open(args.db)) as db:
        count = db.execute("SELECT count(*) FROM files WHERE chunks>0").fetchone()[0]
    if not count or not get_store().stats()["chunk_count"]:
        raise SystemExit("Empty search index")
    print(f"Supplemental library contains {count} documents with text", flush=True)
    uvicorn.run("app.main:app", host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
