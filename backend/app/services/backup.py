"""版本快照服务：创建/列出/恢复/删除系统快照（无需 git）。

快照内容（zip 打包，带时间戳存 data/backups/）：
- mysql_dump.json → 用户/会话/消息等业务表（MySQL）
- vectorstore/    → 知识库向量索引（meta.jsonl + vectors.npy）
- uploads/        → 用户上传的文档

先校验快照，再切换索引和上传文件。若 MySQL 恢复报错，回退文件变更。
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager, nullcontext
from tempfile import TemporaryDirectory
import json
import logging
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from app.core.config import PROJECT_ROOT, settings
from app.repositories import database as db
from app.repositories.index_files import FILES, MANIFEST, read_index
from app.repositories.vector_store import get_store, restoring_index

logger = logging.getLogger("service.backup")

BACKUP_DIR = PROJECT_ROOT / "data" / "backups"
MYSQL_DUMP_NAME = "mysql_dump.json"


def _now() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _snapshot_path(name: str) -> Path:
    if not name.startswith("snapshot_") or any(not (c.isalnum() or c in " -_") for c in name):
        raise FileNotFoundError("快照不存在")
    return BACKUP_DIR / f"{name}.zip"


@contextmanager
def _write_archive(path: Path):
    """全部写入成功后再让快照出现在列表中。"""
    partial = path.with_suffix(".partial")
    try:
        with zipfile.ZipFile(partial, "x", zipfile.ZIP_DEFLATED) as archive:
            yield archive
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)


def create_snapshot(description: str = "") -> dict:
    """创建快照。返回 {name, path, size, created_at, description}。"""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    name = f"snapshot_{_now()}_{uuid4().hex[:10]}"
    if description:
        safe = "".join(c for c in description if c.isalnum() or c in " -_")
        name = f"{name}_{safe[:30]}"

    zip_path = _snapshot_path(name)
    with _write_archive(zip_path) as zf:
        dump = db.dump_tables()
        zf.writestr(
            MYSQL_DUMP_NAME,
            json.dumps(dump, ensure_ascii=False, indent=2),
        )
        get_store().archive(zf)
        src = settings.upload_dir
        if src.is_dir():
            for f in sorted(src.rglob("*")):
                if f.is_file() and not f.is_symlink():
                    zf.write(f, arcname=f"uploads/{f.relative_to(src).as_posix()}")
        zf.writestr(
            "snapshot.json",
            json.dumps(
                {
                    "name": name,
                    "description": description,
                    "created_at": _now(),
                    "engine": "mysql",
                    "index_format": 1,
                },
                ensure_ascii=False,
            ),
        )

    size_mb = round(zip_path.stat().st_size / (1024 * 1024), 2)
    logger.info("创建快照 %s (%.2f MB)", name, size_mb)
    return {
        "name": name,
        "path": str(zip_path),
        "size_mb": size_mb,
        "created_at": _now(),
        "description": description,
    }


def list_snapshots() -> list[dict]:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    snapshots = []
    for zip_path in sorted(BACKUP_DIR.glob("snapshot_*.zip"), reverse=True):
        try:
            with zipfile.ZipFile(zip_path) as zf:
                info = json.loads(zf.read("snapshot.json").decode("utf-8"))
        except Exception:  # noqa: BLE001
            info = {"name": zip_path.stem, "description": "", "created_at": ""}
        snapshots.append(
            {
                "name": zip_path.stem,
                "description": info.get("description", ""),
                "created_at": info.get("created_at", ""),
                "size_mb": round(zip_path.stat().st_size / (1024 * 1024), 2),
            }
        )
    return snapshots


def delete_snapshot(name: str) -> bool:
    try:
        _snapshot_path(name).unlink()
    except FileNotFoundError:
        return False
    logger.info("删除快照 %s", name)
    return True


def restore_snapshot(name: str) -> dict:
    """只发布完整索引，兼容旧快照内的扁平双文件。恢复时应暂停写入。"""
    path = _snapshot_path(name)
    root = settings.upload_dir.resolve()
    root.parent.mkdir(parents=True, exist_ok=True)
    restored = []
    with zipfile.ZipFile(path) as zf, TemporaryDirectory(dir=root.parent) as tmp:
        staging = Path(tmp)
        uploads = []
        info = json.loads(zf.read("snapshot.json")) if "snapshot.json" in zf.namelist() else {}
        versioned = "index_format" in info
        if versioned and info["index_format"] != 1:
            raise ValueError("无法识别快照中的索引版本")
        payload = json.loads(zf.read(MYSQL_DUMP_NAME))
        if not isinstance(payload, dict) or not isinstance(payload.get("users"), list):
            raise ValueError("快照缺少可恢复的用户表")
        restored.append(MYSQL_DUMP_NAME)
        for member in zf.namelist():
            if member in ("snapshot.json", MYSQL_DUMP_NAME) or member.endswith("/"):
                continue
            clean = Path(member)
            if len(clean.parts) < 2 or ".." in clean.parts or clean.is_absolute():
                raise ValueError(f"快照含非法路径: {member}")
            if clean.parts[0] == "vectorstore":
                if len(clean.parts) != 2 or clean.name not in (*FILES, MANIFEST):
                    continue
                target = staging / clean.name
            elif clean.parts[0] == "uploads":
                dest = root.joinpath(*clean.parts[1:])
                if not dest.resolve().is_relative_to(root) or dest.is_symlink():
                    raise ValueError(f"快照路径越界: {member}")
                target = staging / f"incoming-{len(uploads)}"
                uploads.append((target, dest))
            else:
                raise ValueError(f"快照含未知目录: {member}")
            with zf.open(member) as src, target.open("xb") as out:
                shutil.copyfileobj(src, out)
            restored.append(member)

        has_index = any((staging / f).exists() for f in (*FILES, MANIFEST))
        pending = nullcontext()
        if versioned and not (staging / MANIFEST).is_file():
            raise ValueError("快照缺少索引清单")
        if has_index:
            if not all((staging / f).is_file() for f in FILES):
                raise ValueError("快照索引不完整")
            matrix, rows = read_index(staging, settings.embedding_model, legacy=True)
            pending = restoring_index(matrix, rows)

        with pending, ExitStack() as undo:
            for i, (target, dest) in enumerate(uploads):
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    if not dest.is_file():
                        raise ValueError("上传文件与已有目录冲突")
                    original = staging / f"previous-{i}"
                    dest.replace(original)
                    undo.callback(original.replace, dest)
                else:
                    undo.callback(dest.unlink, missing_ok=True)
                target.replace(dest)
            db.restore_tables(payload)
            undo.pop_all()

    logger.info("恢复快照 %s：%d 个条目", name, len(restored))
    return {"ok": True, "name": name, "restored_files": restored, "count": len(restored)}
