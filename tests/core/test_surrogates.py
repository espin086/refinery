import re

from refinery.core import surrogates as s
from refinery.core.detectors import rules
from refinery.core.models import Entity

K1, K2 = b"k" * 32, b"j" * 32


def test_deterministic_and_secret_dependent():
    a = s.surrogate("PERSON", "Brian Smith", K1)
    assert a == s.surrogate("PERSON", "Brian Smith", K1)
    assert a == s.surrogate("first_name", "Brian Smith", K1)
    assert a != s.surrogate("PERSON", "Brian Smith", K2)
    assert s.surrogate("EMAIL", "a@b.com", K1) != s.surrogate("EMAIL", "c@d.com", K1)


def test_reserved_ranges():
    assert re.fullmatch(
        r"[a-z]+\.[a-z]+\d\d@example\.(com|net|org)", s.surrogate("EMAIL", "x@y.z", K1)
    )
    assert re.fullmatch(r"\d{3}-555-01\d\d", s.surrogate("PHONE", "415-867-5309", K1))
    assert re.fullmatch(r"9\d\d-\d\d-\d{4}", s.surrogate("US_SSN", "123-45-6789", K1))
    assert re.fullmatch(r"192\.0\.2\.\d+", s.surrogate("IP_ADDRESS", "8.8.8.8", K1))
    assert s.surrogate("URL", "https://real.com/x", K1).startswith("https://example.com/")
    assert s.surrogate("SECRET", "hunter2", K1) == "[REDACTED]"


def test_card_valid_luhn_test_range_keeps_format():
    out = s.surrogate("CREDIT_CARD", "4111 1111 1111 1111", K1)
    assert out.startswith("4000 0000 0000") and rules.luhn_ok(out)
    assert "-" in s.surrogate("CREDIT_CARD", "4111-1111-1111-1111", K1)


def test_person_case_shape():
    assert s.surrogate("PERSON", "BRIAN", K1).isupper()
    assert s.surrogate("PERSON", "brian", K1).islower()
    assert len(s.surrogate("PERSON", "Brian Smith", K1).split()) == 2


def test_dates_shift_keep_format():
    a = s.surrogate("DATE", "2024-03-15", K1)
    assert re.fullmatch(r"\d{4}-\d\d-\d\d", a) and a != "2024-03-15"
    assert re.fullmatch(r"\d\d/\d\d/\d{4}", s.surrogate("DATE", "03/15/2024", K1))
    assert re.fullmatch(r"[A-Z][a-z]+ \d+, \d{4}", s.surrogate("DATE", "March 15, 2024", K1))
    assert s.surrogate("DATE", "next Tuesday", K1) == "[DATE]"
    # consistent shift keeps intervals
    from datetime import date

    d1 = date.fromisoformat(s.surrogate("DATE", "2024-03-15", K1))
    d2 = date.fromisoformat(s.surrogate("DATE", "2024-03-25", K1))
    assert (d2 - d1).days == 10


def test_account_number_shape():
    out = s.surrogate("ACCOUNT_NUMBER", "AB-12345", K1)
    assert re.fullmatch(r"[A-Z]{2}-\d{5}", out)


def test_apply_surrogate_and_amounts_untouched():
    text = "Hi Bob, charge $1,250.00 to bob@acme.io today."
    ents = [
        Entity(start=3, end=6, type="PERSON", detector="t"),
        Entity(start=29, end=40, type="EMAIL", detector="t"),
    ]
    new, counts = s.apply(text, ents, K1)
    assert "$1,250.00" in new and "bob@acme.io" not in new and "Bob" not in new
    assert counts == {"PERSON": 1, "EMAIL": 1}
    assert s.apply(text, ents, K1)[0] == new


def test_apply_placeholder_mode():
    text = "mail bob@acme.io"
    ents = [Entity(start=5, end=16, type="EMAIL", detector="t")]
    new, counts = s.apply(text, ents, K1, mode="placeholder")
    assert re.fullmatch(r"mail <EMAIL_[0-9a-f]{4}>", new) and counts == {"EMAIL": 1}
    assert s.apply(text, ents, K2, mode="placeholder")[0] != new


def test_apply_skips_overlaps_and_bad_mode():
    ents = [
        Entity(start=0, end=4, type="PERSON", detector="t"),
        Entity(start=2, end=6, type="EMAIL", detector="t"),
    ]
    _, counts = s.apply("abcdefgh", ents, K1)
    assert counts == {"PERSON": 1}
    import pytest

    with pytest.raises(ValueError):
        s.apply("x", [], K1, mode="bogus")
