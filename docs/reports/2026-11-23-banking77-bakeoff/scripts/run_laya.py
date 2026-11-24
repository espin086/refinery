"""Laya (open JEV-style decision model): zero-shot and after learning from Banking77 train labels."""

import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from laya import Learner

torch.set_num_threads(
    int(os.environ.get("LAYA_THREADS", "1"))
)  # laya's hint: 1 thread is fastest on Qwen3.5 readers
D = Path.home() / "refinery-trial-logs/bakeoff"
mode = sys.argv[1]
limit = int(sys.argv[2]) if len(sys.argv) > 2 else None
model = sys.argv[3] if len(sys.argv) > 3 else None
names = json.load(open(D / "data/b77-labels.json"))
tr = pd.read_parquet(D / "data/b77-train.parquet")
te = pd.read_parquet(D / "data/b77-test.parquet")
if limit:
    te = te.sample(limit, random_state=7).reset_index(drop=True)
q = {
    "intent": {
        "type": "choice",
        "instructions": "Which banking customer-support request does this message make?",
        "criteria": {n: n.replace("_", " ") for n in names},
    }
}
ex = None
if mode == "learned":
    n_tr = int(os.environ.get("LAYA_TRAIN_ROWS", "0"))
    if n_tr:
        tr = tr.sample(n_tr, random_state=7)
    ex = [(t, {"intent": names[l]}) for t, l in zip(tr.text, tr.label)]
t0 = time.time()
L = Learner(
    q,
    examples=ex,
    model=model,
    device=os.environ.get("LAYA_DEVICE", "cpu"),
    workdir=None,
    auto=False,
    max_rows=20000,
)
setup_s = time.time() - t0
t1 = time.time()
preds, confs = [], []
for i, t in enumerate(te.text):
    a = L.decide(t)["answers"]["intent"]
    preds.append(a.get("answer", a.get("choice")))
    confs.append(float(a.get("confidence", a.get("probability", 0)) or 0))
    if i == 0:
        print("first answer:", json.dumps(a)[:400], flush=True)
    if (i + 1) % 250 == 0:
        print(i + 1, round(time.time() - t1), "s", flush=True)
infer_s = time.time() - t1
y = [names[l] for l in te.label]
acc = float(np.mean([p == g for p, g in zip(preds, y)]))
from sklearn.metrics import f1_score

out = dict(
    method=f"laya-{mode}" + (f"-{model}" if model else ""),
    accuracy=acc,
    macro_f1=float(f1_score(y, preds, average="macro")),
    test_records=len(te),
    setup_seconds=round(setup_s),
    infer_seconds=round(infer_s, 1),
    records_per_second=round(len(te) / infer_s, 2),
    train_rows=len(ex) if ex else 0,
)
json.dump(
    out, open(D / f"runs/{out['method']}{'-n' + str(limit) if limit else ''}.json", "w"), indent=1
)
print(json.dumps(out))
