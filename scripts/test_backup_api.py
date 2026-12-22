"""兼容旧命令，使用临时目录和模拟业务数据运行快照测试。"""
from pathlib import Path

if __name__ == "__main__":
    import pytest

    target = Path(__file__).resolve().parents[1] / "backend/tests/test_snapshot.py"
    raise SystemExit(pytest.main(["-q", f"{target}::test_api_roundtrip"]))
