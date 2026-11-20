from datetime import UTC, datetime

import pytest

from refinery.core import excerpts, ledger, recall, sharding, sizing
from refinery.core.models import Entity, Judgment, Span


def ent(s, e):
    return Entity(start=s, end=e, type="X", detector="t")


def test_recall_math():
    truth = [
        Span(start=0, end=10, label="email"),
        Span(start=20, end=30, label="ssn"),
        Span(start=40, end=50, label="occupation"),
    ]
    r = recall.score("x" * 60, truth, [ent(0, 10), ent(20, 24)])
    assert r["truth"] == 2 and r["caught"] == 1 and r["recall"] == 0.5
    assert r["by_label"]["email"]["recall"] == 1.0 and r["by_label"]["ssn"]["recall"] == 0.0
    assert "occupation" not in r["by_label"] and r["found"] == 2
    r2 = recall.score("x" * 60, truth, [ent(20, 25)])  # exactly 50% covered counts
    assert r2["by_label"]["ssn"]["caught"] == 1
    assert recall.score("", [], [])["recall"] == 1.0


def test_combine_micro_and_gate():
    a = {
        "truth": 10,
        "caught": 10,
        "recall": 1.0,
        "by_label": {"a": {"truth": 10, "caught": 10}},
        "found": 3,
    }
    b = {
        "truth": 90,
        "caught": 80,
        "recall": 80 / 90,
        "by_label": {"a": {"truth": 90, "caught": 80}},
        "found": 5,
    }
    c = recall.combine([a, b])
    assert c["recall"] == 0.9 and c["by_label"]["a"]["recall"] == 0.9 and c["found"] == 8
    assert recall.gate(c, 0.9) and not recall.gate(c, 0.99)


def test_leak_search():
    assert (
        recall.leak_search(["Hello Brian  Smith here", "ok"], ["brian smith", "zed", "Nope Name"])
        == 1
    )
    assert recall.leak_search(["abc"], ["abc"], min_len=4) == 0


def test_sizing():
    assert sizing.workers_needed(100 * 10**9, 20_000, 4 * 3600) == 348
    assert sizing.workers_needed(1, 1000, 10) == 1
    assert sizing.eta_seconds(1000, 10, 5) == 20
    assert sizing.shard_bytes(20_000) == 4_000_000
    assert sizing.shard_bytes(100, 300) == 30_000
    with pytest.raises(ValueError):
        sizing.workers_needed(1, 0, 1)


def test_sharding():
    items = [{"i": i, "t": "x" * 50} for i in range(10)]
    shards = list(sharding.shard(items, 200))
    assert sum(len(s) for s in shards) == 10 and all(shards)
    assert [i for s in shards for i in s] == items
    big = [{"t": "y" * 1000}, {"t": "a"}]
    sh = list(sharding.shard(big, 100))
    assert len(sh) == 2 and sh[0] == [big[0]]
    assert list(sharding.shard([], 100)) == []
    blob = sharding.to_jsonl_gz(items)
    assert sharding.from_jsonl_gz(blob) == items
    assert sharding.to_jsonl_gz(items) == blob  # deterministic
    assert sharding.from_jsonl_gz(sharding.to_jsonl_gz([{"u": "é\n"}])) == [{"u": "é\n"}]


def test_excerpts():
    assert excerpts.make("short text") == "short text"
    long = "First sentence here. " * 40
    out = excerpts.make(long, 100)
    assert len(out) <= 100 and out.endswith(".")
    out = excerpts.make("word " * 100, 50)
    assert len(out) <= 53 and out.endswith("...")
    assert excerpts.has_identifiers("write to a@b.com")
    assert not excerpts.has_identifiers("my router is broken")
    assert excerpts.has_identifiers("ask Brian about it", ["brian"])


def test_ledger_roundtrip():
    js = [
        Judgment(
            record_id="r1",
            task="t",
            value="a",
            source="model",
            tier="model",
            job_id="job_1",
            at=datetime(2026, 1, 1, tzinfo=UTC),
            confidence=0.9,
        ),
        Judgment(
            record_id="r1",
            task="t",
            value="b",
            source="human",
            tier="private",
            job_id="job_1",
            at=datetime(2026, 1, 2, tzinfo=UTC),
            annotator="w1",
        ),
    ]
    text = ledger.to_lines(js)
    assert text.count("\n") == 2 and ledger.from_lines(text) == js
    assert ledger.from_lines("") == []
