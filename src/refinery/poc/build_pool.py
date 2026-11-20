"""Build the PoC support-ticket pool as upload files for two synthetic suppliers.

Needs the `poc` extra (pandas, pyarrow) and the files from `refinery poc download`.
Each line is the raw source row plus `_source` (`nemotron|gretel|bitext`), the key the parse
step uses to pick a parser. A per-supplier canary sentence is appended to the text of every
record so a leak across suppliers can be searched for later.
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from typing import Any

from refinery.core import poc_pool

SEED = "refinery-poc-2026"
TEXT_FIELD = {"nemotron": "text", "gretel": "generated_text", "bitext": "instruction"}
GRETEL_TYPES = ["IT support ticket", "Customer support conversational log"]
AGREEMENT = (
    "Refinery proof-of-concept data agreement (synthetic).\n"
    "The data are public datasets (Nemotron-PII CC-BY-4.0, Gretel synthetic Apache-2.0, Bitext "
    "CDLA-Sharing-1.0). Uses granted: training, external-model. Pooling with the other synthetic "
    "supplier is allowed. No real person's data is included.\n"
)


def canary_for(supplier: str, seed: str = SEED) -> str:
    return f"CANARY-{supplier}-" + hashlib.sha256(f"{seed}:{supplier}".encode()).hexdigest()[:12]


def supplier_for(key: str, seed: str = SEED) -> str:
    return "A" if hashlib.sha256(f"{seed}:split:{key}".encode()).digest()[0] % 2 == 0 else "B"


def _jsonable(row: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for k, v in row.items():
        out[k] = v.item() if hasattr(v, "item") else v
    return out


def spans_ok(raw: Any, text_len: int) -> bool:
    """True when the spans parse and every one lies inside the text."""
    if raw is None:
        return True
    if isinstance(raw, str):
        if not raw.strip():
            return True
        try:
            raw = json.loads(raw)
        except ValueError:
            try:
                raw = ast.literal_eval(raw)
            except (ValueError, SyntaxError):
                return False
    try:
        return all(0 <= int(s["start"]) < int(s["end"]) <= text_len for s in raw)
    except (KeyError, TypeError, ValueError):
        return False


def _load(data_dir: Path) -> tuple[Any, Any, Any]:
    import pandas as pd

    def read(*names: str) -> Any:
        return pd.concat([pd.read_parquet(data_dir / n) for n in names], ignore_index=True)

    return (
        read("nem_train.parquet", "nem_test.parquet"),
        read("gretel_train.parquet", "gretel_test.parquet"),
        pd.read_parquet(data_dir / "bitext.parquet"),
    )


def select(data_dir: Path, seed: str = SEED) -> dict[str, list[tuple[str, dict[str, Any]]]]:
    """(key, row) lists per source, in a stable order."""
    nem, gre, bit = _load(data_dir)
    nem = nem.drop_duplicates("uid")
    tickets = nem[nem.document_type.map(poc_pool.is_support_ticket)]
    complaints = nem[nem.document_type.map(poc_pool.is_customer_complaint)]
    nem_rows = [
        (r["uid"], _jsonable(r))
        for r in (*tickets.to_dict("records"), *complaints.to_dict("records"))
    ]
    g = gre[gre.document_type.isin(GRETEL_TYPES) & (gre.language == "English")]
    g = g.drop_duplicates("generated_text")
    g = g[g.generated_text.str.len() >= 10]
    g = g.drop(columns=[c for c in ("level_0", "index") if c in g.columns])
    gre_rows = [
        (hashlib.sha256(r["generated_text"].encode()).hexdigest(), _jsonable(r))
        for r in g.to_dict("records")
    ]
    bit = bit.copy()
    bit["_key"] = [
        hashlib.sha256((i + "\n" + r).encode()).hexdigest()
        for i, r in zip(bit.instruction, bit.response, strict=True)
    ]
    bit = bit.drop_duplicates("_key")
    chosen = poc_pool.stable_sample(list(bit["_key"]), poc_pool.EXPECTED["bitext_sample"], seed)
    by_key = {r["_key"]: r for r in bit.to_dict("records")}
    bit_rows = [(k, _jsonable({c: v for c, v in by_key[k].items() if c != "_key"})) for k in chosen]
    return {"nemotron": nem_rows, "gretel": gre_rows, "bitext": bit_rows}


def build(data_dir: Path, out_dir: Path, seed: str = SEED) -> dict[str, Any]:
    out = Path(out_dir)
    (out / "upload").mkdir(parents=True, exist_ok=True)
    sel = select(Path(data_dir), seed)
    canaries = {s: canary_for(s, seed) for s in ("A", "B")}
    files = {
        s: (out / "upload" / f"supplier-{s.lower()}.jsonl").open("w", encoding="utf-8")
        for s in ("A", "B")
    }
    counts: dict[str, dict[str, int]] = {s: {} for s in ("A", "B")}
    try:
        for source, rows in sel.items():
            for key, row in rows:
                s = supplier_for(f"{source}:{key}", seed)
                row = dict(row)
                field = TEXT_FIELD[source]
                row[field] = f"{row[field]} {canaries[s]}."
                files[s].write(json.dumps({"_source": source, **row}, ensure_ascii=False) + "\n")
                counts[s][source] = counts[s].get(source, 0) + 1
    finally:
        for f in files.values():
            f.close()
    # 2,000-document Nemotron recall set for supplier A (business-documents type).
    nem, _, _ = _load(Path(data_dir))
    nem = nem.drop_duplicates("uid")
    used = {k for k, _ in sel["nemotron"]}
    pool = [u for u in nem["uid"] if u not in used]
    pick = set(poc_pool.stable_sample(pool, 2000, seed + ":recall"))
    recall = nem[nem["uid"].isin(pick)].sort_values("uid")
    with (out / "upload" / "recall-set.jsonl").open("w", encoding="utf-8") as f:
        for r in recall.to_dict("records"):
            f.write(json.dumps({"_source": "nemotron", **_jsonable(r)}, ensure_ascii=False) + "\n")
    (out / "agreement.txt").write_text(AGREEMENT, encoding="utf-8")
    (out / "canaries.json").write_text(json.dumps(canaries, indent=2), encoding="utf-8")
    # 16 Gretel rows carry a span past the end of the text. Dropping them gives 1,699, not the 1,715
    # the pool plan expects, so they stay: the parser discards an out-of-range span on its own.
    overrun = sum(
        1 for _, r in sel["gretel"] if not spans_ok(r["pii_spans"], len(r["generated_text"]))
    )
    summary = {
        "seed": seed,
        "gretel_rows_with_overrun_spans_kept": overrun,
        "per_source": {s: len(r) for s, r in sel.items()},
        "total": sum(len(r) for r in sel.values()),
        "per_supplier": counts,
        "recall_set": len(recall),
        "canaries": canaries,
    }
    (out / "pool-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
