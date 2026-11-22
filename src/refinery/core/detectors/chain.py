"""Merge detector outputs and normalize entity type names."""

from __future__ import annotations

from typing import Any

from refinery.core.models import Entity

_MAP = {
    # Comprehend PII types
    "NAME": "PERSON",
    "ADDRESS": "ADDRESS",
    "EMAIL": "EMAIL",
    "PHONE": "PHONE",
    "SSN": "US_SSN",
    "CREDIT_DEBIT_NUMBER": "CREDIT_CARD",
    "CREDIT_DEBIT_CVV": "SECRET",
    "CREDIT_DEBIT_EXPIRY": "DATE",
    "BANK_ACCOUNT_NUMBER": "ACCOUNT_NUMBER",
    "BANK_ROUTING": "ACCOUNT_NUMBER",
    "DATE_TIME": "DATE",
    "USERNAME": "USERNAME",
    "PASSWORD": "SECRET",
    "URL": "URL",
    "IP_ADDRESS": "IP_ADDRESS",
    "AGE": "AGE",
    "PIN": "SECRET",
    "AWS_ACCESS_KEY": "SECRET",
    "AWS_SECRET_KEY": "SECRET",
    "DRIVER_ID": "ACCOUNT_NUMBER",
    "PASSPORT_NUMBER": "ACCOUNT_NUMBER",
    "LICENSE_PLATE": "ACCOUNT_NUMBER",
    "VEHICLE_IDENTIFICATION_NUMBER": "ACCOUNT_NUMBER",
    "MAC_ADDRESS": "ACCOUNT_NUMBER",
    "SWIFT_CODE": "ACCOUNT_NUMBER",
    "INTERNATIONAL_BANK_ACCOUNT_NUMBER": "ACCOUNT_NUMBER",
    "IBAN": "ACCOUNT_NUMBER",
    "PERSON": "PERSON",
    "ORGANIZATION": "ORGANIZATION",
    "LOCATION": "ADDRESS",
    "DATE": "DATE",
    "US_SSN": "US_SSN",
    "CREDIT_CARD": "CREDIT_CARD",
    "ACCOUNT_NUMBER": "ACCOUNT_NUMBER",
    "SECRET": "SECRET",
    "SENSITIVE_ATTRIBUTE": "SENSITIVE_ATTRIBUTE",
    "OTHER": "OTHER",
    # Truth labels (Nemotron-PII, Gretel)
    "FIRST_NAME": "PERSON",
    "LAST_NAME": "PERSON",
    "FULL_NAME": "PERSON",
    "PHONE_NUMBER": "PHONE",
    "FAX_NUMBER": "PHONE",
    "STREET_ADDRESS": "ADDRESS",
    "POSTCODE": "ADDRESS",
    "CITY": "ADDRESS",
    "STATE": "ADDRESS",
    "COUNTY": "ADDRESS",
    "COUNTRY": "ADDRESS",
    "COORDINATE": "ADDRESS",
    "DATE_OF_BIRTH": "DATE",
    "TIME": "DATE",
    "CREDIT_CARD_NUMBER": "CREDIT_CARD",
    "CREDIT_DEBIT_CARD": "CREDIT_CARD",
    "COMPANY_NAME": "ORGANIZATION",
    "COMPANY": "ORGANIZATION",
    "USER_NAME": "USERNAME",
    "IPV4": "IP_ADDRESS",
    "IPV6": "IP_ADDRESS",
    "API_KEY": "SECRET",
    "HTTP_COOKIE": "SECRET",
    "CVV": "SECRET",
    "CUSTOMER_ID": "ACCOUNT_NUMBER",
    "EMPLOYEE_ID": "ACCOUNT_NUMBER",
    "MEDICAL_RECORD_NUMBER": "ACCOUNT_NUMBER",
    "HEALTH_PLAN_BENEFICIARY_NUMBER": "ACCOUNT_NUMBER",
    "BANK_ROUTING_NUMBER": "ACCOUNT_NUMBER",
    "SWIFT_BIC": "ACCOUNT_NUMBER",
    "TAX_ID": "ACCOUNT_NUMBER",
    "CERTIFICATE_LICENSE_NUMBER": "ACCOUNT_NUMBER",
    "VEHICLE_IDENTIFIER": "ACCOUNT_NUMBER",
    "DEVICE_IDENTIFIER": "ACCOUNT_NUMBER",
    "UNIQUE_ID": "ACCOUNT_NUMBER",
    "BIOMETRIC_IDENTIFIER": "ACCOUNT_NUMBER",
    "IBAN_CODE": "ACCOUNT_NUMBER",
    "RACE_ETHNICITY": "SENSITIVE_ATTRIBUTE",
    "RELIGIOUS_BELIEF": "SENSITIVE_ATTRIBUTE",
    "POLITICAL_VIEW": "SENSITIVE_ATTRIBUTE",
    "SEXUALITY": "SENSITIVE_ATTRIBUTE",
}


def normalize_type(t: str) -> str:
    """Map any detector or truth label to one canonical type; unknown labels become OTHER."""
    key = (t or "").strip().upper().replace(" ", "_").replace("-", "_")
    return _MAP.get(key, "OTHER")


def _rank(e: Entity) -> tuple[Any, ...]:
    return (e.type == "SECRET", e.end - e.start, e.score)


def merge(*entity_lists: list[Entity]) -> list[Entity]:
    """Combine lists into sorted, non-overlapping entities.

    On overlap keep SECRET first, then the longer span, then the higher score.
    """
    allents = [e for lst in entity_lists for e in lst if e.end > e.start]
    chosen: list[Entity] = []
    for e in sorted(allents, key=_rank, reverse=True):
        if all(e.end <= c.start or e.start >= c.end for c in chosen):
            chosen.append(e)
    return sorted(chosen, key=lambda e: (e.start, e.end))
