"""Opaque, sortable identifiers. The caller supplies time and randomness, so this stays pure."""

from __future__ import annotations

import re

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32
PREFIXES = frozenset({"sup", "run", "grt", "job", "shr", "trn", "int", "evt", "buy"})


def _b32(value: int, length: int) -> str:
    out = []
    for _ in range(length):
        out.append(_ALPHABET[value & 31])
        value >>= 5
    return "".join(reversed(out))


def new_id(prefix: str, entropy: bytes, millis: int) -> str:
    """`<prefix>_<26 chars>`: 10 chars of millisecond time, then 16 chars of entropy."""
    if prefix not in PREFIXES:
        raise ValueError(f"unknown id prefix {prefix!r}")
    if len(entropy) < 10:
        raise ValueError("entropy must be at least 10 bytes")
    if not 0 <= millis < 2**48:
        raise ValueError("millis out of range")
    return f"{prefix}_{_b32(millis, 10)}{_b32(int.from_bytes(entropy[:10], 'big'), 16)}"


def is_valid(value: str, prefix: str) -> bool:
    return bool(re.fullmatch(rf"{re.escape(prefix)}_[0-9A-HJKMNP-TV-Z]{{26}}", value or ""))
