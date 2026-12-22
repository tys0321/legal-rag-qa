"""Offline checks from any working directory, using this Python environment."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("npm is required to run frontend scripts")
    env = {**os.environ, "PYTHONUTF8": "1", "HF_HUB_OFFLINE": "1", "RERANK_MODE": "heuristic"}
    steps = [
        [sys.executable, "-B", "scripts/generate_admin_types.py", "--check"],
        [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "backend/tests",
         "-m", "not mysql", "-q", "--tb=short"],
        [npm, "--prefix", "frontend", "test"],
        [npm, "--prefix", "frontend", "run", "build"],
    ]
    for command in steps:
        print("+", subprocess.list2cmdline(command), flush=True)
        code = subprocess.run(command, cwd=ROOT, env=env).returncode
        if code:
            return code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
