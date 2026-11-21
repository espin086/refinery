from datetime import UTC, date, datetime, timedelta

import pytest

from refinery.core import consolidate as c
from refinery.core import poc_pool, publish, sourcing
from refinery.core.models import Grant, Judgment

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def j(rid, value, src="human", tier="private", n=0, task="t"):
    return Judgment(
        record_id=rid,
        task=task,
        value=value,
        source=src,
        tier="model" if src == "model" else tier,
        job_id="job_1",
        at=T0 + timedelta(minutes=n),
    )


def test_majority_and_agreement():
    r = c.consolidate([j("a", "x"), j("a", "x"), j("a", "y"), j("a", "y", "model")], "t")["a"]
    assert r["value"] == "x" and abs(r["agreement"] - 2 / 3) < 1e-9
    assert r["human_votes"] == 3 and r["model_value"] == "y" and r["tiers"] == ["model", "private"]


def test_tie_prefers_model_then_lexical():
    assert c.consolidate([j("a", "x"), j("a", "y"), j("a", "y", "model")], "t")["a"]["value"] == "y"
    assert c.consolidate([j("a", "x"), j("a", "y"), j("a", "z", "model")], "t")["a"]["value"] == "x"
    assert c.consolidate([j("a", "y"), j("a", "x")], "t")["a"]["value"] == "x"


def test_model_only_and_other_task_ignored():
    r = c.consolidate([j("a", "m", "model"), j("a", "q", task="other")], "t")["a"]
    assert r["value"] == "m" and r["agreement"] == 1.0 and r["human_votes"] == 0
    assert "b" not in c.consolidate([j("b", "q", task="other")], "t")


def test_pii_flag_not_a_vote():
    r = c.consolidate([j("a", c.PII_FLAG_VALUE), j("a", "x"), j("a", "x", "model")], "t")["a"]
    assert r["pii_flag"] and r["value"] == "x" and r["human_votes"] == 1


def test_latest_model_value_wins():
    r = c.consolidate([j("a", "old", "model", n=0), j("a", "new", "model", n=5)], "t")["a"]
    assert r["model_value"] == "new"


def test_tier_stats():
    js = [
        j("a", "x", "model"),
        j("a", "x", tier="private"),
        j("b", "y", "model"),
        j("b", "z", tier="private"),
        j("b", "y", tier="vendor"),
    ]
    s = c.tier_stats(js, "t", truth={"a": "x", "b": "y"})
    assert s["private"]["records"] == 2 and s["private"]["agreement_with_model"] == 0.5
    assert s["private"]["accuracy"] == 0.5 and s["vendor"]["accuracy"] == 1.0
    assert "accuracy" not in c.tier_stats(js, "t")["private"]


SUP = "sup_" + "0" * 26


def grant(**kw):
    base = dict(
        grant_id="grt_" + "0" * 26,
        supplier_id=SUP,
        uses=["training"],
        starts=date(2026, 1, 1),
        agreement_sha256="x",
    )
    return Grant(**{**base, **kw})


def test_public_needs_grant_low_excerpt():
    g = grant(labeling_tiers=["private", "public"])
    assert (
        sourcing.route(g, "low", "excerpt", rule="cheapest", costs={"private": 5, "public": 1})
        == "public"
    )
    assert sourcing.route(g, "high", "excerpt") == "private"
    assert sourcing.route(g, "low", "full") == "private"
    assert (
        sourcing.route(
            grant(), "low", "excerpt", rule="cheapest", costs={"private": 5, "public": 1}
        )
        == "private"
    )


def test_setting_outside_grant_raises():
    with pytest.raises(sourcing.NotAllowed):
        sourcing.route(grant(), "low", "excerpt", setting="public")
    with pytest.raises(sourcing.NotAllowed):
        sourcing.route(
            grant(labeling_tiers=["private", "public"]), "high", "excerpt", setting="public"
        )
    with pytest.raises(sourcing.NotAllowed):
        sourcing.route(grant(), "low", "excerpt", setting="vendor")
    with pytest.raises(sourcing.NotAllowed):
        sourcing.route(grant(), "low", "excerpt", available=["vendor"])
    with pytest.raises(sourcing.NotAllowed):
        sourcing.route(grant(), "low", "excerpt", setting="private", available=[])
    assert (
        sourcing.route(grant(labeling_tiers=["vendor"]), "low", "full", setting="vendor")
        == "vendor"
    )


def test_fastest_rule():
    g = grant(labeling_tiers=["private", "vendor"])
    assert (
        sourcing.route(g, "low", "full", rule="fastest", speeds={"private": 1, "vendor": 9})
        == "vendor"
    )


def test_versions_and_hash():
    assert publish.is_valid_version("2026.11.1") and publish.is_valid_version("2026.12.10")
    assert not publish.is_valid_version("2026.13.1") and not publish.is_valid_version("2026.11.0")
    assert not publish.is_valid_version("v1") and not publish.is_valid_version("")
    assert (
        publish.sha256_hex(b"")
        == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    )


def test_label_tier():
    assert publish.label_tier(0, 0, 0) == "clean"
    assert publish.label_tier(100, 0, 1.0) == "model-labeled"
    assert publish.label_tier(100, 100, 0.8) == "human-verified"
    assert publish.label_tier(100, 100, 0.79) == "model-labeled"
    assert publish.label_tier(100, 99, 1.0) == "model-labeled"


def test_pooling_check():
    a, b = "sup_" + "A" * 26, "sup_" + "B" * 26
    assert publish.check_pooling([a], {})[0]
    assert publish.check_pooling([a, b], {a: grant(pooling=True), b: grant(pooling=True)}) == (
        True,
        "ok",
    )
    ok, why = publish.check_pooling([a, b], {a: grant(pooling=True), b: grant()})
    assert not ok and b in why
    assert not publish.check_pooling([a, b], {a: grant(pooling=True)})[0]


def test_manifest_scorecard_lineage_card():
    shards = [
        {
            "name": "part-00000.jsonl.gz",
            "sha256": "ab",
            "bytes": 10,
            "records": 3,
            "suppliers": [SUP],
            "grants": ["g"],
            "runs": ["r"],
            "extra": 1,
        }
    ]
    m = publish.manifest(
        "support-tickets", "2026.11.1", "2026-11-20T00:00:00Z", "clean", shards, [SUP, SUP], False
    )
    assert m["records"] == 3 and m["suppliers"] == [SUP] and "extra" not in m["shards"][0]
    sc = publish.scorecard(
        {"recall": 0.995, "by_label": {"email": {"recall": 1.0}}},
        "clean",
        {"private": 0.9},
        {"nemotron": 3},
        0.01,
        threshold=0.99,
    )
    assert sc["recall"]["overall"] == 0.995 and sc["recall"]["by_type"] == {"email": 1.0}
    assert "label_accuracy" not in sc
    assert publish.lineage(shards)["shards"][0]["runs"] == ["r"]
    card = publish.dataset_card(m, sc, [{"name": "x"}])
    assert card.startswith("# support-tickets 2026.11.1") and "0.9950" in card


def test_poc_pool():
    assert poc_pool.is_support_ticket("IT support ticket")
    assert not poc_pool.is_support_ticket("Parking ticket")
    assert not poc_pool.is_support_ticket("Support ticket policy")
    assert poc_pool.is_customer_complaint("Customer complaint letter")
    assert not poc_pool.is_customer_complaint("Employee complaint form")
    assert not poc_pool.is_customer_complaint("IT support ticket")
    a = poc_pool.stable_sample([f"k{i}" for i in range(50)], 5, "s")
    assert a == poc_pool.stable_sample([f"k{i}" for i in reversed(range(50))], 5, "s")
    assert a != poc_pool.stable_sample([f"k{i}" for i in range(50)], 5, "t")
    assert poc_pool.EXPECTED["bitext_sample"] == 2500


def test_key_safe_ids():
    from refinery.core import ids, keys

    rid = ids.new_id("run", b"\x01" * 10, 1)
    sid = ids.new_id("sup", b"\x02" * 10, 1)
    rec_id = f"{rid}-{3:07d}"
    assert keys.object_key("clean", sid, rid, rec_id + ".json").startswith(sid + "/" + rid)
