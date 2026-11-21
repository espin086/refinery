"""Keyed, deterministic replacement of detected identifiers.

The same (secret, type, original) always gives the same surrogate; a different secret gives a
different one. Surrogates use reserved or test ranges so they cannot be real data.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from datetime import date, timedelta

from refinery.core.detectors.chain import normalize_type
from refinery.core.models import Entity

_FIRST = [
    "Alex",
    "Jordan",
    "Taylor",
    "Morgan",
    "Casey",
    "Riley",
    "Avery",
    "Quinn",
    "Harper",
    "Rowan",
    "Emerson",
    "Dakota",
    "Reese",
    "Skyler",
    "Parker",
    "Sage",
    "Finley",
    "Hayden",
    "Logan",
    "Peyton",
    "Cameron",
    "Devon",
    "Elliot",
    "Blake",
    "Kendall",
    "Marlow",
    "Sasha",
    "Noel",
    "Robin",
    "Shawn",
    "Lee",
    "Jamie",
    "Drew",
    "Ellis",
    "Jules",
    "Kai",
    "Lane",
    "Mika",
    "Nico",
    "Oakley",
    "Pat",
    "Remy",
    "Sloan",
    "Tatum",
    "Wren",
    "Zion",
    "Arden",
    "Bryn",
    "Corin",
]
_LAST = [
    "Ashford",
    "Bellamy",
    "Carver",
    "Dunmore",
    "Eastwood",
    "Fairbanks",
    "Garrity",
    "Hartwell",
    "Ingram",
    "Jessup",
    "Kingsley",
    "Lockhart",
    "Mercer",
    "Norwood",
    "Overton",
    "Pemberton",
    "Quillen",
    "Radford",
    "Sutton",
    "Thornton",
    "Underhill",
    "Vance",
    "Whitlock",
    "Yardley",
    "Zimmer",
    "Abbott",
    "Brandt",
    "Calloway",
    "Draper",
    "Ellery",
    "Fletcher",
    "Gaines",
    "Holloway",
    "Irwin",
    "Jarrett",
    "Kemper",
    "Langley",
    "Maddox",
    "Newell",
    "Orton",
    "Prescott",
    "Rowland",
    "Sterling",
    "Tilden",
    "Voss",
    "Winslow",
    "Yates",
    "Alden",
    "Birch",
]
_STREET = [
    "Maple",
    "Cedar",
    "Oak",
    "Pine",
    "Elm",
    "Willow",
    "Birch",
    "Aspen",
    "Sycamore",
    "Juniper",
    "Laurel",
    "Hickory",
    "Magnolia",
    "Chestnut",
    "Walnut",
    "Spruce",
    "Alder",
    "Poplar",
    "Hawthorn",
    "Linden",
    "Sunset",
    "Lakeview",
    "Ridge",
    "Meadow",
    "Hillcrest",
    "Brookside",
    "Fairview",
    "Highland",
    "Parkview",
    "River",
    "Summit",
]
_SUFFIX = ("St", "Ave", "Blvd", "Rd", "Ln", "Dr", "Ct", "Way")
_ORG_A = [
    "Northwind",
    "Contoso",
    "Fabrikam",
    "Tailspin",
    "Litware",
    "Adatum",
    "Proseware",
    "Lucerne",
    "Wingtip",
    "Alpine",
    "Bluebird",
    "Cobalt",
    "Evergreen",
    "Granite",
    "Harbor",
    "Ironwood",
    "Keystone",
    "Lighthouse",
    "Meridian",
    "Pinnacle",
]
_ORG_B = ("Traders", "Systems", "Partners", "Holdings", "Labs", "Group", "Works", "Industries")
_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]

_DEFAULT_SHIFT_TYPE = "DATE-SHIFT"


def _h(secret: bytes, *parts: str) -> bytes:
    return hmac.new(secret, "\x1f".join(parts).encode("utf-8"), hashlib.sha256).digest()


def _norm(entity_type: str, original: str) -> str:
    s = " ".join(original.split()).lower()
    if entity_type in {"PHONE", "US_SSN", "CREDIT_CARD", "ACCOUNT_NUMBER"}:
        return re.sub(r"[^a-z0-9]", "", s)
    return s


def _int(d: bytes, mod: int, offset: int = 0) -> int:
    return int.from_bytes(d[offset : offset + 4], "big") % mod


def _shape(src: str, out: str) -> str:
    if src.isupper() and len(src) > 1:
        return out.upper()
    if src.islower():
        return out.lower()
    return out


def _person(original: str, secret: bytes) -> str:
    tokens = original.split()
    res = []
    for i, tok in enumerate(tokens):
        role = "L" if len(tokens) > 1 and i == len(tokens) - 1 else "F"
        d = _h(secret, "PERSON", role, tok.lower().strip(".,"))
        pool = _LAST if role == "L" else _FIRST
        res.append(_shape(tok, pool[_int(d, len(pool))]))
    return " ".join(res) or _FIRST[0]


def _luhn_digit(body: str) -> str:
    total = 0
    for i, c in enumerate(reversed(body)):
        n = int(c)
        if i % 2 == 0:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return str((10 - total % 10) % 10)


def _card(d: bytes, original: str) -> str:
    body = "400000000000" + f"{int.from_bytes(d[:4], 'big') % 1000:03d}"
    digits = body + _luhn_digit(body)
    if re.search(r"\d{4}-\d{4}", original):
        sep = "-"
    elif " " in original.strip():
        sep = " "
    else:
        sep = ""
    return sep.join(digits[i : i + 4] for i in range(0, 16, 4))


def _alnum(d: bytes, original: str) -> str:
    out = []
    stream = hashlib.sha256(d).digest() + hashlib.sha256(d + b"1").digest()
    for k, c in enumerate(original):
        b = stream[k % len(stream)]
        if c.isdigit():
            out.append(str(b % 10))
        elif c.isalpha():
            ch = chr(ord("a") + b % 26)
            out.append(ch.upper() if c.isupper() else ch)
        else:
            out.append(c)
    return "".join(out)


_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_US = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_MDY = re.compile(r"^([A-Za-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})$")
_DMY = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)? ([A-Za-z]{3,9})\.?,? (\d{4})$")


def _month_index(name: str) -> int | None:
    n = name.lower()
    for i, m in enumerate(_MONTHS):
        if m.lower() == n or (len(n) >= 3 and m.lower().startswith(n[:3]) and len(n) <= 4):
            return i + 1
    return None


def _shift_date(original: str, days: int) -> str | None:
    s = original.strip()
    try:
        if m := _ISO.match(s):
            d = date(int(m[1]), int(m[2]), int(m[3])) + timedelta(days=days)
            return d.isoformat()
        if m := _US.match(s):
            d = date(int(m[3]), int(m[1]), int(m[2])) + timedelta(days=days)
            return (
                f"{d.month:02d}/{d.day:02d}/{d.year}"
                if len(m[1]) == 2
                else (f"{d.month}/{d.day}/{d.year}")
            )
        if m := _MDY.match(s):
            mi = _month_index(m[1])
            if mi:
                d = date(int(m[3]), mi, int(m[2])) + timedelta(days=days)
                name = _MONTHS[d.month - 1]
                name = name if len(m[1]) > 3 else name[:3]
                return f"{name} {d.day}, {d.year}"
        if m := _DMY.match(s):
            mi = _month_index(m[2])
            if mi:
                d = date(int(m[3]), mi, int(m[1])) + timedelta(days=days)
                name = _MONTHS[d.month - 1]
                name = name if len(m[2]) > 3 else name[:3]
                return f"{d.day} {name} {d.year}"
    except ValueError:
        return None
    return None


def surrogate(entity_type: str, original: str, secret: bytes) -> str:
    """Deterministic realistic replacement for one entity."""
    t = normalize_type(entity_type)
    d = _h(secret, t, _norm(t, original))
    hx = d.hex()
    if t == "SECRET":
        return "[REDACTED]"
    if t == "PERSON":
        return _person(original, secret)
    if t == "EMAIL":
        first = _FIRST[_int(d, len(_FIRST))].lower()
        last = _LAST[_int(d, len(_LAST), 4)].lower()
        dom = ("example.com", "example.net", "example.org")[_int(d, 3, 8)]
        return f"{first}.{last}{_int(d, 100, 12):02d}@{dom}"
    if t == "PHONE":
        area = 200 + _int(d, 800)
        if area == 555:
            area = 556
        return f"{area}-555-01{_int(d, 100, 4):02d}"
    if t == "US_SSN":
        return f"9{_int(d, 100):02d}-{1 + _int(d, 99, 4):02d}-{1 + _int(d, 9999, 8):04d}"
    if t == "CREDIT_CARD":
        return _card(d, original)
    if t == "IP_ADDRESS":
        return f"192.0.2.{1 + _int(d, 254)}"
    if t == "URL":
        return f"https://example.com/{hx[:8]}"
    if t == "ADDRESS":
        return (
            f"{100 + _int(d, 9900)} {_STREET[_int(d, len(_STREET), 4)]} "
            f"{_SUFFIX[_int(d, len(_SUFFIX), 8)]}"
        )
    if t == "ORGANIZATION":
        return f"{_ORG_A[_int(d, len(_ORG_A))]} {_ORG_B[_int(d, len(_ORG_B), 4)]}"
    if t == "USERNAME":
        return f"user{hx[:6]}"
    if t == "ACCOUNT_NUMBER":
        return _alnum(d, original)
    if t == "AGE":
        m = re.search(r"\d+", original)
        if not m:
            return "[AGE]"
        return original.replace(m[0], str(max(1, int(m[0]) + _int(d, 7) - 3)), 1)
    if t == "DATE":
        days = 1 + _int(_h(secret, _DEFAULT_SHIFT_TYPE), 365)
        return _shift_date(original, days) or "[DATE]"
    return f"[{t}]"


def apply(
    text: str, entities: list[Entity], secret: bytes, mode: str = "surrogate"
) -> tuple[str, dict[str, int]]:
    """Replace entities in `text`. Returns the new text and counts by canonical type."""
    if mode not in {"surrogate", "placeholder"}:
        raise ValueError(f"unknown mode {mode!r}")
    counts: dict[str, int] = {}
    out: list[str] = []
    pos = 0
    for e in sorted(entities, key=lambda x: (x.start, x.end)):
        if e.start < pos or e.end > len(text) or e.end <= e.start:
            continue
        original = text[e.start : e.end]
        t = normalize_type(e.type)
        if mode == "surrogate":
            rep = surrogate(t, original, secret)
        else:
            tag = _h(secret, t, _norm(t, original)).hex()[:4]
            rep = f"<{t}_{tag}>"
        out.append(text[pos : e.start])
        out.append(rep)
        pos = e.end
        counts[t] = counts.get(t, 0) + 1
    out.append(text[pos:])
    return "".join(out), counts
