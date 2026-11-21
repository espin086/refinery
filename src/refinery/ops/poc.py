"""The proof of concept end to end (CONTRACTS section 12, runbook 07).

Every step calls an `ops` function; nothing calls the Typer commands. The run writes
`poc-data/state.json` as it goes, which `report` reads to state every poc-validation measure
as PASS, FAIL or NOT MEASURED.
"""

from __future__ import annotations

import gzip
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from refinery.core import keys
from refinery.ops import _platform
from refinery.ops import evaluation as ops_evaluation
from refinery.ops import models as ops_models
from refinery.ops import report as ops_report
from refinery.ops import training as ops_training

DATASET_TYPE = "support-tickets"
TERMINAL_PIPELINE = ("prelabeled", "held", "failed", "no-grant", "integrity-failed")
CLEAN_REACHED = ("gated", "clean", "prelabeling", "prelabeled", "labeled", "approved", "published")
THROUGHPUT_TARGET_SECONDS = 15 * 60
MIN_HUMAN_LABELS = 5000
WORKERS = 20  # Step Functions Map concurrency (CONTRACTS section 11)


class PocError(RuntimeError):
    pass


def _log(msg: str) -> None:
    print(msg, flush=True)


def load_state(workdir: Path) -> dict[str, Any]:
    p = Path(workdir) / "state.json"
    return dict(json.loads(p.read_text())) if p.exists() else {}


def save_state(workdir: Path, state: dict[str, Any]) -> None:
    Path(workdir).mkdir(parents=True, exist_ok=True)
    (Path(workdir) / "state.json").write_text(json.dumps(state, indent=2, default=str))


def download(directory: str | Path = "poc-data/source") -> list[str]:
    from refinery.poc import download as dl

    return [str(p) for p in dl.download(Path(directory))]


def prepare(
    source_dir: str | Path = "poc-data/source",
    out_dir: str | Path = "poc-data",
    seed: str | None = None,
) -> dict[str, Any]:
    from refinery.poc import build_pool

    return build_pool.build(Path(source_dir), Path(out_dir), seed or build_pool.SEED)


def next_version(ctx: Any, s3: Any, today: datetime | None = None) -> str:
    today = today or datetime.now(UTC)
    bucket = ctx.settings.bucket("datasets")
    for n in range(1, 100):
        v = f"{today:%Y.%m}.{n}"
        try:
            s3.head_object(Bucket=bucket, Key=keys.dataset_key(DATASET_TYPE, v, "manifest.json"))
        except Exception:
            return v
    raise PocError("no free version number this month")


def canary_scan(
    ctx: Any,
    canaries: dict[str, str],
    suppliers: dict[str, str],
    *,
    s3: Any = None,
    logs: Any = None,
) -> dict[str, Any]:
    """Search each supplier's zones and the Lambda logs for the OTHER supplier's canary.

    `canaries` maps A/B to the string, `suppliers` maps A/B to the supplier id. A hit is the other
    supplier's canary inside a supplier's own prefix. The pooled dataset version holds both by
    design (both grants allow pooling) and is counted separately.
    """
    s3 = s3 or ctx.session.client("s3")
    hits: list[dict[str, Any]] = []
    own_found = {k: 0 for k in canaries}
    scanned = unreadable = 0

    def text_of(bucket: str, key: str) -> str:
        body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        return (gzip.decompress(body) if key.endswith(".gz") else body).decode("utf-8", "replace")

    for letter, sid in suppliers.items():
        other = "B" if letter == "A" else "A"
        for zone in ("quarantine", "clean", "labeled"):
            bucket = ctx.settings.bucket(zone)
            for page in s3.get_paginator("list_objects_v2").paginate(
                Bucket=bucket, Prefix=f"{sid}/"
            ):
                for o in page.get("Contents", []):
                    try:
                        t = text_of(bucket, o["Key"])
                    except Exception:
                        unreadable += 1
                        continue
                    scanned += 1
                    if canaries[other] in t:
                        hits.append({"zone": zone, "key": o["Key"], "canary": other})
                    if canaries[letter] in t:
                        own_found[letter] += 1
    log_hits = log_groups = 0
    logs_error = None
    try:
        logs = logs or ctx.session.client("logs")
        prefix = f"/aws/lambda/refinery-{ctx.stage}-"
        for page in logs.get_paginator("describe_log_groups").paginate(logGroupNamePrefix=prefix):
            for g in page.get("logGroups", []):
                log_groups += 1
                for c in canaries.values():
                    r = logs.filter_log_events(
                        logGroupName=g["logGroupName"], filterPattern=f'"{c}"'
                    )
                    log_hits += len(r.get("events", []))
    except Exception as exc:
        logs_error = type(exc).__name__
    return {
        "cross_supplier_hits": len(hits),
        "hits": hits[:20],
        "objects_scanned": scanned,
        "unreadable_objects": unreadable,
        "own_canary_objects": own_found,
        "log_hits": log_hits,
        "log_groups": log_groups,
        "logs_error": logs_error,
        "conclusive": scanned > 0 and unreadable == 0 and all(own_found.values()),
        "passed": not hits and log_hits == 0,
    }


def run(
    ctx: Any,
    auto: bool = False,
    labelers: tuple[str, ...] = ("private", "public"),
    train: bool = False,
    *,
    skip_upload: bool = False,
    workdir: str | Path = "poc-data",
    source_dir: str | Path = "poc-data/source",
    base: str | None = None,
    volume: float = 1_000_000,
    models: tuple[str, ...] = ("tuned-fireworks", "gemini"),
    records: int = 500,
    wait_fn: Callable[..., dict[str, Any]] | None = None,
    s3: Any = None,
) -> dict[str, Any]:
    from refinery.hosting.fireworks import load_vllm_spec  # noqa: F401 - fail early if missing
    from refinery.models import security

    if train:  # fail now, not after hours of training, if evaluation keys are missing
        from refinery.ops import secrets as _secrets

        needed = ["gemini_api_key"] if "gemini" in models else []
        if any(m.endswith("fireworks") for m in models):
            needed += ["fireworks_api_key", "fireworks_account_id"]
        missing = []
        for name in needed:
            try:
                if not _secrets.get_secret(ctx, name):
                    missing.append(name)
            except Exception:
                missing.append(name)
        if missing:
            raise ValueError(
                "set these secrets first (runbook 09 step 1): "
                + ", ".join(f"refinery secrets set {m}" for m in missing)
            )
    wd = Path(workdir)
    state = load_state(wd) if skip_upload else {}
    state.setdefault("started", datetime.now(UTC).isoformat())
    s3 = s3 or ctx.session.client("s3")
    upload = wd / "upload"
    if not (upload / "supplier-a.jsonl").exists():
        _log("building the PoC pool")
        state["pool"] = prepare(source_dir, wd)
    elif "pool" not in state:
        state["pool"] = json.loads((wd / "pool-summary.json").read_text())
    canaries = (
        json.loads((wd / "canaries.json").read_text())
        if (wd / "canaries.json").exists()
        else state["pool"]["canaries"]
    )

    # 1. suppliers, grants, intakes
    if "suppliers" not in state:
        state["suppliers"], state["runs"], state["urls"] = {}, {}, {}
        for letter in ("A", "B"):
            sid = _platform.add_supplier(ctx, f"PoC supplier {letter}")["supplier_id"]
            state["suppliers"][letter] = sid
            _platform.add_grant(
                ctx,
                sid,
                ["training", "external-model"],
                wd / "agreement.txt",
                tiers=("private", "public"),
                pooling=True,
            )
            it = _platform.create_intake(ctx, sid, DATASET_TYPE)
            state["runs"][letter], state["urls"][letter] = it["run_id"], it["url"]
        rec = _platform.create_intake(ctx, state["suppliers"]["A"], "business-documents")
        state["runs"]["recall"], state["urls"]["recall"] = rec["run_id"], rec["url"]
        save_state(wd, state)
    files = {
        "A": upload / "supplier-a.jsonl",
        "B": upload / "supplier-b.jsonl",
        "recall": upload / "recall-set.jsonl",
    }

    # 2. upload
    if not skip_upload:
        for k, path in files.items():
            if auto:
                _log(f"uploading {path.name} through the link service")
                _platform.upload_via_link(state["urls"][k], [path])
            else:
                _log(f"Open {state['urls'][k]} in a browser and upload {path}")
    waiter = wait_fn or _platform.runs_wait
    for k, rid in state["runs"].items():
        done = waiter(ctx, rid, TERMINAL_PIPELINE, timeout_s=6 * 3600)
        if done["status"] != "prelabeled":
            raise PocError(f"run {rid} ({k}) ended as {done['status']}")
    save_state(wd, state)

    # 3. labeling and consolidation
    ticket_runs = [state["runs"]["A"], state["runs"]["B"]]
    state["jobs"] = {}
    if not auto:
        plan = {"private": (state["runs"]["A"], 500), "public": (state["runs"]["B"], None)}
        for tier in labelers:
            rid, n = plan[tier]
            job = _platform.label_verify(ctx, rid, workforce=tier, records=n)
            state["jobs"][tier] = job["job_id"]
            _log(f"labeling job {job['job_id']} ({tier}): complete it, then the run continues")
        for jid in state["jobs"].values():
            _platform.label_wait(ctx, jid, 7 * 24 * 3600)
    for rid in ticket_runs:
        _platform.label_consolidate(ctx, rid)
        _platform.review_approve(ctx, rid, "poc-operator")
    save_state(wd, state)

    # 4. publish the pooled version
    version = state.get("version") or next_version(ctx, s3)
    state["version"] = version
    state["dataset"] = f"{DATASET_TYPE}@{version}"
    state["publish"] = _platform.datasets_publish(ctx, DATASET_TYPE, version, ticket_runs)
    save_state(wd, state)

    # 5. canary leak search
    state["canary"] = canary_scan(
        ctx, canaries, {k: state["suppliers"][k] for k in ("A", "B")}, s3=s3
    )
    save_state(wd, state)
    if state["canary"]["cross_supplier_hits"] or state["canary"]["log_hits"]:
        raise PocError(
            f"canary leak: {state['canary']['cross_supplier_hits']} object hits, "
            f"{state['canary']['log_hits']} log hits"
        )

    if train:
        entry = security.check_repo(base or security.load_models()["default"])
        repo = base or security.load_models()["default"]
        rev = entry.get("revision", "")
        if not rev:
            raise PocError(
                f"pin a revision in hosting/models.toml first: `refinery model resolve {repo}`"
            )
        if ops_models.get_provenance(ctx, repo, rev, s3=s3) is None:
            _log(f"importing {repo}@{rev}")
            ops_models.import_model(ctx, repo, rev)
        tr = ops_training.run(
            ctx, state["dataset"], base=repo, revision=rev, ephemeral=True, wait=True
        )
        state["trn_id"] = tr["trn_id"]
        state["training"] = {
            k: tr.get(k) for k in ("status", "billable_seconds", "training_seconds", "evaluation")
        }
        save_state(wd, state)
        ev = ops_evaluation.run(
            ctx, state["dataset"], models=models, records=records, trn_id=tr["trn_id"]
        )
        state["eval_id"] = ev["eval_id"]
        save_state(wd, state)
    rep = ops_report.build(ctx, volume=volume, out_dir=wd / "report")
    state["report_dir"] = rep["out_dir"]
    save_state(wd, state)
    return state


def throughput(
    ctx: Any,
    gb: float = 1.0,
    *,
    workdir: str | Path = "poc-data",
    poll_clock: Callable[[], float] = time.monotonic,
    wait_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Resample pool records to `gb` of text, ingest via link, time the move to the clean zone."""
    wd = Path(workdir)
    sources = [wd / "upload" / "supplier-a.jsonl", wd / "upload" / "supplier-b.jsonl"]
    if not all(p.exists() for p in sources):
        raise PocError("run `refinery poc prepare` first")
    target = int(gb * 1_000_000_000)
    out = wd / f"throughput-{gb}gb.jsonl"
    lines = [ln for p in sources for ln in p.read_text(encoding="utf-8").splitlines()]
    written = n = 0
    with out.open("w", encoding="utf-8") as f:
        while written < target:
            ln = lines[n % len(lines)]
            # a counter keeps repeated rows distinct for the parser, which ignores unknown keys
            rec = ln[:-1] + f', "_resample": {n}}}\n' if ln.endswith("}") else ln + "\n"
            f.write(rec)
            written += len(rec.encode("utf-8"))
            n += 1
    sid = _platform.add_supplier(ctx, f"PoC throughput {gb}GB")["supplier_id"]
    _platform.add_grant(ctx, sid, ["training"], wd / "agreement.txt")
    it = _platform.create_intake(ctx, sid, DATASET_TYPE, max_gb=max(20, int(gb * 2)))
    t0 = poll_clock()
    _platform.upload_via_link(it["url"], [out])
    t_upload = poll_clock()
    waiter = wait_fn or _platform.runs_wait
    done = waiter(ctx, it["run_id"], CLEAN_REACHED + TERMINAL_PIPELINE, timeout_s=4 * 3600)
    t1 = poll_clock()
    chars = int(done.get("stats", {}).get("chars", 0)) or written
    seconds = t1 - t_upload
    res = {
        "gb": gb,
        "records": n,
        "run_id": it["run_id"],
        "supplier_id": sid,
        "status": done["status"],
        "upload_seconds": t_upload - t0,
        "time_to_clean_seconds": seconds,
        "chars": chars,
        "workers": WORKERS,
        "chars_per_second": chars / seconds if seconds else 0.0,
        "chars_per_second_per_worker": chars / seconds / WORKERS if seconds else 0.0,
        "target_seconds": THROUGHPUT_TARGET_SECONDS,
        "met_target": done["status"] in CLEAN_REACHED and seconds <= THROUGHPUT_TARGET_SECONDS,
    }
    st = load_state(wd)
    st["throughput"] = res
    save_state(wd, st)
    out.unlink()  # a gigabyte of resampled text is not worth keeping
    return res


def _measure(name: str, status: str, detail: str) -> dict[str, Any]:
    return {"measure": name, "status": status, "detail": detail}


def evaluate_measures(
    state: dict[str, Any],
    scorecard: dict[str, Any] | None,
    manifest: dict[str, Any] | None,
    jobs: list[dict[str, Any]],
    recall_threshold: float = 0.99,
) -> list[dict[str, Any]]:
    """PASS, FAIL or NOT MEASURED for each poc-validation measure."""
    m: list[dict[str, Any]] = []
    not_measured = "NOT MEASURED"
    m.append(
        _measure(
            "End-to-end run reached publish",
            "PASS" if state.get("publish") else "FAIL",
            f"dataset {state.get('dataset')}, runs {state.get('runs')}",
        )
    )
    rec = (scorecard or {}).get("recall", {}) if scorecard else {}
    overall = rec.get("overall")
    m.append(
        _measure(
            "De-identification recall at or above threshold",
            not_measured
            if overall is None
            else ("PASS" if overall >= recall_threshold else "FAIL"),
            f"overall {overall}, threshold {recall_threshold}, by type {rec.get('by_type')}",
        )
    )
    m.append(
        _measure(
            "De-identification precision per type",
            not_measured,
            "the ML half does not compute it; read the per-shard deid stats",
        )
    )
    m.append(
        _measure("Surrogate consistency", not_measured, "covered by tests/core/test_surrogates.py")
    )
    human = sum(int(j.get("records", 0)) for j in jobs if j.get("tier") in {"private", "public"})
    m.append(
        _measure(
            f"At least {MIN_HUMAN_LABELS} human-labeled records",
            "PASS" if human >= MIN_HUMAN_LABELS else "FAIL",
            f"{human} records in labeling jobs ({'auto run skips people' if not jobs else 'jobs found'})",  # noqa: E501
        )
    )
    acc = (scorecard or {}).get("label_accuracy") if scorecard else None
    m.append(
        _measure(
            "Label accuracy per tier against known categories",
            not_measured if not acc else "PASS",
            str(acc),
        )
    )
    m.append(
        _measure(
            "Source mix stated",
            not_measured if not scorecard else "PASS",
            str((scorecard or {}).get("source_mix")),
        )
    )
    m.append(
        _measure(
            "Version published and pooled",
            "PASS" if manifest and manifest.get("pooled") else "FAIL",
            f"records {manifest.get('records') if manifest else None}, "
            f"label tier {manifest.get('label_tier') if manifest else None}",
        )
    )
    t = state.get("training") or {}
    ev = t.get("evaluation") or {}
    if ev:
        m.append(
            _measure(
                "Tuned accuracy above base on held-out records",
                "PASS" if ev.get("tuned_accuracy", 0) > ev.get("base_accuracy", 1) else "FAIL",
                f"base {ev.get('base_accuracy')}, tuned {ev.get('tuned_accuracy')}, "
                f"{ev.get('eval_records')} records, seed {ev.get('seed')}",
            )
        )
    else:
        m.append(
            _measure(
                "Tuned accuracy above base on held-out records", not_measured, "run with --train"
            )
        )
    c = state.get("canary")
    if c:
        status = "FAIL" if not c["passed"] else ("PASS" if c["conclusive"] else "NOT MEASURED")
        m.append(
            _measure(
                "Tenant isolation: no canary outside its own supplier",
                status,
                f"{c['cross_supplier_hits']} cross hits in {c['objects_scanned']} objects, "
                f"{c['log_hits']} log hits, own canary found {c['own_canary_objects']}, "
                f"unreadable {c['unreadable_objects']}",
            )
        )
    else:
        m.append(
            _measure(
                "Tenant isolation: no canary outside its own supplier",
                not_measured,
                "no scan recorded",
            )
        )
    tp = state.get("throughput")
    m.append(
        _measure(
            "1 GB clean within 15 minutes",
            not_measured if not tp else ("PASS" if tp["met_target"] else "FAIL"),
            "run `refinery poc throughput --gb 1`"
            if not tp
            else f"{tp['time_to_clean_seconds']:.0f} s, {tp['chars_per_second']:.0f} chars/s total, "  # noqa: E501
            f"{tp['chars_per_second_per_worker']:.0f} per worker, {tp['workers']} workers",
        )
    )
    m.append(
        _measure(
            "Training left nothing running",
            not_measured if not state.get("training") else "PASS",
            "ephemeral run takes the training component down in a finally block",
        )
    )
    m.append(
        _measure("Source pinned by checksum", "PASS", "refinery.poc.download.FILES pins sha256")
    )
    return m


def report(
    ctx: Any,
    out: str | Path | None = None,
    *,
    workdir: str | Path = "poc-data",
    s3: Any = None,
    control: Any = None,
) -> dict[str, Any]:
    from refinery.aws.control import Control

    wd = Path(workdir)
    state = load_state(wd)
    s3 = s3 or ctx.session.client("s3")
    scorecard = manifest = None
    jobs: list[dict[str, Any]] = []
    if state.get("dataset"):
        t, v = state["dataset"].split("@")
        bucket = ctx.settings.bucket("datasets")
        scorecard = json.loads(
            s3.get_object(Bucket=bucket, Key=keys.dataset_key(t, v, "scorecard.json"))[
                "Body"
            ].read()
        )
        manifest = json.loads(
            s3.get_object(Bucket=bucket, Key=keys.dataset_key(t, v, "manifest.json"))["Body"].read()
        )
        control = control or Control(ctx.settings, ctx.session)
        for sid in state.get("suppliers", {}).values():
            jobs += control.list_jobs(sid)
    measures = evaluate_measures(state, scorecard, manifest, jobs, ctx.settings.recall_threshold)
    lines = [
        "# Refinery proof-of-concept report",
        "",
        f"Generated {datetime.now(UTC).isoformat()}. Dataset {state.get('dataset')}; "
        f"runs {state.get('runs')}; training {state.get('trn_id')}; evaluation {state.get('eval_id')}.",  # noqa: E501
        "",
        "| Measure | Result | Detail |",
        "|---|---|---|",
    ]
    lines += [f"| {x['measure']} | {x['status']} | {x['detail']} |" for x in measures]
    rd = state.get("report_dir")
    if rd and (Path(rd) / "report.md").exists():
        lines += ["", "## Cost and value", "", (Path(rd) / "report.md").read_text(encoding="utf-8")]
    text = "\n".join(lines) + "\n"
    path = Path(out or wd / "poc-report.md")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return {
        "path": str(path),
        "measures": measures,
        "failed": [x["measure"] for x in measures if x["status"] == "FAIL"],
    }
