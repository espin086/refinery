"""Source parsers: raw rows to canonical records with ground-truth spans."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from refinery.core.models import Record, Span
from refinery.dataset_types._common import parse_spans
from refinery.dataset_types.registry import ParseContext

DATASET = "support-tickets"


def _record(
    ctx: ParseContext,
    source_ref: str,
    content: dict[str, Any],
    labels: dict[str, Any] | None = None,
) -> Record:
    return Record(
        record_id=ctx.record_id,
        dataset_type=DATASET,
        supplier_id=ctx.supplier_id,
        run_id=ctx.run_id,
        source=ctx.source,
        source_ref=source_ref,
        content=content,
        labels=labels,
        rights=ctx.rights,
    )


def parse_nemotron(row: dict[str, Any], ctx: ParseContext) -> tuple[Record, list[Span]]:
    text = str(row["text"])
    content = {
        "messages": [{"role": "customer", "text": text}],
        "document_type": row.get("document_type"),
        "domain": row.get("domain"),
    }
    rec = _record(ctx, f"nemotron:{row['uid']}", content)
    return rec, parse_spans(row.get("spans"), len(text))


def parse_gretel(row: dict[str, Any], ctx: ParseContext) -> tuple[Record, list[Span]]:
    text = str(row["generated_text"])
    content = {
        "messages": [{"role": "customer", "text": text}],
        "document_type": row.get("document_type"),
        "domain": row.get("domain"),
    }
    ref = "gretel:" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    return _record(ctx, ref, content), parse_spans(row.get("pii_spans"), len(text))


def parse_bitext(row: dict[str, Any], ctx: ParseContext) -> tuple[Record, list[Span]]:
    instruction, response = str(row["instruction"]), str(row["response"])
    content = {
        "messages": [
            {"role": "customer", "text": instruction},
            {"role": "agent", "text": response},
        ],
        "intent": row.get("intent"),
    }
    ref = "bitext:" + hashlib.sha256((instruction + "\n" + response).encode()).hexdigest()[:16]
    labels = {"truth": {"issue-category": str(row.get("category", "")).lower()}}
    return _record(ctx, ref, content, labels), []


_ROLES = {"user": "customer", "customer": "customer", "assistant": "agent", "agent": "agent"}


def parse_upload(row: dict[str, Any], ctx: ParseContext) -> tuple[Record, list[Span]]:
    if row.get("messages"):
        msgs = [
            {
                "role": _ROLES.get(str(m.get("role", "customer")).lower(), "customer"),
                "text": str(m.get("text", m.get("content", ""))),
            }
            for m in row["messages"]
        ]
    else:
        msgs = [{"role": "customer", "text": str(row.get("text", ""))}]
    content: dict[str, Any] = {"messages": msgs}
    if row.get("subject"):
        content["subject"] = str(row["subject"])
    digest = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()[:16]
    ref = f"upload:{row['id']}" if row.get("id") else f"upload:{digest}"
    return _record(ctx, ref, content), []


PARSERS = {
    "nemotron": parse_nemotron,
    "gretel": parse_gretel,
    "bitext": parse_bitext,
    "upload": parse_upload,
}


def get_texts(record: Record) -> list[str]:
    """Free text fields in a stable order: subject (if any), then every message."""
    texts = [m["text"] for m in record.content["messages"]]
    if record.content.get("subject"):
        texts.insert(0, record.content["subject"])
    return texts


def set_texts(record: Record, texts: list[str]) -> Record:
    has_subject = bool(record.content.get("subject"))
    msgs = record.content["messages"]
    if len(texts) != len(msgs) + int(has_subject):
        raise ValueError("text count does not match the record")
    content = dict(record.content)
    if has_subject:
        content["subject"], texts = texts[0], texts[1:]
    content["messages"] = [{**m, "text": t} for m, t in zip(msgs, texts, strict=True)]
    return record.model_copy(update={"content": content})
