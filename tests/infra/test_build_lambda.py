"""build_lambda.py with pip mocked: no network."""

from __future__ import annotations

import importlib.util
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def build_lambda():
    spec = importlib.util.spec_from_file_location(
        "build_lambda", ROOT / "scripts" / "build_lambda.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def fake_src(tmp_path: Path) -> Path:
    src = tmp_path / "src" / "refinery"
    for rel in [
        "__init__.py", "config.py", "core/ids.py", "handlers/parse.py", "handlers/web/upload.html",
        "aws/tenant.py", "cli/main.py", "training/train.py", "poc/download.py",
        "core/__pycache__/ids.cpython-312.pyc",
    ]:  # fmt: skip
        path = src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# {rel}\n")
    return src


def fake_pip(target: Path) -> None:
    (target / "pydantic").mkdir(parents=True)
    (target / "pydantic" / "__init__.py").write_text("# pydantic\n")
    (target / "pydantic" / "__pycache__").mkdir()
    (target / "pydantic" / "__pycache__" / "x.pyc").write_text("x")


def test_zip_contents(build_lambda, fake_src, tmp_path, monkeypatch):
    monkeypatch.setattr(build_lambda, "pip_install", fake_pip)
    monkeypatch.setattr(
        build_lambda, "collect_package", lambda: _orig_collect(build_lambda)(fake_src)
    )
    out = build_lambda.main(tmp_path / "build" / "lambda.zip")
    names = zipfile.ZipFile(out).namelist()
    assert names == sorted(names)
    assert "refinery/handlers/parse.py" in names
    assert "refinery/handlers/web/upload.html" in names
    assert "refinery/core/ids.py" in names
    assert "pydantic/__init__.py" in names
    assert not any(
        n.startswith(("refinery/cli/", "refinery/training/", "refinery/poc/")) for n in names
    )
    assert not any("__pycache__" in n or n.endswith(".pyc") for n in names)


def _orig_collect(build_lambda):
    def collect(src):
        files = {}
        for path in sorted(src.rglob("*")):
            if path.is_file() and not build_lambda._skip(path, src):
                files[f"refinery/{path.relative_to(src).as_posix()}"] = path
        return files

    return collect


def test_zip_is_deterministic(build_lambda, fake_src, tmp_path, monkeypatch):
    monkeypatch.setattr(build_lambda, "pip_install", fake_pip)
    monkeypatch.setattr(
        build_lambda, "collect_package", lambda: _orig_collect(build_lambda)(fake_src)
    )
    first = build_lambda.main(tmp_path / "a" / "lambda.zip").read_bytes()
    second = build_lambda.main(tmp_path / "b" / "lambda.zip").read_bytes()
    assert first == second
    for info in zipfile.ZipFile(tmp_path / "a" / "lambda.zip").infolist():
        assert info.date_time == (2020, 1, 1, 0, 0, 0)


def test_pip_command(build_lambda, monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(build_lambda.subprocess, "run", lambda cmd, check: seen.update(cmd=cmd))
    build_lambda.pip_install(tmp_path)
    cmd = seen["cmd"]
    assert "manylinux2014_aarch64" in cmd and "--only-binary=:all:" in cmd
    assert cmd[cmd.index("--python-version") + 1] == "3.12"
    assert "pydantic" in cmd


def test_real_package_excludes_cli(build_lambda):
    names = build_lambda.collect_package()
    assert not any(
        n.startswith(("refinery/cli/", "refinery/training/", "refinery/poc/")) for n in names
    )
    assert not any("__pycache__" in n for n in names)
