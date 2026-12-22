"""单写入进程的本地索引。不可变版本完成校验后，原子替换当前版本指针。"""
from __future__ import annotations

import hashlib
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import re
from uuid import uuid4

import numpy as np

FILES = ("vectors.npy", "meta.jsonl")
MANIFEST = "manifest.json"
POINTER = "CURRENT.json"
logger = logging.getLogger("index")


def _digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _write(path: Path, data: bytes) -> None:
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _validate(matrix: np.ndarray, rows: list[dict]) -> None:
    if matrix.ndim != 2 or matrix.dtype != np.float32 or (len(rows) and not matrix.shape[1]):
        raise ValueError("索引向量格式或维度无效")
    if len(rows) != len(matrix):
        raise ValueError("索引向量与元数据数量不一致")
    if not np.isfinite(matrix).all():
        raise ValueError("索引向量包含非有限数值")
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in
                                               ("id", "doc_id", "title", "text", "category")):
            raise ValueError("索引元数据缺失必要字段")
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("索引存在重复的片段编号")


def read_index(directory: Path, model: str, *, legacy: bool = False) -> tuple[np.ndarray, list[dict]]:
    """仅无清单的旧格式允许跳过模型与摘要校验。"""
    manifest = None
    if not legacy or (directory / MANIFEST).exists():
        manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("format") != 1:
            raise ValueError("不支持的索引清单格式")
        if manifest.get("model") != model:
            raise ValueError("索引模型与当前配置不同，请切换回原模型或在新目录重新入库")
        if manifest.get("sha256") != {name: _digest(directory / name) for name in FILES}:
            raise ValueError("索引文件校验失败，请核对备份或回退版本")
    matrix = np.load(directory / FILES[0], allow_pickle=False)
    with (directory / FILES[1]).open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    _validate(matrix, rows)
    if manifest and (manifest.get("count"), manifest.get("dimension")) != matrix.shape:
        raise ValueError("索引片段数或维度与清单不符")
    return matrix, rows


def _discard(directory: Path) -> None:
    """只清理由本模块生成的文件，绝不递归删除用户目录。"""
    try:
        for name in (*FILES, MANIFEST):
            (directory / name).unlink(missing_ok=True)
        directory.rmdir()
    except OSError:
        logger.warning("未能清理旧索引版本 %s", directory.name)


class IndexFiles:
    def __init__(self, root: Path, model: str):
        self.root = root
        self.model = model
        self.pointer = root / POINTER
        self.versions = root / "versions"

    def current(self) -> tuple[str | None, str | None]:
        if not self.pointer.exists():
            if any((self.root / name).exists() for name in FILES):
                if not all((self.root / name).is_file() for name in FILES):
                    raise ValueError("旧索引缺少向量文件或元数据")
                return "legacy", None
            return None, None
        data = json.loads(self.pointer.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not data.get("active"):
            raise ValueError("索引指针缺少活动版本")
        current, previous = data["active"], data.get("previous")
        for name in (current, previous):
            if name is not None and (not isinstance(name, str) or not re.fullmatch(r"legacy|[a-f0-9]{32}", name)):
                raise ValueError("索引版本号无效")
        return current, previous

    def directory(self, version: str) -> Path:
        return self.root if version == "legacy" else self.versions / version

    def read(self, version: str):
        return read_index(self.directory(version), self.model, legacy=version == "legacy")

    def _switch(self, active: str, previous: str | None):
        tmp = self.root / f".current-{uuid4().hex}.tmp"
        try:
            _write(tmp, json.dumps({"active": active, "previous": previous}).encode())
            os.replace(tmp, self.pointer)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise

    def rollback(self) -> str:
        active, previous = self.current()
        if not previous:
            raise ValueError("没有可回退的索引版本")
        self.read(previous)
        self._switch(previous, active)
        return previous

    @contextmanager
    def publish(self, expected: str | None, matrix: np.ndarray, rows: list[dict]):
        active, previous = self.current()
        if expected != active:
            raise RuntimeError("索引已切换，请重新加载后再写入")
        _validate(matrix, rows)
        version = uuid4().hex
        directory = self.directory(version)
        directory.mkdir(parents=True)
        try:
            with (directory / FILES[0]).open("xb") as stream:
                np.save(stream, matrix, allow_pickle=False)
                stream.flush()
                os.fsync(stream.fileno())
            with (directory / FILES[1]).open("x", encoding="utf-8") as stream:
                for row in rows:
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            manifest = {
                "format": 1, "model": self.model, "count": len(rows), "dimension": matrix.shape[1],
                "sha256": {name: _digest(directory / name) for name in FILES},
            }
            _write(directory / MANIFEST, json.dumps(manifest).encode())
            self.read(version)
            self._switch(version, active)
            try:
                yield version
            except BaseException:
                if active:
                    self._switch(active, previous)
                else:
                    self.pointer.unlink()
                raise
        except BaseException:
            # 切换时进程可能被打断，绝不移除已经被指针选中的目录。
            if self.current()[0] != version:
                _discard(directory)
            raise
        if previous and previous != "legacy" and previous != active:
            _discard(self.directory(previous))
