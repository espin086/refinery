from __future__ import annotations

import json
import struct
from types import SimpleNamespace

import pytest

from refinery.models import security as sec
from refinery.models.security import ModelSecurityError
from refinery.ops import models as ops
from tests.ml.conftest import COMMIT, safetensors_bytes

REPO = "google/gemma-4-E4B-it"


def tree(*items):
    return [SimpleNamespace(path=p, size=s, lfs=lfs) for p, s, lfs in items]


class FakeApi:
    def __init__(self, items):
        self.items = items

    def list_repo_tree(self, repo, revision, recursive, expand):
        assert recursive and expand
        return self.items


def test_refuses_repo_not_on_allowlist():
    with pytest.raises(ModelSecurityError, match="allowlist"):
        sec.verify_revision("someone/gemma-4-E4B-it-fork", COMMIT, FakeApi([]))


@pytest.mark.parametrize("rev", ["main", "v1", "abc123", "A" * 40, "a" * 39, ""])
def test_refuses_unpinned_revision(rev):
    with pytest.raises(ModelSecurityError, match="40-character"):
        sec.verify_revision(REPO, rev, FakeApi([]))


@pytest.mark.parametrize(
    "bad",
    ["pytorch_model.bin", "w.pt", "w.pth", "w.pkl", "w.ckpt", "w.pickle", "w.h5", "w.msgpack"],
)
def test_refuses_non_safetensors_weights(bad):
    api = FakeApi(tree(("model.safetensors", 10, None), (bad, 5, None)))
    with pytest.raises(ModelSecurityError, match="not safetensors"):
        sec.verify_revision(REPO, COMMIT, api)


def test_refuses_python_files_and_missing_safetensors():
    api = FakeApi(tree(("model.safetensors", 10, None), ("modeling_x.py", 5, None)))
    with pytest.raises(ModelSecurityError, match="remote code"):
        sec.verify_revision(REPO, COMMIT, api)
    with pytest.raises(ModelSecurityError, match=r"no \.safetensors"):
        sec.verify_revision(REPO, COMMIT, FakeApi(tree(("config.json", 5, None))))


def test_refuses_remote_code_config():
    with pytest.raises(ModelSecurityError, match="auto_map"):
        sec.check_config({"auto_map": {"AutoModel": "modeling.X"}})
    sec.check_config({"architectures": ["Gemma"]})


def test_sha_mismatch(tmp_path):
    p = tmp_path / "m.safetensors"
    p.write_bytes(safetensors_bytes())
    with pytest.raises(ModelSecurityError, match="LFS object id"):
        sec.verify_downloaded_file({"path": "m.safetensors", "lfs_sha256": "0" * 64}, p)
    ok = sec.verify_downloaded_file({"path": "m.safetensors", "lfs_sha256": sec.sha256_file(p)}, p)
    assert ok == sec.sha256_file(p)


def test_malformed_safetensors_headers(tmp_path):
    def check(data: bytes):
        p = tmp_path / "x.safetensors"
        p.write_bytes(data)
        return sec.check_safetensors_header(p)

    assert "w" in check(safetensors_bytes())
    with pytest.raises(ModelSecurityError, match="length prefix"):
        check(b"123")
    with pytest.raises(ModelSecurityError, match="does not fit"):
        check(struct.pack("<Q", 10**6) + b"{}")
    with pytest.raises(ModelSecurityError, match="not valid JSON"):
        check(struct.pack("<Q", 4) + b"nope")
    hdr = json.dumps({"w": {"data_offsets": [0, 999]}}).encode()
    with pytest.raises(ModelSecurityError, match="outside the file"):
        check(struct.pack("<Q", len(hdr)) + hdr + b"\0" * 8)
    hdr = json.dumps({"w": {}}).encode()
    with pytest.raises(ModelSecurityError, match="no data_offsets"):
        check(struct.pack("<Q", len(hdr)) + hdr)


def _download_factory(contents):
    def download(repo, filename, revision, token, local_dir):
        p = local_dir / filename.replace("/", "_")
        p.write_bytes(contents[filename])
        return p

    return download


def _import(ctx, contents, lfs=True):
    api = FakeApi(
        tree(
            *[
                (n, len(b), {"sha256": sec_sha(b)} if lfs and n.endswith(".safetensors") else None)
                for n, b in contents.items()
            ]
        )
    )
    return ops.import_model(ctx, REPO, COMMIT, api=api, download=_download_factory(contents))


def sec_sha(b: bytes) -> str:
    import hashlib

    return hashlib.sha256(b).hexdigest()


def test_import_stores_verified_copy_with_provenance(ctx, monkeypatch):
    monkeypatch.setattr(
        ops._platform, "get_secret", lambda c, n: (_ for _ in ()).throw(KeyError(n))
    )
    contents = {
        "model.safetensors": safetensors_bytes(16),
        "config.json": b'{"architectures": ["Gemma"]}',
    }
    r = _import(ctx, contents)
    assert r["s3_prefix"].endswith(f"base-models/{REPO}/{COMMIT}/")
    prov = r["provenance"]
    assert prov["license"] == "Apache-2.0" and prov["publisher"] == "google"
    assert {f["path"] for f in prov["files"]} == set(contents)
    assert ops.verify_model(ctx, REPO, COMMIT)["ok"]
    assert ops.list_models(ctx)[0]["revision"] == COMMIT


def test_import_refuses_sha_mismatch_and_remote_code(ctx, monkeypatch):
    monkeypatch.setattr(ops._platform, "get_secret", lambda c, n: "tok")
    good = {"model.safetensors": safetensors_bytes()}
    api = FakeApi(tree(("model.safetensors", len(good["model.safetensors"]), {"sha256": "0" * 64})))
    with pytest.raises(ModelSecurityError, match="LFS"):
        ops.import_model(ctx, REPO, COMMIT, api=api, download=_download_factory(good))
    cfg = {"model.safetensors": safetensors_bytes(), "config.json": b'{"auto_map": {}}'}
    with pytest.raises(ModelSecurityError, match="auto_map"):
        _import(ctx, cfg)
    assert ops.get_provenance(ctx, REPO, COMMIT) is None  # never marked verified


def test_verify_detects_tampered_copy(ctx, monkeypatch):
    monkeypatch.setattr(ops._platform, "get_secret", lambda c, n: "")
    _import(ctx, {"model.safetensors": safetensors_bytes(16)})
    s3 = ctx.session.client("s3")
    key = f"base-models/{REPO}/{COMMIT}/model.safetensors"
    bucket = ctx.settings.bucket("artifacts")
    s3.put_object(Bucket=bucket, Key=key, Body=safetensors_bytes(16)[:-1] + b"\x01")
    with pytest.raises(ModelSecurityError, match="differs"):
        ops.verify_model(ctx, REPO, COMMIT)
    s3.put_object(Bucket=bucket, Key=key.replace("model.safetensors", "evil.bin"), Body=b"x")
    s3.put_object(Bucket=bucket, Key=key, Body=safetensors_bytes(16))
    with pytest.raises(ModelSecurityError, match="not safetensors"):
        ops.verify_model(ctx, REPO, COMMIT)


def test_local_copy_verification(tmp_path):
    d = tmp_path
    (d / "m.safetensors").write_bytes(safetensors_bytes())
    prov = {"files": [{"path": "m.safetensors", "sha256": sec.sha256_file(d / "m.safetensors")}]}
    (d / "provenance.json").write_text(json.dumps(prov))
    sec.verify_local_copy(d)
    (d / "x.bin").write_bytes(b"1")
    with pytest.raises(ModelSecurityError):
        sec.verify_local_copy(d)
