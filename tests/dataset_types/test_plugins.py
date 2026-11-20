import json

import pytest

from refinery.core.consolidate import PII_FLAG_VALUE
from refinery.core.models import Record
from refinery.dataset_types import registry
from refinery.dataset_types.registry import ParseContext

CTX = ParseContext(
    supplier_id="sup_" + "0" * 26,
    run_id="run_" + "0" * 26,
    grant_id="g",
    uses=["training"],
    source="nemotron",
    index=7,
)


def test_registry():
    assert registry.names() == ["business-documents", "support-tickets"]
    assert registry.get("support-tickets").task == "issue-category"
    with pytest.raises(KeyError):
        registry.get("nope")
    assert CTX.record_id == "run_" + "0" * 26 + "-0000007"


def test_incomplete_type_raises():
    st = registry.get("support-tickets")
    with pytest.raises(ValueError):
        registry.DatasetType(**{**st.__dict__, "categories": ()})


def test_categories():
    cats = registry.get("support-tickets").categories
    assert len(cats) == 13 and "technical" in cats and "other" in cats and "refund" in cats


def test_parse_nemotron_string_spans():
    st = registry.get("support-tickets")
    row = {
        "uid": "u1",
        "domain": "Banking",
        "document_type": "ticket",
        "text": "Hi Brian, ok",
        "spans": "[{'start': 3, 'end': 8, 'text': 'Brian', 'label': 'first_name'}]",
    }
    rec, spans = st.parsers["nemotron"](row, CTX)
    assert rec.source_ref == "nemotron:u1" and rec.rights == {"grant_id": "g", "uses": ["training"]}
    assert [(s.start, s.end, s.label) for s in spans] == [(3, 8, "first_name")]
    assert st.get_texts(rec) == ["Hi Brian, ok"]
    row["spans"] = [
        {"start": 3, "end": 8, "label": "first_name"},
        {"start": 50, "end": 60, "label": "x"},
    ]
    assert len(st.parsers["nemotron"](row, CTX)[1]) == 1


def test_parse_gretel_and_bitext_upload():
    st = registry.get("support-tickets")
    rec, spans = st.parsers["gretel"](
        {
            "document_type": "IT support ticket",
            "generated_text": "My addr 12 Main",
            "pii_spans": '[{"start": 8, "end": 15, "label": "street_address"}]',
            "domain": "x",
        },
        CTX,
    )
    assert (
        rec.source_ref.startswith("gretel:") and len(rec.source_ref) == 7 + 16 and len(spans) == 1
    )
    rec, spans = st.parsers["bitext"](
        {
            "instruction": "cancel it",
            "response": "done",
            "category": "CANCEL",
            "intent": "cancel_order",
            "flags": "B",
        },
        CTX,
    )
    assert spans == [] and rec.labels == {"truth": {"issue-category": "cancel"}}
    assert [m["role"] for m in rec.content["messages"]] == ["customer", "agent"]
    rec, _ = st.parsers["upload"](
        {
            "id": "t9",
            "subject": "Hi",
            "messages": [{"role": "user", "text": "a"}, {"role": "assistant", "text": "b"}],
        },
        CTX,
    )
    assert rec.source_ref == "upload:t9" and st.get_texts(rec) == ["Hi", "a", "b"]
    rec2 = st.set_texts(rec, ["S", "A", "B"])
    assert rec2.content["subject"] == "S" and rec2.content["messages"][1]["text"] == "B"
    assert rec.content["subject"] == "Hi"  # original untouched
    with pytest.raises(ValueError):
        st.set_texts(rec, ["only"])
    rec3, _ = st.parsers["upload"]({"text": "plain"}, CTX)
    assert rec3.source_ref.startswith("upload:") and st.get_texts(rec3) == ["plain"]


def test_model_output_parsing():
    st = registry.get("support-tickets")
    assert st.parse_model_output('Sure: {"label": "Refund", "confidence": 0.8}') == ("refund", 0.8)
    assert st.parse_model_output('{"label": "refund", "confidence": 7}') == ("refund", 1.0)
    assert st.parse_model_output('{"label": "bogus", "confidence": 0.9}') == ("other", 0.0)
    assert st.parse_model_output("no json here") == ("other", 0.0)
    assert st.parse_model_output("") == ("other", 0.0)
    assert st.parse_model_output('{"label": "order", "confidence": "high"}') == ("order", 0.0)


def test_prompt_and_template():
    st = registry.get("support-tickets")
    p = st.prelabel_prompt("my card was charged twice")
    assert "my card was charged twice" in p and "refund" in p and '"label"' in p
    h = st.gt_template(st.categories)
    assert "<crowd-form>" in h and "<crowd-classifier" in h and "{{ task.input.taskObject }}" in h
    assert "This contains personal information" in h
    assert registry.map_gt_label("This contains personal information") == PII_FLAG_VALUE
    assert registry.map_gt_label("refund") == "refund"


def test_export_and_excerpt():
    st = registry.get("support-tickets")
    rec, _ = st.parsers["bitext"](
        {"instruction": "cancel it", "response": "done", "category": "CANCEL", "intent": "x"}, CTX
    )
    rec = rec.model_copy(
        update={
            "labels": {"truth": {"issue-category": "cancel"}, "final": {"issue-category": "cancel"}}
        }
    )
    out = st.export(rec)
    assert out["messages"] == [
        {"role": "user", "content": "cancel it"},
        {"role": "assistant", "content": "done"},
    ]
    assert out["metadata"] == {
        "record_id": rec.record_id,
        "dataset_type": "support-tickets",
        "label": "cancel",
        "source": "nemotron",
    }
    blob = json.dumps(out)
    assert "truth" not in blob and "spans" not in blob and "deid" not in blob
    assert st.export(rec.model_copy(update={"labels": None}))["metadata"]["label"] is None
    assert st.excerpt(rec) == "cancel it"


def test_business_documents():
    bd = registry.get("business-documents")
    rec, spans = bd.parsers["nemotron"](
        {
            "uid": "u",
            "domain": "Banking",
            "document_type": "Loan",
            "text": "Dear Bob",
            "spans": "[{'start': 5, 'end': 8, 'label': 'first_name'}]",
        },
        CTX,
    )
    assert bd.get_texts(rec) == ["Dear Bob"] and len(spans) == 1
    assert bd.get_texts(bd.set_texts(rec, ["Dear X"])) == ["Dear X"]
    assert bd.export(rec)["metadata"]["label"] is None
    assert isinstance(rec, Record) and bd.excerpt(rec) == "Dear Bob"
