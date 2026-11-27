"""Score a Claude model zero-shot on Banking77 test through the local Claude Code CLI.

Interim method until Bedrock grants Claude access in the `poc` account: each record is one
`claude -p` call with settings, hooks, MCP servers, tools and slash commands disabled, so the model
sees only a one-line system prompt and the same label-list prompt base Gemma gets. Usage is billed to
the local Claude subscription; the per-call `total_cost_usd` the CLI reports is recorded as the API
list-price equivalent.

Usage: eval_claude_cli.py <model> [limit|all] [workers]
"""

import json
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score

D = Path.home() / "refinery-trial-logs/bakeoff"
model = sys.argv[1]
limit = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] != "all" else None
workers = int(sys.argv[3]) if len(sys.argv) > 3 else 6
names = json.load(open(D / "data/b77-labels.json"))
te = pd.read_parquet(D / "data/b77-test.parquet")
if limit:
    te = te.sample(limit, random_state=7).reset_index(drop=True)

# Identical to eval_gemma.py's base (zero-shot) prompt.
P = (
    "Classify this banking customer message into exactly one of these intent labels. Reply with the label only, "
    "copied exactly.\nLabels: " + ", ".join(names) + "\nMessage: {t}\nLabel:"
)
CMD = [
    "claude",
    "-p",
    "--model",
    model,
    "--output-format",
    "json",
    "--setting-sources",
    "",
    "--strict-mcp-config",
    "--tools",
    "",
    "--disable-slash-commands",
    "--no-session-persistence",
    "--system-prompt",
    "You are a text classifier. Answer with the label only.",
]


def norm(s):
    return s.strip().split("\n")[0].strip().strip("`'\". ").lower().replace(" ", "_")


CACHE = (
    D / f"runs/claude-{re.sub(r'[^a-z0-9]+', '-', model.lower()).strip('-')}-zeroshot-cache.jsonl"
)
done = {}
if CACHE.exists():
    for line in CACHE.read_text().splitlines():
        rec = json.loads(line)
        done[rec["text"]] = rec["res"]
_lock = threading.Lock()


def score(t):
    if t in done:
        return done[t]
    res = _score(t)
    if "error" not in res:
        with _lock, open(CACHE, "a") as f:
            f.write(json.dumps({"text": t, "res": res}) + "\n")
    return res


def _score(t):
    r = None
    for attempt in range(4):
        try:
            r = subprocess.run(
                CMD, input=P.format(t=t), capture_output=True, text=True, cwd="/tmp", timeout=180
            )
        except subprocess.TimeoutExpired:
            time.sleep(5 * (attempt + 1))
            continue
        try:
            j = json.loads(r.stdout)
            if not j.get("is_error"):
                u = j.get("usage", {})
                return dict(
                    raw=j.get("result", ""),
                    cost=j.get("total_cost_usd", 0.0),
                    inp=u.get("input_tokens", 0)
                    + u.get("cache_creation_input_tokens", 0)
                    + u.get("cache_read_input_tokens", 0),
                    out=u.get("output_tokens", 0),
                    think=u.get("output_tokens_details", {}).get("thinking_tokens", 0),
                    served=list(j.get("modelUsage", {}).keys()),
                )
        except json.JSONDecodeError:
            pass
        time.sleep(5 * (attempt + 1))
    return dict(
        raw="",
        cost=0.0,
        inp=0,
        out=0,
        think=0,
        served=[],
        error=((r.stderr or r.stdout)[-300:] if r else "timeout"),
    )


t0 = time.time()
results = [None] * len(te)
with ThreadPoolExecutor(workers) as ex:
    for i, res in enumerate(ex.map(score, te.text)):
        results[i] = res
        if (i + 1) % 200 == 0:
            print(i + 1, round(time.time() - t0), "s", flush=True)
s = time.time() - t0

preds = []
for res in results:
    p = norm(res["raw"])
    preds.append(p if p in names else next((n for n in names if n in p), p))
y = [names[l] for l in te.label]
tag = re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")
pd.DataFrame(
    {"text": te.text, "label": y, "pred": preds, "raw": [r["raw"] for r in results]}
).to_parquet(D / f"runs/claude-{tag}-zeroshot-preds{'-n' + str(limit) if limit else ''}.parquet")
out = dict(
    method=f"claude-{tag}-zeroshot",
    via="local Claude Code CLI (claude -p); interim until Bedrock access to Claude in the poc account",
    served_models=sorted({m for r in results for m in r["served"]}),
    accuracy=float(np.mean([a == b for a, b in zip(preds, y)])),
    macro_f1=float(f1_score(y, preds, average="macro", labels=names)),
    invalid=sum(p not in names for p in preds),
    errors=sum("error" in r for r in results),
    test_records=len(te),
    infer_seconds=round(s),
    input_tokens=sum(r["inp"] for r in results),
    output_tokens=sum(r["out"] for r in results),
    thinking_tokens=sum(r["think"] for r in results),
    list_price_equivalent_usd=round(sum(r["cost"] for r in results), 4),
)
json.dump(
    out, open(D / f"runs/{out['method']}{'-n' + str(limit) if limit else ''}.json", "w"), indent=1
)
print(json.dumps(out))
