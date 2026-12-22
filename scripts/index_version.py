"""Inspect the configured local index. Stop API and ingest writers before --rollback."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import settings  # noqa: E402
from app.repositories.index_files import IndexFiles  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rollback", metavar="VERSION", help="切换至明确指定的上一版本，需先停止所有写入")
    args = parser.parse_args()
    files = IndexFiles(settings.vector_store_dir, settings.embedding_model)
    active, previous = files.current()
    print(f"directory={files.root.resolve()} active={active} previous={previous}")
    if args.rollback:
        if args.rollback != previous:
            parser.error("指定版本与当前记录的上一版本不一致")
        active = files.rollback()
        print(f"active={active}")
    if active:
        matrix, rows = files.read(active)
        print(f"verified chunks={len(rows)} dimension={matrix.shape[1]}")


if __name__ == "__main__":
    main()
