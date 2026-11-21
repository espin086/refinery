"""Checks poc_pool against the real public datasets. Skipped when the files are absent."""

from pathlib import Path

import pytest

from refinery.core import poc_pool, recall
from refinery.core.detectors import chain, rules, secrets
from refinery.dataset_types import registry
from refinery.dataset_types.registry import ParseContext

pd = pytest.importorskip("pandas")
DATA = Path("/tmp/hf2/data")  # noqa: S108


def need(*names):
    for n in names:
        if not (DATA / n).exists():
            pytest.skip(f"{n} not available")


def test_nemotron_counts():
    need("nem_train.parquet", "nem_test.parquet")
    df = pd.concat([pd.read_parquet(DATA / f) for f in ("nem_train.parquet", "nem_test.parquet")])
    u = df.drop_duplicates("uid")
    assert int(u.document_type.map(poc_pool.is_support_ticket).sum()) == 909
    assert int(u.document_type.map(poc_pool.is_customer_complaint).sum()) == 758


def test_gretel_counts():
    need("gretel_train.parquet", "gretel_test.parquet")
    df = pd.concat(
        [pd.read_parquet(DATA / f) for f in ("gretel_train.parquet", "gretel_test.parquet")]
    )
    sel = df[
        df.document_type.isin(["IT support ticket", "Customer support conversational log"])
        & (df.language == "English")
    ]
    # The brief expected 1,715. Dropping duplicate texts gives 1,716; the extra row is a
    # degenerate one-word text ("python") whose spans point past its end.
    assert len(sel.drop_duplicates("generated_text")) == 1716
    sane = sel.drop_duplicates("generated_text")
    assert (
        len(sane[sane.generated_text.str.len() >= 10])
        == poc_pool.EXPECTED["gretel_english_tickets"]
    )


def test_rules_recall_sanity(capsys):
    need("nem_test.parquet")
    df = pd.read_parquet(DATA / "nem_test.parquet").drop_duplicates("uid").head(300)
    bd = registry.get("business-documents")
    scores = []
    for i, row in enumerate(df.to_dict("records")):
        ctx = ParseContext("sup_" + "0" * 26, "run_" + "0" * 26, "g", [], "nemotron", i)
        rec, truth = bd.parsers["nemotron"](row, ctx)
        text = bd.get_texts(rec)[0]
        found = chain.merge(rules.detect(text), secrets.detect(text))
        scores.append(recall.score(text, truth, found))
    total = recall.combine(scores)
    print(
        f"RECALL rules+secrets 300 docs: {total['recall']:.3f} ({total['caught']}/{total['truth']})"
    )
    assert total["truth"] > 0
    assert 0.0 < total["recall"] < 1.0
