"""Score Gemma (base zero-shot with the label list, or tuned with an adapter) on Banking77 test."""

import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from mlx_lm import generate, load

D = Path.home() / "refinery-trial-logs/bakeoff"
mode, limit = (
    sys.argv[1],
    (int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2] != "all" else None),
)
adapter = sys.argv[3] if len(sys.argv) > 3 else None
names = json.load(open(D / "data/b77-labels.json"))
te = pd.read_parquet(D / "data/b77-test.parquet")
if limit:
    te = te.sample(limit, random_state=7).reset_index(drop=True)
model, tok = load(str(D / "models/gemma-4-E4B-it-4bit"), adapter_path=adapter)
if mode == "tuned":
    P = "Classify this banking customer message into one intent label.\nMessage: {t}\nLabel:"
else:
    P = (
        "Classify this banking customer message into exactly one of these intent labels. Reply with the label only, "
        "copied exactly.\nLabels: " + ", ".join(names) + "\nMessage: {t}\nLabel:"
    )


def norm(s):
    s = (
        re.sub(r"<[^>]+>", " ", s)
        .strip()
        .split("\n")[0]
        .strip()
        .strip("`'\". ")
        .lower()
        .replace(" ", "_")
    )
    return s


preds = []
t0 = time.time()
for i, t in enumerate(te.text):
    prompt = tok.apply_chat_template(
        [{"role": "user", "content": P.format(t=t)}],
        add_generation_prompt=True,
        tokenize=False,
        enable_thinking=False,
    )
    out = generate(model, tok, prompt=prompt, max_tokens=24, verbose=False)
    p = norm(out)
    preds.append(p if p in names else (next((n for n in names if n in p), p)))
    if i < 2:
        print("sample:", repr(t[:60]), "->", repr(out[:80]), flush=True)
    if (i + 1) % 200 == 0:
        print(i + 1, round(time.time() - t0), "s", flush=True)
s = time.time() - t0
y = [names[l] for l in te.label]
from sklearn.metrics import f1_score

out = dict(
    method=f"gemma-4-e4b-{mode}",
    accuracy=float(np.mean([a == b for a, b in zip(preds, y)])),
    macro_f1=float(f1_score(y, preds, average="macro", labels=names)),
    invalid=sum(p not in names for p in preds),
    test_records=len(te),
    infer_seconds=round(s),
    records_per_second=round(len(te) / s, 2),
    adapter=adapter,
)
json.dump(
    out, open(D / f"runs/{out['method']}{'-n' + str(limit) if limit else ''}.json", "w"), indent=1
)
print(json.dumps(out))
