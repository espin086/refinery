"""Base-model import and verification (CONTRACTS section 20).

`import_model` downloads an allowlisted repository at a pinned commit, verifies every file and
stores the verified copy plus `provenance.json` under `artifacts/base-models/<repo>/<commit>/`.
Training and hosting read only that copy.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from refinery.models import security
from refinery.models.security import ModelSecurityError
from refinery.ops import _platform

PREFIX = "base-models"


def model_prefix(repo: str, revision: str) -> str:
    return f"{PREFIX}/{repo}/{revision}/"


def _artifacts(ctx: Any, s3: Any) -> tuple[Any, str]:
    return (s3 or ctx.session.client("s3")), ctx.settings.bucket("artifacts")


def _download_default(
    repo: str, filename: str, revision: str, token: str | None, local_dir: Path
) -> Path:
    from huggingface_hub import hf_hub_download

    return Path(
        hf_hub_download(
            repo_id=repo,
            filename=filename,
            revision=revision,
            token=token,
            local_dir=str(local_dir),
        )
    )


def _hf_token(ctx: Any) -> str | None:
    try:
        return _platform.get_secret(ctx, "hf_token") or None
    except Exception:  # the token is optional: Gemma 4 is Apache-2.0 on the Hub
        return None


def resolve_revision(repo: str, api: Any = None) -> dict[str, Any]:
    """Current head commit of an allowlisted repo, for the operator to review and pin."""
    entry = security.check_repo(repo)
    if api is None:
        from huggingface_hub import HfApi

        api = HfApi()
    return {"repo": repo, "revision": api.model_info(repo).sha, "license": entry["license"]}


def import_model(
    ctx: Any,
    repo: str,
    revision: str,
    *,
    api: Any = None,
    s3: Any = None,
    download: Callable[..., Path] = _download_default,
) -> dict[str, Any]:
    plan = security.verify_revision(repo, revision, api)
    client, bucket = _artifacts(ctx, s3)
    token = _hf_token(ctx)
    prefix = model_prefix(repo, revision)
    files: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="refinery-model-") as tmp:
        for info in plan["files"]:
            local = download(repo, info["path"], revision, token, Path(tmp))
            if local.stat().st_size != info["size"]:
                raise ModelSecurityError(f"{info['path']}: size differs from the Hub listing")
            digest = security.verify_downloaded_file(info, local)
            client.upload_file(str(local), bucket, prefix + info["path"])
            files.append({**info, "sha256": digest})
            local.unlink()
    prov = security.build_provenance(
        repo, revision, plan["entry"], files, datetime.now(UTC).isoformat()
    )
    client.put_object(
        Bucket=bucket,
        Key=prefix + "provenance.json",
        Body=json.dumps(prov, indent=2).encode(),
        ContentType="application/json",
    )
    return {"s3_prefix": f"s3://{bucket}/{prefix}", "provenance": prov}


def get_provenance(ctx: Any, repo: str, revision: str, *, s3: Any = None) -> dict[str, Any] | None:
    client, bucket = _artifacts(ctx, s3)
    try:
        body = client.get_object(
            Bucket=bucket, Key=model_prefix(repo, revision) + "provenance.json"
        )
    except Exception as exc:
        if "NoSuchKey" in repr(exc) or "404" in repr(exc):
            return None
        raise
    return dict(json.loads(body["Body"].read()))


def list_models(ctx: Any, *, s3: Any = None) -> list[dict[str, Any]]:
    client, bucket = _artifacts(ctx, s3)
    out = []
    pager = client.get_paginator("list_objects_v2")
    for page in pager.paginate(Bucket=bucket, Prefix=PREFIX + "/"):
        for o in page.get("Contents", []):
            if o["Key"].endswith("/provenance.json"):
                body = client.get_object(Bucket=bucket, Key=o["Key"])["Body"].read()
                p = json.loads(body)
                out.append(
                    {k: p.get(k) for k in ("repo", "revision", "license", "verified_at")}
                    | {"files": len(p["files"])}
                )
    return out


def verify_model(ctx: Any, repo: str, revision: str, *, s3: Any = None) -> dict[str, Any]:
    """Re-check the S3 copy: file set, names, SHA-256 and safetensors headers."""
    security.check_repo(repo)
    security.check_revision_format(revision)
    client, bucket = _artifacts(ctx, s3)
    prov = get_provenance(ctx, repo, revision, s3=client)
    if prov is None:
        raise ModelSecurityError(f"{repo}@{revision} is not imported")
    prefix = model_prefix(repo, revision)
    keys = {}
    pager = client.get_paginator("list_objects_v2")
    for page in pager.paginate(Bucket=bucket, Prefix=prefix):
        for o in page.get("Contents", []):
            keys[o["Key"][len(prefix) :]] = o["Size"]
    keys.pop("provenance.json", None)
    security.check_file_names(list(keys))
    listed = {f["path"]: f for f in prov["files"]}
    if set(keys) != set(listed):
        raise ModelSecurityError("S3 file set differs from provenance.json")
    for path, f in listed.items():
        h = hashlib.sha256()
        body = client.get_object(Bucket=bucket, Key=prefix + path)["Body"]
        for chunk in iter(partial(body.read, 1 << 20), b""):
            h.update(chunk)
        if h.hexdigest() != f["sha256"]:
            raise ModelSecurityError(f"{path}: SHA-256 differs from provenance.json")
        if path.endswith(".safetensors"):

            def read(offset: int, n: int, key: str = prefix + path) -> bytes:
                rng = f"bytes={offset}-{offset + n - 1}"
                return bytes(client.get_object(Bucket=bucket, Key=key, Range=rng)["Body"].read())

            security.check_safetensors_header_ranged(read, keys[path])
    return {
        "ok": True,
        "repo": repo,
        "revision": revision,
        "files": len(listed),
        "license": prov["license"],
    }
