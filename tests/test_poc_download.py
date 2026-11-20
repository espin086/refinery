"""PoC download verifies every file against its pinned SHA-256 (no network: a fake opener)."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import pytest

from refinery.poc import download as dl


def _fake_files(payloads: dict[str, bytes]) -> tuple[dl.PocFile, ...]:
    return tuple(
        dl.PocFile(name, "org/repo", "train", hashlib.sha256(data).hexdigest(), len(data), "MIT")
        for name, data in payloads.items()
    )


def test_download_fetches_missing_files_and_verifies(tmp_path: Path, monkeypatch):
    payloads = {"a.parquet": b"alpha" * 100, "b.parquet": b"beta" * 50}
    monkeypatch.setattr(dl, "FILES", _fake_files(payloads))
    calls: list[str] = []

    order = iter(f.name for f in dl.FILES)  # fake files share one URL, so serve by order

    def opener_in_order(req):
        calls.append(req.full_url)
        return io.BytesIO(payloads[next(order)])

    paths = dl.download(tmp_path, opener=opener_in_order)
    assert [p.name for p in paths] == ["a.parquet", "b.parquet"]
    assert all(dl.sha256_file(p) == hashlib.sha256(payloads[p.name]).hexdigest() for p in paths)
    assert len(calls) == 2
    # second call: files already verified, nothing fetched
    dl.download(tmp_path, opener=lambda req: pytest.fail("must not refetch verified files"))


def test_download_refuses_a_changed_upstream_file(tmp_path: Path, monkeypatch):
    good = b"pinned contents"
    monkeypatch.setattr(dl, "FILES", _fake_files({"x.parquet": good}))
    with pytest.raises(ValueError, match="does not match pinned"):
        dl.download(tmp_path, opener=lambda req: io.BytesIO(b"tampered contents"))


def test_pinned_files_cover_the_three_public_datasets():
    repos = {f.repo for f in dl.FILES}
    assert repos == {
        "nvidia/Nemotron-PII",
        "gretelai/synthetic_pii_finance_multilingual",
        "bitext/Bitext-customer-support-llm-chatbot-training-dataset",
    }
    assert all(
        len(f.sha256) == 64 and f.url.startswith("https://huggingface.co/") for f in dl.FILES
    )


def test_core_ports_are_runtime_importable_protocols():
    from refinery.core import ports

    for name in ("Detector", "PreLabeler", "GrantLedger", "LabelStore"):
        assert hasattr(getattr(ports, name), "__mro__")
