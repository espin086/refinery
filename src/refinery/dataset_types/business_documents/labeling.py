"""Labeling task: broad document family."""

from __future__ import annotations

from refinery.core import excerpts
from refinery.core.models import Record
from refinery.dataset_types import _common
from refinery.dataset_types.business_documents.policy import CATEGORIES

_DESC = "Classify which business area this document belongs to."


def prelabel_prompt(text: str) -> str:
    return _common.prelabel_prompt(_DESC, CATEGORIES, text)


def parse_model_output(text: str) -> tuple[str, float]:
    return _common.parse_model_label(text, CATEGORIES)


def gt_template(categories: tuple[str, ...] = CATEGORIES) -> str:
    return _common.gt_template("Which business area is this document from?", categories)


def excerpt(record: Record) -> str:
    return excerpts.make(record.content["text"])
