"""Evaluation and the frontier comparison (CONTRACTS section 17, ADR 0018).

The same held-out records, the same prompt and temperature 0 go to each model. Scores are
computed in `core.evaluation` against the known labels. Sending cleaned records to Gemini or
Fireworks needs the grant use `external-model` for every supplier in the dataset version.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import tomllib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from refinery.aws.control import Control
from refinery.core import evaluation as scoring
from refinery.core import keys
from refinery.frontier import gemini
from refinery.hosting import fireworks as fw
from refinery.ops import _platform
from refinery.ops import hosting as ops_hosting
from refinery.training import data as train_data

PRICES = Path(__file__).resolve().parents[1] / "prices.toml"
KNOWN_MODELS = ("tuned-fireworks", "gemini", "claude-bedrock")
EXTERNAL = {"tuned-fireworks", "gemini"}
USE = "external-model"


class EvaluationError(RuntimeError):
    pass


def settings_from_prices() -> dict[str, Any]:
    return dict(tomllib.loads(PRICES.read_text(encoding="utf-8")).get("settings", {}))


def check_external_grants(ctx: Any, dtype: str, version: str, models: tuple[str, ...]) -> None:
    if not EXTERNAL.intersection(models):
        return
    s3 = ctx.session.client("s3")
    raw = s3.get_object(
        Bucket=ctx.settings.bucket("datasets"),
        Key=keys.dataset_key(dtype, version, "manifest.json"),
    )["Body"].read()
    suppliers = json.loads(raw).get("suppliers", [])
    control = Control(ctx.settings, ctx.session)
    missing = [s for s in suppliers if control.active_grant(s, USE, date.today()) is None]
    if missing:
        raise EvaluationError(
            f"no active '{USE}' grant for supplier(s) {missing}: cleaned records may not be sent "
            "to an outside model. Add the use with `refinery grant add --use external-model`."
        )


def load_eval_records(
    ctx: Any, dtype: str, version: str, categories: list[str], limit: int, dest: str
) -> list[dict[str, Any]]:
    """The dataset's eval split, ordered by record id so the cap picks the same rows every time."""
    _platform.datasets_export(ctx, dtype, version, profile="default", split="eval", dest=dest)
    examples = train_data.build_examples(train_data.load_records(dest), categories)
    examples.sort(key=lambda e: e["record_id"])
    return examples[:limit]


def build_prompt(plugin: Any, example: dict[str, Any], style: str) -> str:
    if style == "training":
        return str(train_data.build_messages(example, include_target=False)[0]["content"])
    return str(plugin.prelabel_prompt(example["text"]))


def parse_answer(plugin: Any, text: str, style: str, categories: list[str]) -> str:
    if style == "training":
        return train_data.normalize_label(text, categories)
    return str(plugin.parse_model_output(text)[0])


def _run_model(
    name: str,
    examples: list[dict[str, Any]],
    call: Callable[[str], dict[str, Any]],
    plugin: Any,
    style: str,
    categories: list[str],
    concurrency: int,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[list[dict[str, Any]], float]:
    def one(ex: dict[str, Any]) -> dict[str, Any]:
        row = {"record_id": ex["record_id"], "gold": ex["label"], "model": name}
        try:
            out = call(build_prompt(plugin, ex, style))
            row.update(
                pred=parse_answer(plugin, out["text"], style, categories),
                raw=out["text"][:120],
                latency_ms=out["latency_ms"],
                input_tokens=out["input_tokens"],
                output_tokens=out["output_tokens"],
            )
        except Exception as exc:
            row.update(error=type(exc).__name__, pred="", latency_ms=0.0)
        return row

    t0 = clock()
    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        rows = list(pool.map(one, examples))
    return rows, clock() - t0


def bedrock_call(session: Any, model_id: str) -> Callable[[str], dict[str, Any]]:
    client = session.client("bedrock-runtime")

    def call(prompt: str) -> dict[str, Any]:
        t0 = time.monotonic()
        r = client.converse(
            modelId=model_id,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"temperature": 0, "maxTokens": 64},
        )
        text = "".join(p.get("text", "") for p in r["output"]["message"]["content"])
        u = r.get("usage", {})
        return {
            "text": text,
            "input_tokens": u.get("inputTokens", 0),
            "output_tokens": u.get("outputTokens", 0),
            "latency_ms": (time.monotonic() - t0) * 1000,
        }

    return call


def run(
    ctx: Any,
    dataset: str,
    *,
    models: tuple[str, ...] = ("tuned-fireworks", "gemini"),
    records: int = 500,
    trn_id: str | None = None,
    keep: bool = False,
    engine: str = "vllm",
    prompt_style: str = "prelabel",
    concurrency: int = 4,
    gemini_model: str | None = None,
    bedrock_model: str | None = None,
    s3: Any = None,
    opener: Any = None,
) -> dict[str, Any]:
    from refinery.ops.training import parse_dataset

    unknown = set(models) - set(KNOWN_MODELS)
    if unknown:
        raise EvaluationError(f"unknown models {sorted(unknown)}; choose from {KNOWN_MODELS}")
    if "tuned-fireworks" in models and not trn_id:
        raise EvaluationError("tuned-fireworks needs --run TRN (the training run to serve)")
    dtype, version = parse_dataset(dataset)
    check_external_grants(ctx, dtype, version, tuple(models))
    from refinery.dataset_types import registry

    plugin = registry.get(dtype)
    categories = list(plugin.categories)
    s3 = s3 or ctx.session.client("s3")
    art = ctx.settings.bucket("artifacts")
    eval_id = f"eval-{datetime.now(UTC):%Y%m%dT%H%M%S}-{os.urandom(2).hex()}"
    with tempfile.TemporaryDirectory(prefix="refinery-eval-") as tmp:
        examples = load_eval_records(ctx, dtype, version, categories, records, tmp)
    if not examples:
        raise EvaluationError("the dataset's eval split has no labeled records")
    prices = settings_from_prices()
    summary: dict[str, Any] = {
        "eval_id": eval_id,
        "dataset": dataset,
        "trn_id": trn_id,
        "records": len(examples),
        "prompt": prompt_style,
        "temperature": 0,
        "concurrency": concurrency,
        "created": datetime.now(UTC).isoformat(),
        "models": {},
    }
    if trn_id:
        try:
            ev = json.loads(
                s3.get_object(Bucket=art, Key=f"runs/{trn_id}/evaluation.json")["Body"].read()
            )
            summary["training_job"] = {
                k: ev.get(k) for k in ("base_accuracy", "tuned_accuracy", "delta", "eval_records")
            }
        except Exception:
            summary["training_job"] = None
    for name in models:
        deployment = None
        call: Callable[[str], dict[str, Any]]
        try:
            if name == "gemini":
                key = _platform.get_secret(ctx, "gemini_api_key")
                gm = gemini_model or prices.get("gemini_model", gemini.DEFAULT_MODEL)
                endpoint = prices.get("gemini_endpoint", gemini.DEFAULT_ENDPOINT)
                kw = {"opener": opener} if opener else {}
                label = f"gemini:{gm}"

                def gemini_call(
                    p: str,
                    key: str = key,
                    gm: str = gm,
                    endpoint: str = endpoint,
                    kw: dict[str, Any] = kw,
                ) -> dict[str, Any]:
                    return gemini.generate(key, p, model=gm, endpoint=endpoint, **kw)

                call = gemini_call
            elif name == "tuned-fireworks":
                deployment = ops_hosting.deploy(ctx, trn_id or "", engine=engine, wait=True)
                client = ops_hosting.get_client(ctx, opener=opener)
                label = f"fireworks:{deployment['model']}"

                def fireworks_call(
                    p: str, client: fw.Client = client, model: str = deployment["model"]
                ) -> dict[str, Any]:
                    return fw.chat(client, model, [{"role": "user", "content": p}])

                call = fireworks_call
            else:
                mid = bedrock_model or ctx.stage_settings.prelabel_model_id
                if not mid:
                    raise EvaluationError("claude-bedrock needs --bedrock-model or a stage model")
                label = f"bedrock:{mid}"
                call = bedrock_call(ctx.session, mid)
            rows, wall = _run_model(
                name, examples, call, plugin, prompt_style, categories, concurrency
            )
            s3.put_object(
                Bucket=art,
                Key=f"evals/{eval_id}/requests-{name}.jsonl",
                Body="\n".join(json.dumps(r) for r in rows).encode(),
            )
            sc = scoring.summarize(rows)
            sc.update(
                model_label=label,
                wall_seconds=wall,
                throughput_rps=(len(rows) / wall) if wall > 0 else 0.0,
            )
            if deployment:
                sc["deployment_id"] = deployment["deployment_id"]
            summary["models"][name] = sc
        finally:
            if deployment and not keep:
                ops_hosting.undeploy(ctx, deployment["deployment_id"], force_yes=True)
                summary.setdefault("undeployed", []).append(deployment["deployment_id"])
    s3.put_object(
        Bucket=art, Key=f"evals/{eval_id}/summary.json", Body=json.dumps(summary, indent=2).encode()
    )
    return summary


def results(ctx: Any, eval_id: str, *, s3: Any = None) -> dict[str, Any]:
    s3 = s3 or ctx.session.client("s3")
    body = s3.get_object(
        Bucket=ctx.settings.bucket("artifacts"), Key=f"evals/{eval_id}/summary.json"
    )["Body"].read()
    return dict(json.loads(body))


def judge_request(
    eval_id: str, bucket: str, role_arn: str, judge_model: str, model_names: list[str]
) -> dict[str, Any]:
    """Bedrock model-evaluation job with bring-your-own responses (UNVERIFIED shape)."""
    base = f"s3://{bucket}/evals/{eval_id}"
    return {
        "jobName": f"refinery-{eval_id}"[:63],
        "roleArn": role_arn,
        "applicationType": "ModelEvaluation",
        "evaluationConfig": {
            "automated": {
                "datasetMetricConfigs": [
                    {
                        "taskType": "General",
                        "dataset": {
                            "name": "refinery",
                            "datasetLocation": {"s3Uri": f"{base}/judge-input.jsonl"},
                        },
                        "metricNames": ["Builtin.Correctness"],
                    }
                ],
                "evaluatorModelConfig": {
                    "bedrockEvaluatorModels": [{"modelIdentifier": judge_model}]
                },
            }
        },
        "inferenceConfig": {
            "models": [
                {"precomputedInferenceSource": {"inferenceSourceIdentifier": n}}
                for n in model_names[:2]
            ]
        },
        "outputDataConfig": {"s3Uri": f"{base}/judge-output/"},
    }


def judge(
    ctx: Any,
    eval_id: str,
    *,
    judge_model: str,
    confirm_cost: bool = False,
    s3: Any = None,
) -> dict[str, Any]:
    """Optional LLM-as-a-judge for generative tasks. Writes the input; starts a job only with
    confirm_cost (Bedrock bills judge tokens)."""
    s3 = s3 or ctx.session.client("s3")
    art = ctx.settings.bucket("artifacts")
    summary = results(ctx, eval_id, s3=s3)
    names = list(summary["models"])
    rows: dict[str, dict[str, dict[str, Any]]] = {}
    for n in names:
        raw = s3.get_object(Bucket=art, Key=f"evals/{eval_id}/requests-{n}.jsonl")["Body"].read()
        rows[n] = {r["record_id"]: r for r in map(json.loads, raw.decode().splitlines())}
    lines = []
    for rid in sorted(rows[names[0]]):
        base = rows[names[0]][rid]
        lines.append(
            json.dumps(
                {
                    "prompt": rid,
                    "referenceResponse": base["gold"],
                    "modelResponses": [
                        {"response": rows[n].get(rid, {}).get("raw", ""), "modelIdentifier": n}
                        for n in names[:2]
                    ],
                }
            )
        )
    s3.put_object(
        Bucket=art, Key=f"evals/{eval_id}/judge-input.jsonl", Body="\n".join(lines).encode()
    )
    req = judge_request(
        eval_id, art, ctx.settings.extra.get("bedrock_eval_role_arn", ""), judge_model, names
    )
    if not confirm_cost:
        return {
            "started": False,
            "request": req,
            "note": "input written; pass --confirm-cost to start the Bedrock job (judge tokens are billed)",  # noqa: E501
        }
    resp = ctx.session.client("bedrock").create_evaluation_job(**req)
    return {"started": True, "job_arn": resp.get("jobArn"), "request": req}
