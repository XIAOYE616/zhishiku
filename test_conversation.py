"""Compatibility entry for isolated regression tests.

The old example mutated production data during import. This entry has no
import-time writes, model loads or external requests.
"""
import subprocess
import sys
from pathlib import Path


if __name__ == "__main__":
    raise SystemExit(subprocess.call([sys.executable, "-m", "pytest", 'tests/test_chat_lifecycle.py', "-q"],
        cwd=Path(__file__).resolve().parent))
