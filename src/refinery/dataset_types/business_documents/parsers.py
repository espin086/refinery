"""Source parsers for business documents (Nemotron-PII rows and generic uploads)."""

from __future__ import annotations

import hashlib
from typing import Any

from refinery.core.models import Record, Span
from refinery.dataset_types._common import parse_spans
from refinery.dataset_types.registry import ParseContext

DATASET = "business-documents"


def _record(ctx: ParseContext, ref: str, content: dict[str, Any]) -> Record:
    return Record(
        record_id=ctx.record_id,
        dataset_type=DATASET,
        supplier_id=ctx.supplier_id,
        run_id=ctx.run_id,
        source=ctx.source,
        source_ref=ref,
        content=content,
        rights=ctx.rights,
    )


def parse_nemotron(row: dict[str, Any], ctx: ParseContext) -> tuple[Record, list[Span]]:
    text = str(row["text"])
    content = {
        "text": text,
        "document_type": row.get("document_type"),
        "domain": row.get("domain"),
    }
    return _record(ctx, f"nemotron:{row['uid']}", content), parse_spans(row.get("spans"), len(text))


def parse_upload(row: dict[str, Any], ctx: ParseContext) -> tuple[Record, list[Span]]:
    text = str(row.get("text", ""))
    ref = (
        f"upload:{row['id']}"
        if row.get("id")
        else ("upload:" + hashlib.sha256(text.encode()).hexdigest()[:16])
    )
    return _record(ctx, ref, {"text": text}), []


PARSERS = {"nemotron": parse_nemotron, "upload": parse_upload}


def get_texts(record: Record) -> list[str]:
    return [record.content["text"]]


def set_texts(record: Record, texts: list[str]) -> Record:
    if len(texts) != 1:
        raise ValueError("business documents hold exactly one text")
    return record.model_copy(update={"content": {**record.content, "text": texts[0]}})
