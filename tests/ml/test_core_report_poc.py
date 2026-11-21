from __future__ import annotations

import gzip
import json
from datetime import date
from pathlib import Path

import pytest

from refinery.core import costs
from refinery.core import evaluation as e
from refinery.ops import poc, report
from refinery.poc import build_pool

DATA = Path("/tmp/hf2/data")  # noqa: S108


# -- core.evaluation ------------------------------------------------------------------------
def test_accuracy_f1_confusion_known_answers():
    gold = ["a", "a", "b", "b", "c"]
    pred = ["a", "b", "b", "b", "a"]
    assert e.accuracy(pred, gold) == 0.6
    cm = e.confusion_matrix(pred, gold)
    assert cm["labels"] == ["a", "b", "c"]
    assert cm["matrix"] == [[1, 1, 0], [0, 2, 0], [1, 0, 0]]
    pc = e.per_category(pred, gold)
    assert pc["a"]["precision"] == 0.5 and pc["a"]["recall"] == 0.5
    assert round(pc["b"]["f1"], 4) == 0.8 and pc["c"]["f1"] == 0.0
    assert round(e.macro_f1(pred, gold), 4) == round((0.5 + 0.8 + 0.0) / 3, 4)
    assert e.accuracy([], []) == 0.0
    with pytest.raises(ValueError):
        e.accuracy(["a"], [])


def test_latency_percentiles_and_tokens():
    lat = list(range(1, 101))
    s = e.latency_stats([float(x) for x in lat])
    assert (s["p50_ms"], s["p95_ms"], s["p99_ms"]) == (50.0, 95.0, 99.0)
    t = e.token_totals(
        [{"input_tokens": 300, "output_tokens": 5}, {"input_tokens": 100, "output_tokens": 1}]
    )
    assert t["input_tokens"] == 400 and t["avg_output_tokens"] == 3.0


def test_summarize_skips_errors():
    rows = [
        {"gold": "a", "pred": "a", "latency_ms": 10, "input_tokens": 1, "output_tokens": 1},
        {"gold": "b", "pred": "", "error": "Timeout"},
    ]
    s = e.summarize(rows)
    assert s["records"] == 2 and s["errors"] == 1 and s["accuracy"] == 1.0


# -- core.costs -----------------------------------------------------------------------------
def test_cost_known_answers():
    assert costs.api_cost_per_million_requests(300, 5, 0.75, 3.75) == pytest.approx(243.75)
    assert costs.gpu_cost_per_million_requests(8.0, 20) == pytest.approx(111.11, abs=0.01)
    assert costs.always_on_monthly(8.0) == pytest.approx(5840.0)
    per_m_2027 = costs.api_cost_per_million_requests(300, 5, 1.5, 7.5)
    assert per_m_2027 == pytest.approx(487.5)
    be = costs.break_even_volume(5840.0, per_m_2027)
    assert be == pytest.approx(11.97e6, rel=0.002)
    assert costs.token_cost(1e6, 1e6, 0.75, 3.75) == pytest.approx(4.5)
    sv = costs.savings(243.75, 111.11)
    assert sv["usd"] == pytest.approx(132.64) and sv["percent"] == pytest.approx(54.4, abs=0.1)
    assert costs.training_cost(3600, 1.515) == pytest.approx(1.515)
    assert costs.spot_savings_percent(1000, 300) == pytest.approx(70.0)
    with pytest.raises(ValueError):
        costs.gpu_cost_per_million_requests(8, 0)


# -- report ---------------------------------------------------------------------------------
def _model(acc, rps=0.0, tin=300.0, tout=5.0, wall=100.0):
    return {
        "accuracy": acc,
        "macro_f1": acc - 0.01,
        "errors": 0,
        "model_label": "x",
        "latency": {"p50_ms": 100.0, "p95_ms": 200.0},
        "throughput_rps": rps,
        "wall_seconds": wall,
        "tokens": {
            "avg_input_tokens": tin,
            "avg_output_tokens": tout,
            "input_tokens": tin * 500,
            "output_tokens": tout * 500,
        },
    }


DATA_IN = {
    "usage": {
        "runs": 2,
        "records": 5882,
        "chars": 3_000_000,
        "shards": 4,
        "prelabel_in": 0,
        "prelabel_out": 0,
        "lambda_gb_seconds": 0,
        "transitions": 0,
        "s3_gb": 0,
    },
    "jobs": [
        {"tier": "private", "records": 500},
        {"tier": "public", "records": 4500, "workers": 3},
    ],
    "trains": [{"billable_seconds": 3600, "training_seconds": 7200}],
    "evals": [
        {
            "concurrency": 4,
            "training_job": {"base_accuracy": 0.3, "tuned_accuracy": 0.88},
            "models": {"tuned-fireworks": _model(0.9, rps=20.0), "gemini": _model(0.92)},
        }
    ],
    "actuals": {"available": False, "note": "Cost Explorer unavailable (tags)"},
}


def test_report_numbers_and_sections():
    rep = report.build_report(
        DATA_IN, report.load_prices(), volume=10_000_000, as_of=date(2026, 12, 1)
    )
    assert rep["models"]["gemini"]["serving_per_1m_usd"] == pytest.approx(243.75)
    assert rep["models"]["gemini"]["serving_per_1m_usd_2027"] == pytest.approx(487.5)
    assert rep["models"]["tuned-fireworks"]["serving_per_1m_usd"] == pytest.approx(111.11, abs=0.01)
    m = rep["monthly"]
    assert m["tuned_always_on_usd"] == pytest.approx(5840)
    assert m["gemini_usd"] == pytest.approx(2437.5)
    assert m["break_even_always_on_requests_2027"] == pytest.approx(11.98e6, rel=0.01)
    assert rep["stages"]["train"]["usd"] == pytest.approx(1.515)
    assert rep["stages"]["train"]["price_verified"] is False
    assert "comprehend_per_100_chars" in rep["unverified_prices"]
    assert rep["savings"]["vs_gemini_pay_per_use"]["usd"] > 0
    md = report.render_md(rep)
    for heading in (
        "## Summary",
        "## Cost by stage",
        "## Quality vs cost per model",
        "## Serving cost per 1M requests",
        "## Monthly cost at 10,000,000 requests",
        "## Savings against Gemini",
        "## AWS actuals (Cost Explorer)",
        "## Price table",
        "## Notes and what is unverified",
    ):
        assert heading in md
    assert "estimate" in md and "unverified" in md and "verified" in md


def test_report_prices_have_sources_and_flags():
    p = report.load_prices()
    for k, v in p.items():
        if k == "settings":
            continue
        assert {"value", "unit", "source", "verified"} <= set(v), k
    assert p["fireworks_h100_hour"]["value"] == 8.0 and p["fireworks_h100_hour"]["verified"]
    assert p["gemini_3_8_flash_output_2027"]["value"] == 7.5


def test_report_without_evaluation_notes_gap():
    rep = report.build_report({**DATA_IN, "evals": []}, report.load_prices(), volume=1e6)
    assert any("No evaluation" in n for n in rep["notes"])
    assert "Not available" in report.render_md(rep)


def test_cost_explorer_unavailable_is_noted(ctx):
    class CE:
        def get_cost_and_usage(self, **k):
            raise RuntimeError("no tags")

    from datetime import UTC, datetime

    out = report.cost_explorer(ctx, datetime.now(UTC), CE())
    assert out["available"] is False and "cost allocation tags" in out["note"]


def test_build_and_draft_files(ctx, tmp_path):
    r = report.build(ctx, volume=1e6, out_dir=tmp_path / "r", data=DATA_IN)
    assert (tmp_path / "r" / "report.json").exists() and (tmp_path / "r" / "report.md").exists()
    d = report.draft(ctx, tmp_path / "r")
    text = Path(d["path"]).read_text()
    assert d["path"].endswith("draft-prompt.md") and "report.json" in text
    assert (
        json.loads(text.split("report.json:\n", 1)[1])["total_estimate_usd"]
        == r["report"]["total_estimate_usd"]
    )

    class BR:
        def converse(self, **k):
            assert "report.json" in k["messages"][0]["content"][0]["text"]
            return {"output": {"message": {"content": [{"text": "narrative"}]}}}

    d2 = report.draft(ctx, tmp_path / "r", with_bedrock=True, client=BR())
    assert Path(d2["path"]).read_text() == "narrative"


# -- poc ------------------------------------------------------------------------------------
def _need(*names):
    for n in names:
        if not (DATA / n).exists():
            pytest.skip(f"{n} not available")


def test_build_pool_counts_and_canaries(tmp_path):
    pytest.importorskip("pandas")
    _need(
        "nem_train.parquet",
        "nem_test.parquet",
        "gretel_train.parquet",
        "gretel_test.parquet",
        "bitext.parquet",
    )
    s = build_pool.build(DATA, tmp_path)
    assert s["per_source"] == {"nemotron": 1667, "gretel": 1715, "bitext": 2500}
    assert s["total"] == 5882 and s["recall_set"] == 2000
    seen = 0
    for letter, name in (("A", "supplier-a.jsonl"), ("B", "supplier-b.jsonl")):
        canary = s["canaries"][letter]
        for line in (tmp_path / "upload" / name).read_text().splitlines():
            row = json.loads(line)
            seen += 1
            assert canary in row[build_pool.TEXT_FIELD[row["_source"]]]
            assert row["_source"] in {"nemotron", "gretel", "bitext"}
    assert seen == 5882
    assert json.loads((tmp_path / "canaries.json").read_text()) == s["canaries"]
    nem = s["per_supplier"]["A"]["nemotron"] + s["per_supplier"]["B"]["nemotron"]
    assert nem == 1667  # 909 tickets + 758 complaints, unique uid


def test_supplier_split_is_stable():
    assert build_pool.supplier_for("nemotron:x") == build_pool.supplier_for("nemotron:x")
    assert {build_pool.supplier_for(f"k{i}") for i in range(50)} == {"A", "B"}
    assert build_pool.canary_for("A") != build_pool.canary_for("B")


def test_canary_scan_finds_cross_supplier_leak(ctx):
    s3 = ctx.session.client("s3")
    canaries = {"A": "CANARY-A-111", "B": "CANARY-B-222"}
    sids = {"A": "sup_A", "B": "sup_B"}

    def put(zone, key, text):
        s3.put_object(Bucket=ctx.settings.bucket(zone), Key=key, Body=gzip.compress(text.encode()))

    put("clean", "sup_A/run/shards/0.jsonl.gz", "ok CANARY-A-111")
    put("clean", "sup_B/run/shards/0.jsonl.gz", "ok CANARY-B-222")
    clean = poc.canary_scan(ctx, canaries, sids, s3=s3, logs=_NoLogs())
    assert clean["passed"] and clean["conclusive"] and clean["cross_supplier_hits"] == 0
    put("labeled", "sup_B/run/j/x.jsonl.gz", "leak CANARY-A-111")
    leaked = poc.canary_scan(ctx, canaries, sids, s3=s3, logs=_NoLogs())
    assert not leaked["passed"] and leaked["cross_supplier_hits"] == 1


class _NoLogs:
    def get_paginator(self, name):
        class P:
            def paginate(self, **k):
                return [{"logGroups": []}]

        return P()


def test_measures_pass_fail_not_measured():
    state = {
        "publish": {"x": 1},
        "dataset": "support-tickets@2026.12.1",
        "runs": {},
        "training": {"evaluation": {"base_accuracy": 0.3, "tuned_accuracy": 0.8}},
        "canary": {
            "passed": True,
            "conclusive": True,
            "cross_supplier_hits": 0,
            "objects_scanned": 9,
            "log_hits": 0,
            "own_canary_objects": {"A": 1, "B": 1},
            "unreadable_objects": 0,
        },
    }
    score = {
        "recall": {"overall": 0.995, "by_type": {}},
        "label_accuracy": {"private": 0.9},
        "source_mix": {"bitext": 1},
    }
    ms = {
        m["measure"]: m["status"]
        for m in poc.evaluate_measures(
            state,
            score,
            {"pooled": True, "records": 5, "label_tier": "x"},
            [{"tier": "private", "records": 500}],
        )
    }
    assert ms["De-identification recall at or above threshold"] == "PASS"
    assert ms["At least 5000 human-labeled records"] == "FAIL"
    assert ms["Tuned accuracy above base on held-out records"] == "PASS"
    assert ms["1 GB clean within 15 minutes"] == "NOT MEASURED"
    assert ms["Tenant isolation: no canary outside its own supplier"] == "PASS"


def test_run_orchestration_order_and_leak_stops(ctx, tmp_path, monkeypatch):
    calls = []
    wd = tmp_path / "pd"
    (wd / "upload").mkdir(parents=True)
    for n in ("supplier-a.jsonl", "supplier-b.jsonl", "recall-set.jsonl"):
        (wd / "upload" / n).write_text("{}\n")
    (wd / "agreement.txt").write_text("a")
    (wd / "canaries.json").write_text(json.dumps({"A": "CA", "B": "CB"}))
    (wd / "pool-summary.json").write_text("{}")
    plat = poc._platform

    def rec(name, ret=None):
        def f(*a, **k):
            calls.append(name)
            return ret(*a, **k) if callable(ret) else (ret or {})

        return f

    n = {"i": 0}

    def sup(c, name, profile=None):
        n["i"] += 1
        return {"supplier_id": f"sup_{n['i']}"}

    monkeypatch.setattr(plat, "add_supplier", rec("supplier", sup))
    monkeypatch.setattr(plat, "add_grant", rec("grant"))
    monkeypatch.setattr(
        plat,
        "create_intake",
        rec("intake", lambda *a, **k: {"run_id": f"run_{len(calls)}", "url": "u"}),
    )
    monkeypatch.setattr(plat, "upload_via_link", rec("upload"))
    monkeypatch.setattr(plat, "label_consolidate", rec("consolidate"))
    monkeypatch.setattr(plat, "review_approve", rec("approve"))
    monkeypatch.setattr(plat, "datasets_publish", rec("publish", {"version": "v"}))
    monkeypatch.setattr(
        poc, "canary_scan", lambda *a, **k: {"cross_supplier_hits": 1, "log_hits": 0}
    )
    r = None
    with pytest.raises(poc.PocError, match="canary leak"):
        r = poc.run(
            ctx, auto=True, workdir=wd, wait_fn=lambda c, rid, until, **k: {"status": "prelabeled"}
        )
    assert r is None
    assert (
        calls.index("grant")
        < calls.index("upload")
        < calls.index("consolidate")
        < calls.index("approve")
        < calls.index("publish")
    )
    assert calls.count("upload") == 3 and "label_verify" not in calls
