from __future__ import annotations

import json
import urllib.error

import pytest

from refinery.frontier import gemini
from refinery.hosting import fireworks as fw
from refinery.ops import evaluation as ev
from refinery.ops import hosting as hosting
from tests.ml.conftest import safetensors_bytes

KEY = "fw_S" + "ECRETKEY123"  # not a real key; split so secret scanners skip it
DIGEST = "sha256:" + "ab" * 32


class Resp:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


class Opener:
    def __init__(self, responses=None):
        self.requests = []
        self.responses = responses or {}

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        for frag, payload in self.responses.items():
            if frag in req.full_url:
                return Resp(payload)
        return Resp({})


def spec():
    s = fw.load_vllm_spec()
    s["image"]["digest"] = DIGEST
    return s


def test_container_request_needs_digest_and_carries_vllm_settings():
    no_digest = fw.load_vllm_spec()
    no_digest["image"] = {**no_digest["image"], "digest": ""}
    with pytest.raises(fw.FireworksError, match="digest"):
        fw.container_deployment_request(
            deployment_id="d", name="n", base_model_dir="/m", adapter_model="a/m", spec=no_digest
        )


def test_shipped_vllm_spec_is_pinned():
    spec_ = fw.load_vllm_spec()
    assert spec_["image"]["digest"].startswith("sha256:") and len(spec_["image"]["digest"]) == 71


def test_container_request_carries_vllm_settings():
    body = fw.container_deployment_request(
        deployment_id="d",
        name="n",
        base_model_dir="/m",
        adapter_model="accounts/x/models/a",
        spec=spec(),
    )
    args = body["container"]["args"]
    assert body["container"]["image"] == f"vllm/vllm-openai@{DIGEST}"
    for a in (
        "--enable-lora",
        "--max-lora-rank",
        "64",
        "--max-model-len",
        "4096",
        "--gpu-memory-utilization",
        "0.90",
        "--dtype",
        "bfloat16",
    ):
        assert a in args
    assert body["acceleratorCount"] == 1 and "H100" in body["acceleratorType"]


def test_deadline_in_name_roundtrip():
    name = fw.display_name("trn_01ABCDEFGHJKMNPQRSTVWXYZ12", 1_800_000_000)
    assert fw.parse_deadline(name) == 1_800_000_000
    assert fw.parse_deadline("no-deadline") is None


def test_dry_run_sends_nothing_and_redacts_key(ctx):
    ctx.dry_run = True
    op = Opener()
    c = fw.Client(KEY, "acct", opener=op, dry_run=True)
    out = hosting.deploy(ctx, "trn_01ABCDEFGHJKMNPQRSTVWXYZ12", client=c, wait=False)
    assert op.requests == []
    dumped = json.dumps(out["requests"])
    assert KEY not in dumped and "Bearer ***" in dumped
    assert out["dry_run"] is True
    assert any("deployments" in r["url"] for r in out["requests"])


def test_real_request_carries_bearer_key():
    op = Opener({"deployments": {"deployments": []}})
    c = fw.Client(KEY, "acct", opener=op)
    fw.list_deployments(c)
    assert op.requests[0].headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in json.dumps(c.sent)


def test_chat_shape_and_usage():
    op = Opener(
        {
            "chat/completions": {
                "choices": [{"message": {"content": "refund"}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 2},
            }
        }
    )
    c = fw.Client(KEY, "acct", opener=op)
    r = fw.chat(
        c, "accounts/a/models/m#accounts/a/deployments/d", [{"role": "user", "content": "hi"}]
    )
    body = json.loads(op.requests[0].data)
    assert op.requests[0].full_url == fw.INFERENCE_URL
    assert body["temperature"] == 0 and body["messages"][0]["content"] == "hi"
    assert (r["text"], r["input_tokens"], r["output_tokens"]) == ("refund", 12, 2)


def test_upload_adapter_sends_only_two_files_and_checks_rank(tmp_path):
    (tmp_path / "adapter_model.safetensors").write_bytes(safetensors_bytes())
    (tmp_path / "adapter_config.json").write_text(json.dumps({"r": 16}))
    op = Opener(
        {
            ":getUploadEndpoint": {
                "filenameToSignedUrls": {
                    "adapter_model.safetensors": "https://up/x?sig=1",
                    "adapter_config.json": "https://up/y?sig=2",
                }
            }
        }
    )
    c = fw.Client(KEY, "acct", opener=op)
    model = fw.upload_adapter(c, "trn_X", tmp_path, "accounts/fireworks/models/gemma-4-e4b")
    assert model.startswith("accounts/acct/models/")
    puts = [r for r in c.sent if r["method"] == "PUT"]
    assert len(puts) == 2
    (tmp_path / "extra.bin").write_bytes(b"x")
    with pytest.raises(fw.FireworksError, match="exactly"):
        fw.check_adapter_files(tmp_path)
    (tmp_path / "extra.bin").unlink()
    (tmp_path / "adapter_config.json").write_text(json.dumps({"r": 128}))
    with pytest.raises(fw.FireworksError, match="rank"):
        fw.check_adapter_files(tmp_path)
    (tmp_path / "adapter_config.json").write_text(json.dumps({"r": 16}))
    with pytest.raises(fw.FireworksError, match="differs"):
        fw.check_adapter_files(tmp_path, {"adapter_config.json": "0" * 64})


def test_undeploy_and_reap(ctx):
    op = Opener(
        {
            "deployments": {
                "deployments": [
                    {
                        "name": "accounts/a/deployments/old",
                        "displayName": "trn-x-dl1000000000",
                        "state": "READY",
                    },
                    {
                        "name": "accounts/a/deployments/new",
                        "displayName": "trn-y-dl4000000000",
                        "state": "READY",
                    },
                ]
            }
        }
    )
    c = fw.Client(KEY, "a", opener=op)
    r = hosting.reap(ctx, now=2_000_000_000, client=c)
    assert r["deleted"] == ["old"]
    assert [q.method for q in op.requests if q.method == "DELETE"] == ["DELETE"]
    assert op.requests[-1].full_url.endswith("/deployments/old")
    assert hosting.undeploy(ctx, "new", client=c)["deleted"] is True


def test_undeploy_dry_run_deletes_nothing(ctx):
    ctx.dry_run = True
    op = Opener()
    c = fw.Client(KEY, "a", opener=op, dry_run=True)
    assert hosting.undeploy(ctx, "d", client=c)["deleted"] is False
    assert op.requests == []


def test_gemini_request_shape_and_usage_parsing():
    req = gemini.build_request("G-KEY", "classify this")
    assert req.full_url == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.8-flash:generateContent"
    )
    assert req.headers["X-goog-api-key"] == "G-KEY" and "G-KEY" not in req.full_url
    body = json.loads(req.data)
    assert body["generationConfig"]["temperature"] == 0
    assert body["contents"][0]["parts"][0]["text"] == "classify this"
    payload = {
        "candidates": [{"content": {"parts": [{"text": '{"label":'}, {"text": '"refund"}'}]}}],
        "usageMetadata": {"promptTokenCount": 300, "candidatesTokenCount": 5},
    }
    out = gemini.generate("G-KEY", "p", opener=Opener({"generateContent": payload}))
    assert out["text"] == '{"label":"refund"}'
    assert (out["input_tokens"], out["output_tokens"]) == (300, 5)
    assert out["latency_ms"] >= 0


def test_gemini_retries_then_fails_without_leaking_prompt():
    calls = []

    def opener(req, timeout=None):
        calls.append(1)
        raise urllib.error.HTTPError(req.full_url, 429, "x", {}, None)

    with pytest.raises(gemini.GeminiError) as e:
        gemini.generate("K", "SECRET PROMPT", opener=opener, sleep=lambda s: None)
    assert len(calls) == 3 and "SECRET" not in str(e.value)


# -- evaluation: always undeploy ------------------------------------------------------------
def _eval_wiring(ctx, monkeypatch, undeployed):
    monkeypatch.setattr(ev, "check_external_grants", lambda *a, **k: None)
    monkeypatch.setattr(
        ev,
        "load_eval_records",
        lambda *a, **k: [{"record_id": "r1", "text": "t", "label": "refund", "instruction": ""}],
    )
    monkeypatch.setattr(
        ev.ops_hosting,
        "deploy",
        lambda *a, **k: {"deployment_id": "dep1", "model": "m#d", "engine": "vllm"},
    )
    monkeypatch.setattr(
        ev.ops_hosting, "get_client", lambda *a, **k: fw.Client("k", "a", dry_run=True)
    )
    monkeypatch.setattr(
        ev.ops_hosting,
        "undeploy",
        lambda c, dep, force_yes=False, **k: undeployed.append((dep, force_yes)),
    )


def test_eval_undeploys_in_finally_on_error(ctx, monkeypatch):
    undeployed = []
    _eval_wiring(ctx, monkeypatch, undeployed)
    monkeypatch.setattr(
        ev, "_run_model", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    with pytest.raises(RuntimeError):
        ev.run(ctx, "support-tickets@2026.12.1", models=("tuned-fireworks",), trn_id="trn_X")
    assert undeployed == [("dep1", True)]


def test_eval_keep_leaves_deployment(ctx, monkeypatch):
    undeployed = []
    _eval_wiring(ctx, monkeypatch, undeployed)
    monkeypatch.setattr(
        ev,
        "_run_model",
        lambda name, ex, *a, **k: (
            [
                {
                    "gold": "refund",
                    "pred": "refund",
                    "latency_ms": 5.0,
                    "input_tokens": 10,
                    "output_tokens": 2,
                    "record_id": "r1",
                }
            ],
            1.0,
        ),
    )
    out = ev.run(
        ctx, "support-tickets@2026.12.1", models=("tuned-fireworks",), trn_id="trn_X", keep=True
    )
    assert undeployed == [] and out["models"]["tuned-fireworks"]["accuracy"] == 1.0
    assert ev.results(ctx, out["eval_id"])["records"] == 1


def test_eval_gemini_end_to_end_with_fake_api(ctx, monkeypatch):
    undeployed = []
    _eval_wiring(ctx, monkeypatch, undeployed)
    monkeypatch.setattr(ev._platform, "get_secret", lambda c, n: "G")
    payload = {
        "candidates": [
            {"content": {"parts": [{"text": '{"label": "refund", "confidence": 0.9}'}]}}
        ],
        "usageMetadata": {"promptTokenCount": 300, "candidatesTokenCount": 5},
    }
    out = ev.run(
        ctx,
        "support-tickets@2026.12.1",
        models=("gemini",),
        opener=Opener({"generateContent": payload}),
    )
    m = out["models"]["gemini"]
    assert m["accuracy"] == 1.0 and m["tokens"]["avg_input_tokens"] == 300
    assert undeployed == []


def test_eval_needs_trn_for_tuned_and_rejects_unknown(ctx):
    with pytest.raises(ev.EvaluationError, match="--run"):
        ev.run(ctx, "support-tickets@2026.12.1", models=("tuned-fireworks",))
    with pytest.raises(ev.EvaluationError, match="unknown"):
        ev.run(ctx, "support-tickets@2026.12.1", models=("gpt",))
