"""Vector-search stand-in: label Banking77 test messages by nearest labeled training messages.

This is the math a vector database (Pinecone, OpenSearch, pgvector) runs, done in memory: embed the
10,003 labeled training messages once, embed each test message, take the k most similar by cosine,
and vote. No model weights are changed. Also reports logistic regression on the frozen embeddings
(the MTEB classification protocol) as the "light training" reference.

Usage: knn_baseline.py <hf-model-id> <pooling: mean|cls> [query_prefix]
"""

import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from transformers import AutoModel, AutoTokenizer

torch.set_num_threads(4)
D = Path.home() / "refinery-trial-logs/bakeoff"
model_id, pooling = sys.argv[1], sys.argv[2]
prefix = sys.argv[3] if len(sys.argv) > 3 else ""
names = json.load(open(D / "data/b77-labels.json"))
tr = pd.read_parquet(D / "data/b77-train.parquet")
te = pd.read_parquet(D / "data/b77-test.parquet")

tok = AutoTokenizer.from_pretrained(model_id)
model = AutoModel.from_pretrained(model_id).eval()


@torch.no_grad()
def embed(texts, pre=""):
    out = []
    for i in range(0, len(texts), 64):
        b = tok(
            [pre + t for t in texts[i : i + 64]],
            padding=True,
            truncation=True,
            max_length=128,
            return_tensors="pt",
        )
        h = model(**b).last_hidden_state
        if pooling == "cls":
            v = h[:, 0]
        else:
            m = b["attention_mask"].unsqueeze(-1).float()
            v = (h * m).sum(1) / m.sum(1)
        out.append(torch.nn.functional.normalize(v, dim=-1).numpy())
    return np.vstack(out)


t0 = time.time()
Xtr = embed(list(tr.text))
Xte = embed(list(te.text), prefix)
embed_s = time.time() - t0
ytr = np.array(tr.label)
yte = np.array(te.label)
sims = Xte @ Xtr.T
order = np.argsort(-sims, axis=1)

res = dict(
    model=model_id,
    pooling=pooling,
    embed_seconds=round(embed_s),
    dims=int(Xtr.shape[1]),
    train_records=len(tr),
    test_records=len(te),
)
for k in (1, 5, 10):
    preds = []
    for row, srow in zip(order[:, :k], sims):
        votes = Counter()
        for j in row:
            votes[ytr[j]] += float(srow[j])
        preds.append(votes.most_common(1)[0][0])
    preds = np.array(preds)
    res[f"knn{k}_accuracy"] = float((preds == yte).mean())
    res[f"knn{k}_macro_f1"] = float(f1_score(yte, preds, average="macro"))

lr = LogisticRegression(max_iter=2000, C=10).fit(Xtr, ytr)
p = lr.predict(Xte)
res["logreg_accuracy"] = float((p == yte).mean())
res["logreg_macro_f1"] = float(f1_score(yte, p, average="macro"))
tag = model_id.split("/")[-1].lower()
json.dump(res, open(D / f"runs/knn-{tag}.json", "w"), indent=1)
print(json.dumps(res))
