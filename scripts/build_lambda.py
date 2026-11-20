#!/usr/bin/env python3
"""Build build/lambda.zip for the refinery Lambda functions.

The zip holds pydantic (manylinux2014 aarch64 wheels, Python 3.12) plus src/refinery without
the CLI, training and PoC packages. It is deterministic: sorted entries, fixed timestamps,
fixed permissions, so Terraform's source_code_hash only changes when the content does.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "refinery"
DEFAULT_OUT = ROOT / "build" / "lambda.zip"
EXCLUDED_DIRS = {
    "cli",
    "training",
    "poc",
    "ops",
    "hosting",
    "models",
    "frontier",
    "labeling",
    "__pycache__",
}
FIXED_TIME = (2020, 1, 1, 0, 0, 0)
DEPENDENCIES = ["pydantic"]


def pip_install(target: Path) -> None:
    """Install the dependencies for the Lambda runtime (arm64, Python 3.12) into target."""
    subprocess.run(  # noqa: S603 - fixed pip arguments, no user input
        [
            sys.executable, "-m", "pip", "install",
            "--platform", "manylinux2014_aarch64",
            "--implementation", "cp",
            "--python-version", "3.12",
            "--only-binary=:all:",
            "--upgrade",
            "--target", str(target),
            *DEPENDENCIES,
        ],
        check=True,
    )  # fmt: skip


def _skip(path: Path, base: Path) -> bool:
    parts = path.relative_to(base).parts
    return any(p in EXCLUDED_DIRS for p in parts[:-1]) or path.suffix == ".pyc"


def collect_package(src: Path = SRC) -> dict[str, Path]:
    """Map of archive name -> file for src/refinery, minus excluded directories."""
    files: dict[str, Path] = {}
    for path in sorted(src.rglob("*")):
        if path.is_file() and not _skip(path, src):
            files[f"refinery/{path.relative_to(src).as_posix()}"] = path
    return files


def collect_dependencies(target: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for path in sorted(target.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
            files[path.relative_to(target).as_posix()] = path
    return files


def write_zip(entries: dict[str, Path], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(entries):
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, entries[name].read_bytes())


def main(out: Path = DEFAULT_OUT) -> Path:
    out = Path(out)
    work = out.parent / "lambda"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    pip_install(work)
    entries = collect_dependencies(work)
    entries.update(collect_package())
    write_zip(entries, out)
    return out


if __name__ == "__main__":
    print(main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT))
