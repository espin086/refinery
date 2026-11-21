from datetime import date

import pytest

from refinery.core import grants, runstate
from refinery.core.models import Grant

SUP = "sup_" + "0" * 26


def g(**kw):
    base = dict(
        grant_id="grt_" + "0" * 26,
        supplier_id=SUP,
        uses=["training"],
        starts=date(2026, 1, 1),
        agreement_sha256="x",
    )
    return Grant(**{**base, **kw})


def test_allows_reasons():
    t = date(2026, 6, 1)
    assert grants.allows(g(), "training", t) == (True, "ok")
    assert grants.allows(None, "training", t) == (False, "no-grant")
    assert grants.allows(g(revoked=True), "training", t) == (False, "revoked")
    assert grants.allows(g(), "training", date(2025, 12, 31)) == (False, "not-started")
    assert grants.allows(g(ends=date(2026, 5, 31)), "training", t) == (False, "expired")
    assert grants.allows(g(), "resale", t) == (False, "use-not-granted")
    assert grants.allows(g(ends=t), "training", t)[0]


def test_tier_allowed():
    assert grants.tier_allowed(g(), "private")
    assert not grants.tier_allowed(g(), "public")


@pytest.mark.parametrize(
    "a,b,ok",
    [
        ("created", "uploading", True),
        ("uploading", "ingested", True),
        ("gated", "held", True),
        ("gated", "clean", True),
        ("clean", "prelabeling", True),
        ("approved", "published", True),
        ("created", "published", False),
        ("clean", "gated", False),
        ("published", "failed", False),
        ("failed", "created", False),
        ("parsing", "failed", True),
        ("held", "no-grant", True),
        ("labeled", "integrity-failed", True),
        ("nope", "created", False),
    ],
)
def test_can_move(a, b, ok):
    assert runstate.can_move(a, b) is ok


def test_every_status_known():
    assert "published" in runstate.STATUSES and len(set(runstate.STATUSES)) == 17
