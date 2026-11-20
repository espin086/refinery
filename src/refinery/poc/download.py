"""Download the public PoC datasets and verify them against pinned checksums.

The files are the Hugging Face parquet conversions read on 2026-11-20. A changed upstream
file fails the checksum instead of silently changing the proof run.
"""

from __future__ import annotations

import hashlib
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_BASE = "https://huggingface.co/datasets/{repo}/resolve/refs%2Fconvert%2Fparquet/default/{split}/0000.parquet"


@dataclass(frozen=True)
class PocFile:
    name: str
    repo: str
    split: str
    sha256: str
    size: int
    license: str

    @property
    def url(self) -> str:
        return _BASE.format(repo=self.repo, split=self.split)


FILES: tuple[PocFile, ...] = (
    PocFile(
        "nem_train.parquet",
        "nvidia/Nemotron-PII",
        "train",
        "9cb1a88c339ab84ddbc35ccdde4f6bb713300f5585881f9e02b8db1e0dfdbece",
        156334329,
        "CC-BY-4.0",
    ),
    PocFile(
        "nem_test.parquet",
        "nvidia/Nemotron-PII",
        "test",
        "1a4b0512ecb5370f0992d29d0f9c07351e6de13f0d7ea33bb18cecb984780247",
        150968398,
        "CC-BY-4.0",
    ),
    PocFile(
        "gretel_train.parquet",
        "gretelai/synthetic_pii_finance_multilingual",
        "train",
        "89bfe27e37e50098347f47f974e5e43f64a521f38171b618600ea7aa9b4fa430",
        48377012,
        "Apache-2.0",
    ),
    PocFile(
        "gretel_test.parquet",
        "gretelai/synthetic_pii_finance_multilingual",
        "test",
        "014e1057978f030fce4f4cad7c93b9e3377fd0ded713d2bf4c7de00e3e3c8c72",
        5422540,
        "Apache-2.0",
    ),
    PocFile(
        "bitext.parquet",
        "bitext/Bitext-customer-support-llm-chatbot-training-dataset",
        "train",
        "b640524f835054627cf9eb0071f456cf3399b8cb7efe0712de426f33ed4bd8b4",
        6048908,
        "CDLA-Sharing-1.0",
    ),
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(directory: Path, opener: Any = urllib.request.urlopen) -> list[Path]:
    """Download missing files into `directory`, verify every file, return their paths."""
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for f in FILES:
        path = directory / f.name
        if not path.exists() or sha256_file(path) != f.sha256:
            tmp = path.with_suffix(".part")
            req = urllib.request.Request(f.url, headers={"User-Agent": "refinery-poc"})  # noqa: S310 (fixed https URLs)
            with opener(req) as resp, tmp.open("wb") as out:
                shutil.copyfileobj(resp, out)
            tmp.replace(path)
        got = sha256_file(path)
        if got != f.sha256:
            raise ValueError(f"{f.name}: checksum {got} does not match pinned {f.sha256}")
        paths.append(path)
    return paths
