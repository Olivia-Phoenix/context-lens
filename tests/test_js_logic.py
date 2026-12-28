import shutil
import subprocess
from pathlib import Path

import pytest

NODE_TEST = Path(__file__).parent / "js" / "logic.test.cjs"


def test_frontend_pure_logic_with_node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    result = subprocess.run(
        [node, "--test", str(NODE_TEST)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
