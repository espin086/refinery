"""Fine-tune a small encoder on Banking77 train, score on the full test split. Writes predictions with probabilities."""

import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    get_linear_schedule_with_warmup,
)

D = Path.home() / "refinery-trial-logs/bakeoff"
model_id = sys.argv[1]
tag = sys.argv[2]
epochs = int(sys.argv[3]) if len(sys.argv) > 3 else 4
torch.manual_seed(13)
np.random.seed(13)
import os

dev = os.environ.get("DEV") or ("mps" if torch.backends.mps.is_available() else "cpu")
tr = pd.read_parquet(D / "data/b77-train.parquet")
te = pd.read_parquet(D / "data/b77-test.parquet")
tok = AutoTokenizer.from_pretrained(model_id)
model = AutoModelForSequenceClassification.from_pretrained(model_id, num_labels=77).to(dev)


def batches(df, bs, shuffle):
    idx = np.random.permutation(len(df)) if shuffle else np.arange(len(df))
    for i in range(0, len(df), bs):
        b = df.iloc[idx[i : i + bs]]
        enc = tok(list(b.text), padding=True, truncation=True, max_length=96, return_tensors="pt")
        yield {k: v.to(dev) for k, v in enc.items()}, torch.tensor(b.label.values).to(dev)


opt = torch.optim.AdamW(model.parameters(), lr=5e-5, weight_decay=0.01)
steps = epochs * math.ceil(len(tr) / 32)
sch = get_linear_schedule_with_warmup(opt, int(0.06 * steps), steps)
t0 = time.time()
model.train()
for ep in range(epochs):
    tot = 0
    for enc, y in batches(tr, 32, True):
        loss = torch.nn.functional.cross_entropy(model(**enc).logits, y)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        sch.step()
        opt.zero_grad()
        tot += loss.item()
        n_step = globals().setdefault("n_step", 0) + 1
        globals()["n_step"] = n_step
        if n_step % 50 == 0:
            print(
                f"step {n_step}/{steps} {time.time() - t0:.0f}s loss {loss.item():.3f}", flush=True
            )
    print(f"epoch {ep + 1} loss {tot:.1f} elapsed {time.time() - t0:.0f}s", flush=True)
train_s = time.time() - t0
model.eval()
probs = []
t1 = time.time()
with torch.no_grad():
    for enc, y in batches(te, 128, False):
        probs.append(torch.softmax(model(**enc).logits.float(), -1).cpu().numpy())
infer_s = time.time() - t1
P = np.concatenate(probs)
pred = P.argmax(1)
y = te.label.values
from sklearn.metrics import f1_score

conf = P.max(1)
bins = np.linspace(0, 1, 11)
ece = sum(
    abs(
        (pred[(conf > a) & (conf <= b)] == y[(conf > a) & (conf <= b)]).mean()
        - conf[(conf > a) & (conf <= b)].mean()
    )
    * ((conf > a) & (conf <= b)).mean()
    for a, b in zip(bins[:-1], bins[1:])
    if ((conf > a) & (conf <= b)).any()
)
out = dict(
    method=tag,
    model=model_id,
    accuracy=float((pred == y).mean()),
    macro_f1=float(f1_score(y, pred, average="macro")),
    ece=float(ece),
    train_seconds=round(train_s),
    test_records=len(te),
    infer_seconds=round(infer_s, 1),
    records_per_second=round(len(te) / infer_s, 1),
    device=dev,
    epochs=epochs,
)
json.dump(out, open(D / f"runs/{tag}.json", "w"), indent=1)
np.save(D / f"runs/{tag}-probs.npy", P)
print(json.dumps(out))
