"""De-identification policy and categories for business documents."""

from __future__ import annotations

from refinery.dataset_types.registry import DeidPolicy

TASK = "document-type"
CATEGORIES = (
    "finance",
    "insurance",
    "health",
    "human-resources",
    "technology",
    "government",
    "marketing",
    "travel",
    "education",
    "other",
)
POLICY = DeidPolicy(
    mode="surrogate",
    replace_types=frozenset(
        {
            "PERSON",
            "EMAIL",
            "PHONE",
            "ADDRESS",
            "ORGANIZATION",
            "US_SSN",
            "CREDIT_CARD",
            "ACCOUNT_NUMBER",
            "DATE",
            "URL",
            "IP_ADDRESS",
            "USERNAME",
            "AGE",
            "SENSITIVE_ATTRIBUTE",
        }
    ),
    drop_types=frozenset({"SECRET"}),
    name="business-documents-v1",
)
