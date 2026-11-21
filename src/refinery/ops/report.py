"""End-to-end cost and value report (CONTRACTS section 18, ADR 0018).

`gather` reads usage from AWS; `build_report` turns usage + the price table into numbers (pure,
tested with known answers); `render_md` writes the tables. Every figure is tagged `estimate` or
`actual` and `verified` or `unverified` price.
"""

from __future__ import annotations

import contextlib
import json
import tomllib
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from refinery.core import costs

PRICES = Path(__file__).resolve().parents[1] / "prices.toml"
GEMINI_CUTOVER = date(2027, 1, 1)


def load_prices(path: Path = PRICES) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _p(prices: dict[str, Any], key: str) -> float:
    return float(prices[key]["value"])


def _v(prices: dict[str, Any], *keys: str) -> bool:
    return all(bool(prices[k].get("verified")) for k in keys)


def _fig(
    usd: float, basis: str, prices: dict[str, Any], *keys: str, note: str = ""
) -> dict[str, Any]:
    return {
        "usd": round(usd, 4),
        "basis": basis,
        "price_verified": _v(prices, *keys) if keys else True,
        "note": note,
    }


def gather(
    ctx: Any,
    *,
    eval_id: str | None = None,
    s3: Any = None,
    control: Any = None,
    ce: Any = None,
    trn_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Usage from the control table, training jobs, evaluation summaries and Cost Explorer."""
    from boto3.dynamodb.conditions import Attr

    from refinery.aws import sagemaker as sm
    from refinery.aws.control import Control, _from_ddb

    control = control or Control(ctx.settings, ctx.session)
    s3 = s3 or ctx.session.client("s3")
    runs = control.list_runs()
    usage: dict[str, Any] = {
        "runs": 0,
        "records": 0,
        "chars": 0,
        "shards": 0,
        "prelabel_in": 0,
        "prelabel_out": 0,
        "lambda_gb_seconds": 0.0,
        "transitions": 0,
        "s3_gb": 0.0,
    }
    for r in runs:
        st = r.stats or {}
        usage["runs"] += 1
        usage["records"] += int(st.get("records", 0))
        usage["chars"] += int(st.get("chars", 0))
        usage["shards"] += int(st.get("shards", 0))
        for k in ("prelabel_in", "prelabel_out", "lambda_gb_seconds", "transitions", "s3_gb"):
            usage[k] += st.get(k, 0)
    jobs = []
    for sup in control.list_suppliers():
        jobs += control.list_jobs(sup["supplier_id"])
    items = control.table.scan(FilterExpression=Attr("pk").begins_with("TRAIN#")).get("Items", [])
    trains = []
    for it in map(_from_ddb, items):
        if trn_ids and it["trn_id"] not in trn_ids:
            continue
        with contextlib.suppress(Exception):  # stats stay as recorded
            d = sm.describe(ctx.session, it["job_name"])
            it["billable_seconds"] = d["billable_seconds"] or it.get("billable_seconds")
            it["training_seconds"] = d["training_seconds"] or it.get("training_seconds")
        trains.append(
            {
                k: it.get(k)
                for k in (
                    "trn_id",
                    "dataset",
                    "instance",
                    "spot",
                    "billable_seconds",
                    "training_seconds",
                )
            }
        )
    art = ctx.settings.bucket("artifacts")
    evals = []
    keys_ = [
        o["Key"]
        for p in s3.get_paginator("list_objects_v2").paginate(Bucket=art, Prefix="evals/")
        for o in p.get("Contents", [])
        if o["Key"].endswith("/summary.json")
    ]
    for k in sorted(keys_):
        if eval_id and f"/{eval_id}/" not in k:
            continue
        evals.append(json.loads(s3.get_object(Bucket=art, Key=k)["Body"].read()))
    start = min((r.created for r in runs), default=datetime.now(UTC) - timedelta(days=30))
    return {
        "usage": usage,
        "jobs": jobs,
        "trains": trains,
        "evals": evals,
        "actuals": cost_explorer(ctx, start, ce),
    }


def cost_explorer(ctx: Any, start: datetime, ce: Any = None) -> dict[str, Any]:
    ce = ce or ctx.session.client("ce")
    end = datetime.now(UTC).date() + timedelta(days=1)
    try:
        r = ce.get_cost_and_usage(
            TimePeriod={"Start": start.date().isoformat(), "End": end.isoformat()},
            Granularity="MONTHLY",
            Metrics=["UnblendedCost"],
            Filter={"Tags": {"Key": "refinery:stage", "Values": [ctx.stage]}},
            GroupBy=[{"Type": "TAG", "Key": "refinery:run"}],
        )
    except Exception as exc:
        return {
            "available": False,
            "note": f"Cost Explorer unavailable ({type(exc).__name__}). Activate the "
            "refinery:stage and refinery:run cost allocation tags; data lags about a day.",
        }
    total = 0.0
    by_run: dict[str, float] = {}
    for period in r.get("ResultsByTime", []):
        for g in period.get("Groups", []):
            amt = float(g["Metrics"]["UnblendedCost"]["Amount"])
            by_run[g["Keys"][0]] = by_run.get(g["Keys"][0], 0.0) + amt
            total += amt
    note = "" if total else "no tagged cost yet: tags not activated or the lag has not passed"
    return {"available": True, "total_usd": round(total, 4), "by_run": by_run, "note": note}


def build_report(
    data: dict[str, Any], prices: dict[str, Any], *, volume: float, as_of: date | None = None
) -> dict[str, Any]:
    as_of = as_of or datetime.now(UTC).date()
    u = data["usage"]
    stages: dict[str, dict[str, Any]] = {}
    notes: list[str] = []

    # Clean
    comp = costs.comprehend_cost(u["chars"], _p(prices, "comprehend_per_100_chars"))
    lam = costs.lambda_cost(u["lambda_gb_seconds"], _p(prices, "lambda_gb_second"))
    sfn = costs.stepfunctions_cost(u["transitions"], _p(prices, "stepfunctions_transition"))
    s3c = costs.s3_cost(u["s3_gb"], 1, _p(prices, "s3_gb_month"))
    stages["clean"] = _fig(
        comp + lam + sfn + s3c,
        "estimate",
        prices,
        "comprehend_per_100_chars",
        "lambda_gb_second",
        "stepfunctions_transition",
        "s3_gb_month",
        note=f"Comprehend on {u['chars']} chars; Lambda, Step Functions and S3 "
        "use run stats and are 0 when the run recorded none",
    )
    if not (u["lambda_gb_seconds"] and u["transitions"]):
        notes.append(
            "Lambda GB-seconds and Step Functions transitions were not recorded in run "
            "stats; clean cost is Comprehend plus whatever was recorded."
        )

    # Label
    labeled = sum(int(j.get("records", 0)) for j in data["jobs"])
    pre_in = u["prelabel_in"] or (u["chars"] / 4 + 100 * u["records"])
    pre_out = u["prelabel_out"] or 20 * u["records"]
    pre = costs.token_cost(
        pre_in,
        pre_out,
        _p(prices, "bedrock_model_input_per_1m"),
        _p(prices, "bedrock_model_output_per_1m"),
    )
    gt = costs.groundtruth_cost(labeled, _p(prices, "groundtruth_per_object"))
    crowd_judgments = sum(
        int(j.get("records", 0)) * int(j.get("workers", 1))
        for j in data["jobs"]
        if j.get("tier") == "public"
    )
    crowd = costs.crowd_cost(crowd_judgments, _p(prices, "mturk_per_judgment"))
    pay = sum(float(j["cost_usd"]) for j in data["jobs"] if j.get("cost_usd") is not None)
    stages["label"] = _fig(
        pre + gt + crowd + pay,
        "estimate",
        prices,
        "bedrock_model_input_per_1m",
        "bedrock_model_output_per_1m",
        "groundtruth_per_object",
        "mturk_per_judgment",
        note="pre-label tokens approximated as chars/4 when not recorded; "
        "recorded job cost_usd added as worker pay",
    )

    # Train
    billable = sum(float(t.get("billable_seconds") or 0) for t in data["trains"])
    trained = sum(float(t.get("training_seconds") or 0) for t in data["trains"])
    train_usd = costs.training_cost(billable, _p(prices, "sagemaker_ml_g5_2xlarge_hour"))
    stages["train"] = _fig(
        train_usd,
        "estimate",
        prices,
        "sagemaker_ml_g5_2xlarge_hour",
        note=f"{billable:.0f} billable s; Spot saved "
        f"{costs.spot_savings_percent(trained, billable):.0f}% of "
        f"{trained:.0f} training s",
    )

    # Evaluation, serving
    ev = data["evals"][-1] if data["evals"] else None
    models: dict[str, dict[str, Any]] = {}
    g_in = _p(
        prices,
        "gemini_3_8_flash_input_2026" if as_of < GEMINI_CUTOVER else "gemini_3_8_flash_input_2027",
    )
    g_out = _p(
        prices,
        "gemini_3_8_flash_output_2026"
        if as_of < GEMINI_CUTOVER
        else "gemini_3_8_flash_output_2027",
    )
    eval_usd, eval_keys = 0.0, ["fireworks_h100_hour"]
    if ev:
        for name, m in ev["models"].items():
            tok = m["tokens"]
            row = {
                "label": m.get("model_label", name),
                "accuracy": m["accuracy"],
                "macro_f1": m["macro_f1"],
                "avg_input_tokens": tok["avg_input_tokens"],
                "avg_output_tokens": tok["avg_output_tokens"],
                "p50_ms": m["latency"]["p50_ms"],
                "p95_ms": m["latency"]["p95_ms"],
                "throughput_rps": m.get("throughput_rps", 0.0),
                "errors": m["errors"],
            }
            if name == "tuned-fireworks":
                row["serving_per_1m_usd"] = (
                    costs.gpu_cost_per_million_requests(
                        _p(prices, "fireworks_h100_hour"), row["throughput_rps"]
                    )
                    if row["throughput_rps"] > 0
                    else None
                )
                eval_usd += costs.deployment_cost(
                    m.get("wall_seconds", 0) / 60, _p(prices, "fireworks_h100_hour")
                )
            elif name == "gemini":
                row["serving_per_1m_usd"] = costs.api_cost_per_million_requests(
                    tok["avg_input_tokens"], tok["avg_output_tokens"], g_in, g_out
                )
                row["serving_per_1m_usd_2027"] = costs.api_cost_per_million_requests(
                    tok["avg_input_tokens"],
                    tok["avg_output_tokens"],
                    _p(prices, "gemini_3_8_flash_input_2027"),
                    _p(prices, "gemini_3_8_flash_output_2027"),
                )
                eval_usd += costs.token_cost(tok["input_tokens"], tok["output_tokens"], g_in, g_out)
                eval_keys += ["gemini_3_8_flash_input_2026", "gemini_3_8_flash_output_2026"]
            else:
                row["serving_per_1m_usd"] = costs.api_cost_per_million_requests(
                    tok["avg_input_tokens"],
                    tok["avg_output_tokens"],
                    _p(prices, "bedrock_model_input_per_1m"),
                    _p(prices, "bedrock_model_output_per_1m"),
                )
                eval_keys += ["bedrock_model_input_per_1m", "bedrock_model_output_per_1m"]
            models[name] = row
        if ev.get("training_job"):
            tj = ev["training_job"]
            models["base-gemma (training job)"] = {
                "label": "base Gemma, SageMaker job",
                "accuracy": tj.get("base_accuracy"),
            }
            models["tuned-gemma (training job)"] = {
                "label": "tuned Gemma, SageMaker job",
                "accuracy": tj.get("tuned_accuracy"),
            }
    else:
        notes.append(
            "No evaluation summary found: run `refinery eval run` for quality and serving cost."
        )
    stages["evaluate"] = _fig(
        eval_usd,
        "estimate",
        prices,
        *eval_keys,
        note="Fireworks wall time only (cold start not metered) and Gemini tokens",
    )

    tuned, gem = models.get("tuned-fireworks"), models.get("gemini")
    monthly: dict[str, Any] = {"volume": volume}
    savings: dict[str, Any] = {}
    if tuned and gem and tuned.get("serving_per_1m_usd") is not None:
        h = _p(prices, "fireworks_h100_hour")
        monthly["tuned_pay_per_use_usd"] = costs.gpu_monthly(h, tuned["throughput_rps"], volume)
        monthly["tuned_always_on_usd"] = costs.always_on_monthly(h)
        monthly["gemini_usd"] = costs.api_monthly(gem["serving_per_1m_usd"], volume)
        monthly["gemini_2027_usd"] = costs.api_monthly(gem["serving_per_1m_usd_2027"], volume)
        monthly["break_even_always_on_requests"] = costs.break_even_volume(
            monthly["tuned_always_on_usd"], gem["serving_per_1m_usd"]
        )
        monthly["break_even_always_on_requests_2027"] = costs.break_even_volume(
            monthly["tuned_always_on_usd"], gem["serving_per_1m_usd_2027"]
        )
        savings["vs_gemini_pay_per_use"] = costs.savings(
            monthly["gemini_usd"], monthly["tuned_pay_per_use_usd"]
        )
        savings["vs_gemini_always_on"] = costs.savings(
            monthly["gemini_usd"], monthly["tuned_always_on_usd"]
        )
        savings["vs_gemini_2027_pay_per_use"] = costs.savings(
            monthly["gemini_2027_usd"], monthly["tuned_pay_per_use_usd"]
        )
        savings["accuracy_delta_vs_gemini"] = tuned["accuracy"] - gem["accuracy"]
        monthly["throughput_note"] = (
            f"throughput {tuned['throughput_rps']:.2f} rps measured at concurrency "
            f"{ev.get('concurrency') if ev else '?'}; a different load changes it"
        )
    else:
        notes.append(
            "Serving and monthly comparison need an evaluation with both tuned-fireworks and gemini."  # noqa: E501
        )

    total = sum(s["usd"] for s in stages.values())
    return {
        "generated": datetime.now(UTC).isoformat(),
        "as_of": as_of.isoformat(),
        "usage": u,
        "stages": stages,
        "total_estimate_usd": round(total, 4),
        "models": models,
        "monthly": monthly,
        "savings": savings,
        "actuals": data.get("actuals", {}),
        "prices": {k: v for k, v in prices.items() if k != "settings"},
        "unverified_prices": sorted(
            k for k, v in prices.items() if k != "settings" and not v.get("verified")
        ),
        "notes": notes,
    }


def _usd(x: Any) -> str:
    return "n/a" if x is None else f"USD {x:,.2f}"


def render_md(rep: dict[str, Any]) -> str:
    lines = [
        "# Refinery cost and value report",
        "",
        f"Generated {rep['generated']}. Prices as of {rep['as_of']}. Projected volume "
        f"{rep['monthly'].get('volume', 0):,.0f} requests per month.",
        "",
        "## Summary",
        "",
        f"- Estimated total to build the dataset and model: **{_usd(rep['total_estimate_usd'])}** (estimate).",  # noqa: E501
        f"- Unverified prices in use: {', '.join(rep['unverified_prices']) or 'none'}.",
        "",
    ]
    lines += [
        "## Cost by stage",
        "",
        "| Stage | USD | Basis | Prices | Note |",
        "|---|---|---|---|---|",
    ]
    for k, s in rep["stages"].items():
        lines.append(
            f"| {k} | {s['usd']:,.4f} | {s['basis']} | "
            f"{'verified' if s['price_verified'] else 'unverified'} | {s['note']} |"
        )
    lines += [
        "",
        "## Quality vs cost per model",
        "",
        "| Model | Accuracy | Macro F1 | p50 ms | p95 ms | Avg tokens in/out | USD per 1M requests |",  # noqa: E501
        "|---|---|---|---|---|---|---|",
    ]
    for name, m in rep["models"].items():
        if "macro_f1" in m:
            lines.append(
                f"| {name} ({m['label']}) | {m['accuracy']:.4f} | {m['macro_f1']:.4f} | "
                f"{m['p50_ms']:.0f} | {m['p95_ms']:.0f} | {m['avg_input_tokens']:.0f}/"
                f"{m['avg_output_tokens']:.0f} | {_usd(m.get('serving_per_1m_usd'))} |"
            )
        else:
            acc = m.get("accuracy")
            lines.append(f"| {name} | {'n/a' if acc is None else f'{acc:.4f}'} | | | | | |")
    lines += ["", "## Serving cost per 1M requests", ""]
    for name, m in rep["models"].items():
        if m.get("serving_per_1m_usd") is not None:
            extra = (
                f" (from 2027-01-01: {_usd(m['serving_per_1m_usd_2027'])})"
                if "serving_per_1m_usd_2027" in m
                else ""
            )
            lines.append(f"- {name}: {_usd(m['serving_per_1m_usd'])}{extra} (estimate)")
    mo = rep["monthly"]
    lines += ["", f"## Monthly cost at {mo.get('volume', 0):,.0f} requests", ""]
    if "gemini_usd" in mo:
        lines += [
            f"- Tuned Gemma on Fireworks, pay per use: {_usd(mo['tuned_pay_per_use_usd'])} (estimate)",  # noqa: E501
            f"- Tuned Gemma on Fireworks, always on 730 h: {_usd(mo['tuned_always_on_usd'])} (estimate)",  # noqa: E501
            f"- Gemini 3.8 Flash at current price: {_usd(mo['gemini_usd'])}; from 2027-01-01: {_usd(mo['gemini_2027_usd'])} (estimate)",  # noqa: E501
            f"- Always-on break-even volume: {mo['break_even_always_on_requests']:,.0f} requests per month "  # noqa: E501
            f"now, {mo['break_even_always_on_requests_2027']:,.0f} from 2027-01-01",
            f"- {mo['throughput_note']}",
        ]
    else:
        lines.append("- Not available: needs an evaluation with tuned-fireworks and gemini.")
    lines += ["", "## Savings against Gemini", ""]
    for k, s in rep["savings"].items():
        if isinstance(s, dict):
            lines.append(f"- {k}: {_usd(s['usd'])} per month ({s['percent']:.1f}%) (estimate)")
        else:
            lines.append(f"- {k}: {s:+.4f}")
    if not rep["savings"]:
        lines.append("- Not available.")
    a = rep["actuals"]
    lines += ["", "## AWS actuals (Cost Explorer)", ""]
    if a.get("available"):
        lines.append(f"- Tagged total: {_usd(a['total_usd'])} (actual). {a.get('note', '')}")
        lines += [f"  - {k}: {_usd(v)}" for k, v in a.get("by_run", {}).items()]
    else:
        lines.append(f"- Not available. {a.get('note', '')}")
    lines += [
        "",
        "## Price table",
        "",
        "| Price | Value | Unit | Source | Read | Verified |",
        "|---|---|---|---|---|---|",
    ]
    for k, v in rep["prices"].items():
        lines.append(
            f"| {k} | {v['value']} | {v['unit']} | {v['source']} | {v.get('read') or 'not read'} | "
            f"{'yes' if v.get('verified') else 'NO'} |"
        )
    lines += ["", "## Notes and what is unverified", ""]
    lines += [f"- {n}" for n in rep["notes"]] or ["- None."]
    return "\n".join(lines) + "\n"


def build(
    ctx: Any,
    *,
    volume: float = 1_000_000,
    out_dir: str | Path | None = None,
    eval_id: str | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    prices = load_prices()
    data = data if data is not None else gather(ctx, eval_id=eval_id)
    rep = build_report(data, prices, volume=volume)
    out = Path(out_dir or f"report-{ctx.stage}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    (out / "report.md").write_text(render_md(rep), encoding="utf-8")
    return {"out_dir": str(out), "report": rep}


DRAFT_RULES = (
    "Write a plain-language narrative of this cost and value report for the owner. "
    "Use ONLY numbers that appear in report.json below; do not invent or round differently. "
    "Open with the headline: what the pipeline cost and whether the tuned model beats the frontier "
    "model on quality and cost, and why that matters. Then cover each stage, quality versus cost, "
    "serving cost per 1M requests, monthly cost at the projected volume, savings, and what is "
    "unverified. Label estimates and actuals. No em dashes, no filler words, short sentences."
)


def draft(
    ctx: Any,
    report_dir: str | Path,
    *,
    with_bedrock: bool = False,
    model: str | None = None,
    client: Any = None,
) -> dict[str, Any]:
    d = Path(report_dir)
    rep = (d / "report.json").read_text(encoding="utf-8")
    prompt = f"{DRAFT_RULES}\n\nreport.json:\n{rep}\n"
    if not with_bedrock:
        (d / "draft-prompt.md").write_text(prompt, encoding="utf-8")
        return {"path": str(d / "draft-prompt.md"), "bedrock": False}
    mid = model or ctx.stage_settings.prelabel_model_id
    if not mid:
        raise ValueError("no Bedrock model: pass --model or set the stage prelabel model")
    client = client or ctx.session.client("bedrock-runtime")
    r = client.converse(
        modelId=mid,
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"temperature": 0.2, "maxTokens": 2000},
    )
    text = "".join(p.get("text", "") for p in r["output"]["message"]["content"])
    (d / "draft.md").write_text(text, encoding="utf-8")
    return {"path": str(d / "draft.md"), "bedrock": True, "model": mid}
