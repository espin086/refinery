"""Model supply-chain checks (CONTRACTS section 20).

Official repositories only, a pinned 40-character commit, safetensors weights only, no remote
code, Hub LFS checksums compared, safetensors headers parsed. No network at import time; the
Hub listing is passed in or fetched through `huggingface_hub` when needed.
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

MODELS_TOML = Path(__file__).resolve().parents[1] / "hosting" / "models.toml"
COMMIT = re.compile(r"[0-9a-f]{40}")
FORBIDDEN_WEIGHT_SUFFIXES = (".bin", ".pt", ".pth", ".pkl", ".ckpt", ".pickle", ".h5", ".msgpack")
MAX_HEADER_BYTES = 100 * 1024 * 1024


class ModelSecurityError(Exception):
    """A model, revision or file failed a supply-chain check. Nothing was used."""


def load_models(path: Path = MODELS_TOML) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def allowlist(path: Path = MODELS_TOML) -> dict[str, dict[str, Any]]:
    return dict(load_models(path).get("models", {}))


def check_repo(repo: str, path: Path = MODELS_TOML) -> dict[str, Any]:
    entry = allowlist(path).get(repo)
    if entry is None:
        raise ModelSecurityError(
            f"{repo} is not on the official-model allowlist ({MODELS_TOML.name}); "
            "only listed publishers' repositories can be imported"
        )
    return entry


def check_revision_format(revision: str) -> str:
    if not COMMIT.fullmatch(revision or ""):
        raise ModelSecurityError(
            f"revision {revision!r} is not a full 40-character commit hash; "
            "branches and tags can move and are refused"
        )
    return revision


def parse_spec(spec: str) -> tuple[str, str]:
    """`owner/name@commit` -> (repo, revision)."""
    if "@" not in spec:
        raise ModelSecurityError("use REPO@REVISION, for example google/gemma-4-E4B-it@<commit>")
    repo, revision = spec.rsplit("@", 1)
    return repo, revision


def check_file_names(paths: list[str]) -> None:
    """Refuse pickle-style weights and any Python file (remote code)."""
    bad = []
    for p in paths:
        low = p.lower()
        if low.endswith(FORBIDDEN_WEIGHT_SUFFIXES):
            bad.append(f"{p} (not safetensors)")
        elif low.endswith(".py"):
            bad.append(f"{p} (Python file: remote code)")
    if bad:
        raise ModelSecurityError("refused files: " + "; ".join(sorted(bad)))
    if not any(p.lower().endswith(".safetensors") for p in paths):
        raise ModelSecurityError("no .safetensors weight file in this revision")


def check_config(config: dict[str, Any]) -> None:
    if "auto_map" in config:
        raise ModelSecurityError("config.json has auto_map: the model needs remote code")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check_safetensors_header_ranged(read: Callable[[int, int], bytes], size: int) -> dict[str, Any]:
    """Parse the 8-byte little-endian length and the JSON header; offsets must fit the file."""
    if size < 8:
        raise ModelSecurityError("safetensors file shorter than its 8-byte length prefix")
    (hlen,) = struct.unpack("<Q", read(0, 8))
    if hlen == 0 or hlen > MAX_HEADER_BYTES or 8 + hlen > size:
        raise ModelSecurityError(f"safetensors header length {hlen} does not fit the file")
    raw = read(8, hlen)
    if len(raw) != hlen:
        raise ModelSecurityError("safetensors header is truncated")
    try:
        header = json.loads(raw)
    except ValueError as exc:
        raise ModelSecurityError("safetensors header is not valid JSON") from exc
    if not isinstance(header, dict):
        raise ModelSecurityError("safetensors header is not a JSON object")
    data_len = size - 8 - hlen
    for name, info in header.items():
        if name == "__metadata__":
            continue
        try:
            a, b = info["data_offsets"]
        except (KeyError, TypeError, ValueError) as exc:
            raise ModelSecurityError(f"tensor {name!r} has no data_offsets") from exc
        if not (isinstance(a, int) and isinstance(b, int) and 0 <= a <= b <= data_len):
            raise ModelSecurityError(f"tensor {name!r} offsets {a}..{b} fall outside the file")
    return header


def check_safetensors_header(path: Path) -> dict[str, Any]:
    p = Path(path)
    size = p.stat().st_size

    def read(offset: int, n: int) -> bytes:
        with p.open("rb") as f:
            f.seek(offset)
            return f.read(n)

    return check_safetensors_header_ranged(read, size)


def list_revision_files(repo: str, revision: str, api: Any = None) -> list[dict[str, Any]]:
    """Files at the revision: path, size, lfs sha256 (None for small non-LFS files)."""
    if api is None:
        from huggingface_hub import HfApi

        api = HfApi()
    out = []
    for item in api.list_repo_tree(repo, revision=revision, recursive=True, expand=True):
        if not hasattr(item, "size") or getattr(item, "size", None) is None:
            continue  # directory entry
        lfs = getattr(item, "lfs", None)
        oid = None
        if lfs is not None:
            oid = lfs.get("sha256") if isinstance(lfs, dict) else getattr(lfs, "sha256", None)
        out.append({"path": item.path, "size": int(item.size), "lfs_sha256": oid})
    return out


def verify_revision(repo: str, revision: str, api: Any = None) -> dict[str, Any]:
    """Allowlist, pinned commit and file-type checks on the Hub listing. Returns the plan."""
    entry = check_repo(repo)
    check_revision_format(revision)
    files = list_revision_files(repo, revision, api)
    check_file_names([f["path"] for f in files])
    return {"repo": repo, "revision": revision, "entry": entry, "files": files}


def verify_downloaded_file(info: dict[str, Any], local: Path) -> str:
    """Checksum against the Hub's LFS oid and header check; returns the file's SHA-256."""
    digest = sha256_file(local)
    expected = info.get("lfs_sha256")
    if expected and digest != expected:
        raise ModelSecurityError(
            f"{info['path']}: SHA-256 {digest} does not match the Hub LFS object id {expected}"
        )
    if info["path"].lower().endswith(".safetensors"):
        check_safetensors_header(local)
    if info["path"] == "config.json":
        check_config(json.loads(Path(local).read_text(encoding="utf-8")))
    return digest


def build_provenance(
    repo: str, revision: str, entry: dict[str, Any], files: list[dict[str, Any]], verified_at: str
) -> dict[str, Any]:
    return {
        "repo": repo,
        "revision": revision,
        "publisher": entry["publisher"],
        "license": entry["license"],
        "license_url": entry["license_url"],
        "verified_at": verified_at,
        "files": [
            {"path": f["path"], "size": f["size"], "sha256": f["sha256"]}
            for f in sorted(files, key=lambda f: f["path"])
        ],
    }


def verify_local_copy(directory: Path) -> dict[str, Any]:
    """Re-verify a downloaded copy against its provenance.json (hash every file, check headers)."""
    d = Path(directory)
    prov_path = d / "provenance.json"
    if not prov_path.exists():
        raise ModelSecurityError(f"{d} has no provenance.json")
    prov: dict[str, Any] = json.loads(prov_path.read_text(encoding="utf-8"))
    listed = {f["path"]: f for f in prov["files"]}
    present = sorted(
        p.relative_to(d).as_posix()
        for p in d.rglob("*")
        if p.is_file() and p.name != "provenance.json"
    )
    check_file_names(present)
    extra = set(present) - set(listed)
    if extra:
        raise ModelSecurityError(f"files not in provenance.json: {sorted(extra)}")
    for path, f in listed.items():
        local = d / path
        if not local.exists():
            raise ModelSecurityError(f"{path} listed in provenance.json is missing")
        if sha256_file(local) != f["sha256"]:
            raise ModelSecurityError(f"{path}: SHA-256 differs from provenance.json")
        if path.endswith(".safetensors"):
            check_safetensors_header(local)
    return prov
