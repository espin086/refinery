"""De-identification policy and categories for support tickets."""

from __future__ import annotations

from refinery.dataset_types.registry import DeidPolicy

TASK = "issue-category"
CATEGORIES = (
    "account",
    "cancel",
    "contact",
    "delivery",
    "feedback",
    "invoice",
    "order",
    "payment",
    "refund",
    "shipping",
    "subscription",
    "technical",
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
    name="support-tickets-v1",
)
