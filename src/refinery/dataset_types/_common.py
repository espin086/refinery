"""Helpers shared by the built-in dataset types."""

from __future__ import annotations

import ast
import html
import json
import re
from typing import Any

from refinery.core.models import Span
from refinery.dataset_types.registry import PII_OPTION

_JSON_OBJ = re.compile(r"\{[^{}]*\}", re.DOTALL)


def parse_model_label(
    text: str, categories: tuple[str, ...], fallback: str = "other"
) -> tuple[str, float]:
    """Pull `{"label", "confidence"}` out of model text. Falls back to (`other`, 0.0)."""
    for m in _JSON_OBJ.finditer(text or ""):
        try:
            obj = json.loads(m.group())
        except ValueError:
            continue
        if not isinstance(obj, dict) or "label" not in obj:
            continue
        label = str(obj["label"]).strip().lower()
        if label not in categories:
            continue
        try:
            conf = float(obj.get("confidence", 0.0))
        except (TypeError, ValueError):
            conf = 0.0
        return label, min(1.0, max(0.0, conf))
    return fallback, 0.0


def prelabel_prompt(task_desc: str, categories: tuple[str, ...], text: str) -> str:
    return (
        f"{task_desc}\n"
        f"Allowed labels: {', '.join(categories)}.\n"
        'Answer with JSON only: {"label": "<one allowed label>", "confidence": <0 to 1>}.\n'
        'Use "other" when none fits.\n\n'
        f"Text:\n{text}"
    )


def gt_template(header: str, categories: tuple[str, ...]) -> str:
    options = [*categories, PII_OPTION]
    cats = html.escape(json.dumps(options), quote=True)
    return (
        '<script src="https://assets.crowd.aws/crowd-html-elements.js"></script>\n'
        "<crowd-form>\n"
        f'  <crowd-classifier name="category" categories="{cats}" header="{html.escape(header)}">\n'
        "    <classification-target>{{ task.input.taskObject }}</classification-target>\n"
        '    <full-instructions header="Instructions">Pick the one category that best fits the '
        f"text. If the text still shows a real person's details, pick &quot;{PII_OPTION}&quot;."
        "</full-instructions>\n"
        "    <short-instructions>Choose one category for the text.</short-instructions>\n"
        "  </crowd-classifier>\n"
        "</crowd-form>\n"
    )


def parse_spans(raw: Any, text_len: int) -> list[Span]:
    if isinstance(raw, str):
        raw = raw.strip()
        if not raw:
            return []
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = ast.literal_eval(raw)
    out = []
    for s in raw or []:
        a, b = int(s["start"]), int(s["end"])
        if 0 <= a < b <= text_len:
            out.append(Span(start=a, end=b, label=str(s["label"])))
    return out
