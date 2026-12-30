"""Tests for scripts/install.py (uv tool wrapper), using a fake runner."""

from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "install.py"
_spec = importlib.util.spec_from_file_location("context_lens_install", SCRIPT)
install = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(install)


class FakeRunner:
    def __init__(self, bindir=None, fail_install=False, help_code=0, help_err=""):
        self.calls = []
        self.bindir = bindir
        self.fail_install = fail_install
        self.help_code = help_code
        self.help_err = help_err

    def __call__(self, cmd, **kwargs):
        cmd = list(cmd)
        self.calls.append(cmd)
        if cmd[1:] == ["tool", "dir", "--bin"]:
            return subprocess.CompletedProcess(cmd, 0, str(self.bindir or "") + "\n", "")
        if cmd[1:] == ["tool", "uninstall", "context-lens"]:
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if cmd[1:3] == ["tool", "install"]:
            if self.fail_install:
                return subprocess.CompletedProcess(cmd, 1, "", "uv failed")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        # Anything else is the verification call on the installed shim.
        return subprocess.CompletedProcess(cmd, self.help_code, "usage", self.help_err)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    (root / "pyproject.toml").write_text("[project]\nname='context-lens'\n", encoding="utf-8")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    shim = bindir / ("context-lens.exe" if os.name == "nt" else "context-lens")
    shim.write_text("shim", encoding="utf-8")
    if os.name != "nt":
        shim.chmod(0o755)
    return root, bindir, shim


def _which_uv(name):
    return "uv" if name == "uv" else None


def test_build_commands():
    root = Path("/x/repo")
    r = str(root)
    assert install.build_commands("uv", root) == [["uv", "tool", "install", "--force", r]]
    assert install.build_commands("uv", root, editable=True) == [
        ["uv", "tool", "install", "--force", "--editable", r]
    ]
    assert install.build_commands("uv", root, uninstall=True) == [
        ["uv", "tool", "uninstall", "context-lens"]
    ]


def test_install_success_verifies_shim(repo, capsys):
    root, bindir, shim = repo
    runner = FakeRunner(bindir=bindir)
    rc = install.main(["--repo", str(root)], runner=runner, which=_which_uv)
    assert rc == 0
    out = capsys.readouterr().out
    assert "tool install --force" in out
    assert "context-lens installed at" in out
    assert ["uv", "tool", "install", "--force", str(root)] in runner.calls
    help_call = runner.calls[-1]
    assert help_call[1:] == ["--help"]
    assert help_call[0].lower().endswith("context-lens.exe" if os.name == "nt" else "context-lens")


def test_install_editable(repo):
    root, bindir, _ = repo
    runner = FakeRunner(bindir=bindir)
    rc = install.main(["--repo", str(root), "--editable"], runner=runner, which=_which_uv)
    assert rc == 0
    install_call = next(c for c in runner.calls if c[1:3] == ["tool", "install"])
    assert "--editable" in install_call
    assert install_call[-1] == str(root)


def test_install_failure_propagates(repo, capsys):
    root, bindir, _ = repo
    runner = FakeRunner(bindir=bindir, fail_install=True)
    rc = install.main(["--repo", str(root)], runner=runner, which=_which_uv)
    assert rc == 1
    assert "command failed" in capsys.readouterr().err


def test_install_verify_failure(repo, capsys):
    root, bindir, _ = repo
    runner = FakeRunner(bindir=bindir, help_code=2, help_err="boom")
    rc = install.main(["--repo", str(root)], runner=runner, which=_which_uv)
    assert rc == 1
    err = capsys.readouterr().err
    assert "failed to run" in err and "boom" in err


def test_install_missing_shim(repo, capsys):
    root, _, _ = repo
    runner = FakeRunner(bindir=repo[0] / "empty-bin")
    rc = install.main(["--repo", str(root)], runner=runner, which=_which_uv)
    assert rc == 1
    assert "not found" in capsys.readouterr().err


def test_install_missing_uv(repo, capsys):
    root, _, _ = repo
    runner = FakeRunner(bindir=repo[1])
    rc = install.main(["--repo", str(root)], runner=runner, which=lambda name: None)
    assert rc == 1
    assert "uv not found" in capsys.readouterr().err


def test_install_bad_repo(tmp_path, capsys):
    rc = install.main(["--repo", str(tmp_path)], runner=FakeRunner(), which=_which_uv)
    assert rc == 1
    assert "does not look like" in capsys.readouterr().err


def test_uninstall(capsys):
    runner = FakeRunner()
    rc = install.main(["--uninstall"], runner=runner, which=_which_uv)
    assert rc == 0
    assert runner.calls == [["uv", "tool", "uninstall", "context-lens"]]
    assert "uninstalled" in capsys.readouterr().out
