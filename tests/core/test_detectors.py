from refinery.core.detectors import chain, rules, secrets
from refinery.core.models import Entity


def types(text, mod=rules):
    return [(text[e.start : e.end], e.type) for e in mod.detect(text)]


def test_email_phone_ssn_ip_url():
    t = "Mail bob@acme.io or call (415) 867-5309; SSN 123-45-6789; host 10.1.2.3 see https://x.org/a."
    got = dict(types(t))
    assert got["bob@acme.io"] == "EMAIL"
    assert got["(415) 867-5309"] == "PHONE"
    assert got["123-45-6789"] == "US_SSN"
    assert got["10.1.2.3"] == "IP_ADDRESS"
    assert got["https://x.org/a"] == "URL"


def test_card_needs_luhn():
    assert ("4111 1111 1111 1111", "CREDIT_CARD") in types("pay 4111 1111 1111 1111 now")
    assert not [x for x in types("pay 4111 1111 1111 1112 now") if x[1] == "CREDIT_CARD"]
    assert rules.luhn_ok("4111111111111111") and not rules.luhn_ok("4111111111111112")


def test_ssn_invalid_ranges_rejected():
    assert not types("000-12-3456 and 666-12-3456 and 900-12-3456")


def test_iban_checksum():
    assert ("GB82 WEST 1234 5698 7654 32", "IBAN") in types("IBAN GB82 WEST 1234 5698 7654 32 ok")
    assert not types("IBAN GB00 WEST 1234 5698 7654 32 ok")


def test_account_contextual():
    assert ("98765432", "ACCOUNT_NUMBER") in types("my account number 98765432 is stuck")
    assert ("A-12345", "ACCOUNT_NUMBER") in types("Order #A-12345")
    assert not types("the account number is missing")


def test_no_false_positive_prose():
    assert not types("Please reset my router; it dropped 3 times in 2 days.")


def test_secrets():
    t = (
        "key AKIAIOSFODNN7EXAMPLE and password: hunter22 plus Bearer abcdef0123456789ABCDEF "
        "token=ghp_" + "a" * 36
    )
    got = types(t, secrets)
    vals = [v for v, _ in got]
    assert "AKIAIOSFODNN7EXAMPLE" in vals and "hunter22" in vals
    assert "abcdef0123456789ABCDEF" in vals and "ghp_" + "a" * 36 in vals
    assert all(k == "SECRET" for _, k in got)


def test_pem_and_aws_secret():
    pem = "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----"
    assert types("x " + pem, secrets)[0][0] == pem
    sk = "wJalrXUtnFEMI/K7MDENG/" + "bPxRfiCYEXAMPLEKEY"  # AWS docs example, split for scanners
    assert (sk, "SECRET") in types(f"aws_secret_access_key = {sk}", secrets)


def e(s, t, ty, score=1.0, det="d"):
    return Entity(start=s, end=t, type=ty, score=score, detector=det)


def test_merge_rules():
    out = chain.merge([e(0, 5, "PERSON")], [e(3, 10, "EMAIL")], [e(20, 25, "PHONE")])
    assert [(x.start, x.end) for x in out] == [(3, 10), (20, 25)]  # longer wins
    out = chain.merge([e(0, 10, "URL")], [e(2, 6, "SECRET")])
    assert [x.type for x in out] == ["SECRET"]  # secret beats longer
    out = chain.merge([e(0, 5, "A", 0.5)], [e(0, 5, "B", 0.9)])
    assert out[0].type == "B"
    out = chain.merge([e(5, 8, "X")], [e(0, 2, "Y")])
    assert [x.start for x in out] == [0, 5]
    assert chain.merge() == []


def test_normalize_type():
    assert chain.normalize_type("NAME") == "PERSON"
    assert chain.normalize_type("first_name") == "PERSON"
    assert chain.normalize_type("SSN") == "US_SSN"
    assert chain.normalize_type("credit_debit_number") == "CREDIT_CARD"
    assert chain.normalize_type("street_address") == "ADDRESS"
    assert chain.normalize_type("date_of_birth") == "DATE"
    assert chain.normalize_type("company_name") == "ORGANIZATION"
    assert chain.normalize_type("phone_number") == "PHONE"
    assert chain.normalize_type("whatever") == "OTHER"
