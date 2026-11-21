import gzip
import json

import pytest

from refinery.training import data

CATS = ["billing", "shipping", "other"]


def rec(rid, label, text="hi"):
    meta = {"record_id": rid, "dataset_type": "support-tickets", "source": "t"}
    if label is not None:
        meta["label"] = label
    return {"messages": [{"role": "user", "content": text}], "metadata": meta}


def write(path, records):
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in records)


def test_load_and_skip_unlabeled(tmp_path):
    shards = tmp_path / "shards"
    shards.mkdir()
    write(shards / "part-00000.jsonl.gz", [rec("a", "billing"), rec("b", None)])
    write(shards / "part-00001.jsonl.gz", [rec("c", "shipping", "where is it")])
    records = data.load_records(tmp_path)
    assert len(records) == 3
    examples = data.build_examples(records, CATS)
    assert [e["record_id"] for e in examples] == ["a", "c"]
    assert examples[1]["text"] == "where is it"
    assert "billing, shipping, other" in examples[0]["instruction"]


def test_build_messages():
    ex = data.build_example(rec("a", "billing", "refund me"), CATS)
    full = data.build_messages(ex)
    assert [m["role"] for m in full] == ["user", "assistant"]
    assert full[1]["content"] == "billing"
    assert "refund me" in full[0]["content"]
    assert len(data.build_messages(ex, include_target=False)) == 1


def test_split_deterministic_and_disjoint():
    exs = [data.build_example(rec(f"r{i}", "billing"), CATS) for i in range(1000)]
    t1, e1 = data.split_examples(exs, 0.1, 42)
    _t2, e2 = data.split_examples(list(reversed(exs)), 0.1, 42)
    assert {e["record_id"] for e in e1} == {e["record_id"] for e in e2}
    assert len(t1) + len(e1) == 1000
    assert 60 < len(e1) < 140
    assert not {e["record_id"] for e in e1} & {e["record_id"] for e in t1}
    _, e3 = data.split_examples(exs, 0.1, 7)
    assert {e["record_id"] for e in e3} != {e["record_id"] for e in e1}


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("billing", "billing"),
        ("  Billing.\n", "billing"),
        ("Shipping\nextra", "shipping"),
        ("I think it is shipping", "shipping"),
        ("gibberish", "other"),
        ("", "other"),
    ],
)
def test_normalize_label(text, want):
    assert data.normalize_label(text, CATS) == want


def test_accuracy():
    assert data.exact_match_accuracy(["a", "b"], ["a", "c"]) == 0.5
    assert data.exact_match_accuracy([], []) == 0.0
    with pytest.raises(ValueError):
        data.exact_match_accuracy(["a"], [])
