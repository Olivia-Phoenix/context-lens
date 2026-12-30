"""Command-line installer for context-lens (wraps ``uv tool``).

Usage (from the repo, or anywhere with ``--repo PATH``):

    uv run python scripts/install.py             # install a built copy (normal)
    uv run python scripts/install.py --editable  # editable install for development
    uv run python scripts/install.py --uninstall # remove the installed tool

After a normal install, ``context-lens`` is available on PATH via ``uv tool``
and works from any directory.  The installer verifies the installed command by
running ``context-lens --help`` and exits non-zero if anything fails.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

PACKAGE = "context-lens"
REPO_ROOT = Path(__file__).resolve().parent.parent

Runner = Callable[..., subprocess.CompletedProcess]


def build_commands(
    uv: str, root: Path, editable: bool = False, uninstall: bool = False
) -> list[list[str]]:
    """The ``uv`` command sequence for an install or uninstall."""
    if uninstall:
        return [[uv, "tool", "uninstall", PACKAGE]]
    cmd = [uv, "tool", "install", "--force"]
    if editable:
        cmd.append("--editable")
    cmd.append(str(root))
    return [cmd]


def find_shim(uv: str, runner: Runner = subprocess.run) -> str | None:
    """Locate the installed context-lens executable (via uv's tool bin dir)."""
    try:
        result = runner(
            [uv, "tool", "dir", "--bin"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return shutil.which(PACKAGE)
    if result.returncode == 0 and result.stdout.strip():
        bindir = result.stdout.strip().splitlines()[-1].strip()
        found = shutil.which(PACKAGE, path=bindir)
        if found:
            return found
        for name in (PACKAGE + ".exe", PACKAGE):
            candidate = Path(bindir) / name
            if candidate.is_file():
                return str(candidate)
        return None
    return shutil.which(PACKAGE)


def main(
    argv: Sequence[str] | None = None,
    runner: Runner = subprocess.run,
    which: Callable[[str], str | None] = shutil.which,
) -> int:
    parser = argparse.ArgumentParser(
        prog="install.py",
        description="Install or uninstall context-lens as a uv tool.",
    )
    parser.add_argument("--editable", "-e", action="store_true",
                        help="Editable install (changes in the repo take effect immediately).")
    parser.add_argument("--uninstall", action="store_true",
                        help="Uninstall the context-lens tool.")
    parser.add_argument("--repo", metavar="PATH", default=str(REPO_ROOT),
                        help="Path to the context-lens repository (default: this repo).")
    parser.add_argument("--uv", metavar="PATH", default="uv",
                        help="Path to the uv executable (default: uv on PATH).")
    args = parser.parse_args(list(argv) if argv is not None else None)

    uv_path = which(args.uv)
    if uv_path is None and Path(args.uv).is_file():
        uv_path = str(Path(args.uv))
    if uv_path is None:
        print(
            f"install: uv not found ({args.uv!r}); install uv first "
            "(https://docs.astral.sh/uv/)",
            file=sys.stderr,
        )
        return 1

    root = Path(args.repo).resolve()
    if not args.uninstall and not (root / "pyproject.toml").is_file():
        print(f"install: {root} does not look like the context-lens repo", file=sys.stderr)
        return 1

    commands = build_commands(uv_path, root, editable=args.editable, uninstall=args.uninstall)
    for cmd in commands:
        print("install: running:", " ".join(cmd), flush=True)
        try:
            result = runner(cmd)
        except OSError as exc:
            print(f"install: could not run uv: {exc}", file=sys.stderr)
            return 1
        if result.returncode != 0:
            print(f"install: command failed (exit {result.returncode})", file=sys.stderr)
            if not args.uninstall:
                print(
                    "install: if the installed context-lens is still running, stop it "
                    "and retry (the running tool can lock its files on Windows)",
                    file=sys.stderr,
                )
            return 1

    if args.uninstall:
        print("install: uninstalled context-lens")
        return 0

    shim = find_shim(uv_path, runner)
    if not shim:
        print("install: installed, but context-lens was not found in uv's bin directory",
              file=sys.stderr)
        return 1
    try:
        check = runner(
            [shim, "--help"], capture_output=True, text=True, encoding="utf-8", timeout=30
        )
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"install: could not verify {shim}: {exc}", file=sys.stderr)
        return 1
    if check.returncode != 0:
        detail = (check.stderr or check.stdout or "").strip()
        print(
            f"install: installed command failed to run (exit {check.returncode})"
            + (f": {detail}" if detail else ""),
            file=sys.stderr,
        )
        return 1
    print(f"install: context-lens installed at {shim}")
    print("install: run `context-lens` (add --session ID / --port N / --no-open as needed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
