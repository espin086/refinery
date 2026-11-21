"""Fireworks AI REST client and the vLLM bring-your-own-container deployment request.

Hosting design (CONTRACTS section 16): a Fireworks deployment runs a vLLM container
(`hosting/vllm.toml`) serving the official Gemma base plus our LoRA adapter. Running your own
container with vLLM on Fireworks is confirmed (owner, 2026-11-20). The alternative engine
(`--engine fireworks`) uploads the adapter to Fireworks' own engine on its copy of the base.

Only the exact request field names are provisional: they live in
`container_deployment_request` (and the paths below) and are adjusted on the first deploy.
`--dry-run` prints every request with the key redacted and sends nothing.

Standard library only (urllib). Secrets arrive as arguments and are never logged.
"""

from __future__ import annotations

import json
import re
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

BASE_URL = "https://api.fireworks.ai"
INFERENCE_URL = "https://api.fireworks.ai/inference/v1/chat/completions"
VLLM_TOML = Path(__file__).with_name("vllm.toml")
ADAPTER_FILES = ("adapter_model.safetensors", "adapter_config.json")
RANK_MIN, RANK_MAX = 4, 64
_DEADLINE = re.compile(r"-dl(\d{9,12})$")


class FireworksError(RuntimeError):
    pass


def load_vllm_spec(path: Path = VLLM_TOML) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def safe_id(text: str) -> str:
    """Fireworks resource ids: lowercase letters, digits and hyphens."""
    return re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")[:63]


def display_name(trn_id: str, deadline_epoch: int) -> str:
    """The deadline rides in the name so `reap` needs no extra field."""
    return f"{safe_id(trn_id)[:40]}-dl{int(deadline_epoch)}"


def parse_deadline(name: str) -> int | None:
    m = _DEADLINE.search(name or "")
    return int(m.group(1)) if m else None


def redact_headers(headers: dict[str, Any]) -> dict[str, Any]:
    return {k: ("Bearer ***" if k.lower() == "authorization" else v) for k, v in headers.items()}


class Client:
    def __init__(
        self,
        api_key: str,
        account_id: str,
        *,
        opener: Callable[..., Any] = urllib.request.urlopen,
        dry_run: bool = False,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._key = api_key
        self.account_id = account_id
        self._open = opener
        self.dry_run = dry_run
        self._clock = clock
        self.sent: list[dict[str, Any]] = []

    @property
    def account_path(self) -> str:
        return f"/v1/accounts/{self.account_id}"

    def _headers(self) -> dict[str, Any]:
        return {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}

    def request(
        self, method: str, path: str, body: dict[str, Any] | None = None, timeout: int = 60
    ) -> dict[str, Any]:
        url = BASE_URL + path if path.startswith("/") else path
        headers = self._headers()
        self.sent.append(
            {"method": method, "url": url, "headers": redact_headers(headers), "body": body}
        )
        if self.dry_run:
            return {}
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers=headers)  # noqa: S310
        try:
            with self._open(req, timeout=timeout) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read()[:300].decode("utf-8", "replace") if hasattr(exc, "read") else ""
            raise FireworksError(f"{method} {path} -> HTTP {exc.code} {detail}") from exc
        return dict(json.loads(raw)) if raw else {}

    def put_file(self, url: str, data: bytes) -> None:
        """Upload to a signed URL returned by the API (no Authorization header)."""
        self.sent.append({"method": "PUT", "url": url.split("?")[0], "bytes": len(data)})
        if self.dry_run:
            return
        req = urllib.request.Request(  # noqa: S310
            url, data=data, method="PUT", headers={"Content-Type": "application/octet-stream"}
        )
        with self._open(req, timeout=600):
            pass


# -- adapter upload -------------------------------------------------------------------------
def check_adapter_files(
    directory: Path, expected_sha256: dict[str, str] | None = None
) -> dict[str, Any]:
    """Only the two adapter files may be sent; rank 4..64; SHA-256 must match the model card."""
    from refinery.models.security import (
        ModelSecurityError,
        check_safetensors_header,
        sha256_file,
    )

    d = Path(directory)
    names = sorted(p.name for p in d.iterdir() if p.is_file())
    if names != sorted(ADAPTER_FILES):
        raise FireworksError(f"adapter folder must hold exactly {ADAPTER_FILES}, found {names}")
    cfg = json.loads((d / "adapter_config.json").read_text(encoding="utf-8"))
    rank = int(cfg.get("r", 0))
    if not RANK_MIN <= rank <= RANK_MAX:
        raise FireworksError(f"LoRA rank {rank} outside Fireworks' {RANK_MIN} to {RANK_MAX}")
    try:
        check_safetensors_header(d / "adapter_model.safetensors")
    except ModelSecurityError as exc:
        raise FireworksError(str(exc)) from exc
    digests = {n: sha256_file(d / n) for n in ADAPTER_FILES}
    for name, want in (expected_sha256 or {}).items():
        if name in digests and digests[name] != want:
            raise FireworksError(f"{name}: SHA-256 differs from the model card")
    return {"rank": rank, "sha256": digests}


def upload_adapter(
    client: Client,
    trn_id: str,
    adapter_dir: Path,
    base_model: str,
    expected_sha256: dict[str, str] | None = None,
) -> str:
    """Create the model, upload the two files, validate. Returns `accounts/<a>/models/<id>`.

    UNVERIFIED on a live account (confirm on first deploy): the create-model body, the
    `:getUploadEndpoint` call and the `:validateUpload` call.
    """
    info = check_adapter_files(adapter_dir, expected_sha256)
    model_id = safe_id(f"{trn_id}-adapter")
    client.request(
        "POST",
        f"{client.account_path}/models",
        {
            "modelId": model_id,
            "model": {
                "kind": "HF_PEFT_ADDON",
                "baseModelDetails": {"worldSize": 1},
                "peftDetails": {"baseModel": base_model, "r": info["rank"], "targetModules": []},
            },
        },
    )
    sizes = {n: (Path(adapter_dir) / n).stat().st_size for n in ADAPTER_FILES}
    resp = client.request(
        "POST",
        f"{client.account_path}/models/{model_id}:getUploadEndpoint",
        {"filenameToSize": sizes},
    )
    urls = resp.get("filenameToSignedUrls") or {}
    for name in ADAPTER_FILES:
        if not client.dry_run and name not in urls:
            raise FireworksError(f"no upload URL returned for {name}")
        client.put_file(
            urls.get(name, f"https://upload.invalid/{name}"),
            (Path(adapter_dir) / name).read_bytes(),
        )
    client.request("GET", f"{client.account_path}/models/{model_id}:validateUpload")
    return f"accounts/{client.account_id}/models/{model_id}"


# -- deployments ----------------------------------------------------------------------------
def container_deployment_request(
    *,
    deployment_id: str,
    name: str,
    base_model_dir: str,
    adapter_model: str,
    spec: dict[str, Any] | None = None,
    base_model_url: str | None = None,
) -> dict[str, Any]:
    """THE one place the bring-your-own-container vLLM deployment request is built.

    A Fireworks deployment running our own container with vLLM is confirmed (owner). The field
    names below are the part to adjust on the first real deploy; each is marked.
    """
    s = spec or load_vllm_spec()
    digest = s["image"].get("digest", "")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise FireworksError(
            "hosting/vllm.toml needs image.digest = sha256:<64 hex> before deploying"
        )
    vllm_args = [
        "--model",
        base_model_dir,  # confirm: path inside the container
        "--served-model-name",
        s["server"]["served_model_name"],
        "--port",
        str(s["server"]["port"]),
        *s["server"]["args"],
        "--lora-modules",
        f"adapter={adapter_model}",  # confirm: how the adapter is mounted
    ]
    return {
        "displayName": name,  # confirm
        "description": "Refinery evaluation deployment (deleted by deadline)",  # confirm
        "acceleratorType": f"NVIDIA_{s['gpu']['accelerator']}_80GB",  # confirm enum
        "acceleratorCount": s["gpu"]["count"],  # confirm
        "minReplicaCount": s["deployment"]["min_replicas"],  # confirm
        "maxReplicaCount": s["deployment"]["max_replicas"],  # confirm
        "container": {  # confirm: whole block
            "image": f"{s['image']['repository']}@{digest}",
            "args": vllm_args,
            "port": s["server"]["port"],
            "env": {"HF_HUB_OFFLINE": "1"},
            **({"modelSourceUrl": base_model_url} if base_model_url else {}),
        },
        "_deployment_id": deployment_id,  # used for ?deploymentId=, stripped before sending
    }


def engine_deployment_request(*, name: str, adapter_model: str, base_model: str) -> dict[str, Any]:
    """Fallback `--engine fireworks`: Fireworks' own engine, base plus our uploaded adapter.

    UNVERIFIED field names (confirm on first deploy).
    """
    return {
        "displayName": name,
        "baseModel": base_model,
        "enableAddons": True,
        "minReplicaCount": 0,
        "maxReplicaCount": 1,
        "_adapter_model": adapter_model,
    }


def create_deployment(
    client: Client, deployment_id: str, request: dict[str, Any]
) -> dict[str, Any]:
    body = {k: v for k, v in request.items() if not k.startswith("_")}
    q = urllib.parse.urlencode({"deploymentId": safe_id(deployment_id)})
    return client.request("POST", f"{client.account_path}/deployments?{q}", body)


def load_adapter(client: Client, deployment_name: str, adapter_model: str) -> dict[str, Any]:
    """Attach an uploaded adapter to a deployment (Fireworks engine). UNVERIFIED path."""
    return client.request(
        "POST",
        f"{client.account_path}/deployedModels",
        {"model": adapter_model, "deployment": deployment_name},
    )


def get_deployment(client: Client, deployment_id: str) -> dict[str, Any]:
    return client.request("GET", f"{client.account_path}/deployments/{deployment_id}")


def delete_deployment(client: Client, deployment_id: str) -> dict[str, Any]:
    return client.request("DELETE", f"{client.account_path}/deployments/{deployment_id}")


def list_deployments(client: Client) -> list[dict[str, Any]]:
    resp = client.request("GET", f"{client.account_path}/deployments")
    return list(resp.get("deployments", []))


def wait_ready(
    client: Client,
    deployment_id: str,
    timeout_s: int = 1800,
    poll_s: int = 15,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    waited = 0
    while True:
        d = get_deployment(client, deployment_id)
        if client.dry_run or str(d.get("state", "")).upper() in {"READY", "ACTIVE"}:
            return d
        if str(d.get("state", "")).upper() in {"FAILED", "DELETED"}:
            raise FireworksError(f"deployment {deployment_id} is {d.get('state')}")
        if waited >= timeout_s:
            raise FireworksError(f"deployment {deployment_id} not ready after {timeout_s}s")
        sleep(poll_s)
        waited += poll_s


# -- inference ------------------------------------------------------------------------------
def chat(
    client: Client,
    model: str,
    messages: list[dict[str, Any]],
    *,
    max_tokens: int = 64,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """OpenAI-compatible chat completion; returns text, token usage and latency."""
    body = {"model": model, "messages": messages, "temperature": 0, "max_tokens": max_tokens}
    t0 = clock()
    resp = client.request("POST", INFERENCE_URL, body)
    if client.dry_run:
        return {"text": "", "input_tokens": 0, "output_tokens": 0, "latency_ms": 0.0}
    choices = resp.get("choices") or []
    if not choices:
        raise FireworksError("no choices in chat response")
    usage = resp.get("usage") or {}
    return {
        "text": (choices[0].get("message") or {}).get("content") or "",
        "input_tokens": int(usage.get("prompt_tokens", 0)),
        "output_tokens": int(usage.get("completion_tokens", 0)),
        "latency_ms": (clock() - t0) * 1000.0,
    }
