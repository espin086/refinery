"""Labeling task: categorize the customer's issue."""

from __future__ import annotations

from refinery.core import excerpts
from refinery.core.models import Record
from refinery.dataset_types import _common
from refinery.dataset_types.support_tickets.policy import CATEGORIES

_DESC = "Classify the customer's main issue in this support text."


def prelabel_prompt(text: str) -> str:
    return _common.prelabel_prompt(_DESC, CATEGORIES, text)


def parse_model_output(text: str) -> tuple[str, float]:
    return _common.parse_model_label(text, CATEGORIES)


def gt_template(categories: tuple[str, ...] = CATEGORIES) -> str:
    return _common.gt_template("What is the customer's main issue?", categories)


def excerpt(record: Record) -> str:
    customer = [m["text"] for m in record.content["messages"] if m["role"] == "customer"]
    return excerpts.make(customer[0] if customer else record.content["messages"][0]["text"])
