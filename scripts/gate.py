"""Cross-platform verification gate for context-lens.

Runs the pytest suite and the explicit node frontend-logic test with timeouts.
Exits non-zero on any failure, including a missing ``node`` (the in-pytest JS
test skips itself when node is absent; this gate does not allow that skip to
hide a broken frontend-logic check).

Usage (from anywhere): ``uv run python scripts/gate.py``
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTEST_TIMEOUT = 300
NODE_TIMEOUT = 60


def run(label: str, cmd: list[str], timeout: int) -> bool:
    print(f"== {label}: {' '.join(cmd)}", flush=True)
    try:
        result = subprocess.run(cmd, cwd=ROOT, timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"FAIL: {label} timed out after {timeout}s", file=sys.stderr)
        return False
    except OSError as exc:
        print(f"FAIL: {label} could not run: {exc}", file=sys.stderr)
        return False
    if result.returncode != 0:
        print(f"FAIL: {label} exited {result.returncode}", file=sys.stderr)
        return False
    print(f"ok: {label}", flush=True)
    return True


def main() -> int:
    py_cmd = [sys.executable, "-m", "pytest", "-q"]
    if not run("pytest", py_cmd, PYTEST_TIMEOUT):
        return 1

    node = shutil.which("node")
    if not node:
        print(
            "FAIL: node not found on PATH; frontend logic test cannot run",
            file=sys.stderr,
        )
        return 1
    node_test = ROOT / "tests" / "js" / "logic.test.cjs"
    if not run("node logic test", [node, "--test", str(node_test)], NODE_TIMEOUT):
        return 1

    print("gate: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
