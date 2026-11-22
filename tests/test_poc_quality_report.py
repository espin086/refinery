"""scripts/poc_quality_report.py against a hand-built run with known answers."""

from __future__ import annotations

import gzip
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def report():
    spec = importlib.util.spec_from_file_location(
        "poc_quality_report", ROOT / "scripts" / "poc_quality_report.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")


def _record(rid: str, text: str) -> dict:
    return {
        "record_id": rid,
        "dataset_type": "business-documents",
        "schema_version": 1,
        "supplier_id": "sup_x",
        "run_id": "run_x",
        "source": "nemotron",
        "source_ref": "nemotron:1",
        "content": {"text": text},
    }


def test_replaced_tokens_marks_only_what_changed(report):
    gone = report.replaced_tokens("Call Jane Doe on Monday", "Call Mary Roe on Monday")
    assert gone == [False, True, True, False, False]


def test_score_run_known_answers(report, tmp_path):
    #          0    1    2   3    4       5    6      7
    original = "Call Jane Doe at Acme on Monday CANARY-A-0123abcd."
    cleaned = "Call Mary Roe at Acme on [DATE] CANARY-X-ffff0000."
    spans = [
        {"start": 5, "end": 13, "label": "full_name"},  # caught
        {"start": 17, "end": 21, "label": "company_name"},  # missed
    ]
    q, c = tmp_path / "q", tmp_path / "c"
    _write(q / "shards" / "00000.jsonl.gz", [_record("r1", original), _record("r2", "no truth")])
    _write(c / "shards" / "00000.jsonl.gz", [_record("r1", cleaned), _record("r2", "no truth")])
    _write(q / "truth" / "00000.jsonl.gz", [{"record_id": "r1", "spans": spans}])

    out = report.score_run(q, c)

    assert out["records_scored"] == 1 and out["records_total"] == 2
    assert out["span_recall"] == {"truth": 2, "caught": 1, "recall": 0.5}
    # Jane, Doe caught; Acme missed; Monday replaced with no truth label; Call, at, on untouched
    assert {k: out["token"][k] for k in ("tp", "fp", "fn", "tn")} == {
        "tp": 2,
        "fp": 1,
        "fn": 1,
        "tn": 3,
    }
    assert out["token"]["precision"] == pytest.approx(2 / 3)
    assert out["token"]["recall"] == pytest.approx(2 / 3)
    assert out["token"]["accuracy"] == pytest.approx(5 / 7)
    assert out["canary_tokens"] == {"total": 1, "replaced": 1}
    assert out["by_label"]["company_name"]["missed"] == 1


def test_ignored_attribute_labels_are_neither_right_nor_wrong(report, tmp_path):
    q, c = tmp_path / "q", tmp_path / "c"
    _write(q / "shards" / "00000.jsonl.gz", [_record("r1", "She is a nurse")])
    _write(c / "shards" / "00000.jsonl.gz", [_record("r1", "She is a nurse")])
    spans = [{"start": 9, "end": 14, "label": "occupation"}]
    _write(q / "truth" / "00000.jsonl.gz", [{"record_id": "r1", "spans": spans}])
    out = report.score_run(q, c)
    assert out["span_recall"]["truth"] == 0
    assert out["token"]["fn"] == 0 and out["token"]["tn"] == 3
