"""Suppliers: profile, KMS key, surrogate secret; removal is soft for 30 days."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from botocore.exceptions import ClientError

from refinery.aws import keys_kms
from refinery.aws.control import Control
from refinery.cli import safety
from refinery.core.ids import is_valid, new_id
from refinery.core.keys import Zone, supplier_prefix
from refinery.ops import _data, _guard
from refinery.ops._guard import Level, Refused
from refinery.ops.context import Context

DELETION_DAYS = 30
CLEANED_ZONES = (Zone.CLEAN, Zone.LABELED, Zone.ARTIFACTS)


def _require(ctl: Control, sid: str) -> dict[str, Any]:
    if not is_valid(sid, "sup"):
        raise Refused(f"{sid!r} is not a supplier id")
    sup = ctl.get_supplier(sid)
    if sup is None:
        raise Refused(f"unknown supplier {sid}")
    return sup


def add_supplier(ctx: Context, name: str, profile: dict[str, Any] | None = None) -> dict[str, Any]:
    name = (name or "").strip()
    if not name:
        raise Refused("a supplier needs a name")
    settings = _guard.settings_or_refuse(ctx)
    if ctx.dry_run:
        return {"dry_run": True, "name": name}
    ctl = Control(settings, ctx.session)
    sid = new_id("sup", os.urandom(10), int(time.time() * 1000))
    arn = keys_kms.create_supplier_key(sid, settings, ctx.session)
    _plain, ct = keys_kms.new_secret(arn, ctx.session)  # the plaintext is dropped at once
    del _plain
    ctl.put_supplier(sid, name, profile or {}, arn, ct)
    ctl.audit(sid, "supplier-added", _guard.actor(), {"name": name})
    return {"supplier_id": sid, "name": name, "kms_key_arn": arn}


def list_suppliers(ctx: Context) -> dict[str, Any]:
    ctl = _data.control(ctx)
    rows = []
    for s in ctl.list_suppliers():
        removal = s.get("removal")
        rows.append(
            {
                "supplier_id": s["supplier_id"],
                "name": s.get("name", ""),
                "created": s.get("created", ""),
                "status": f"removed (key deletes {removal['key_deletion_date']})"
                if removal
                else "active",
                "workforce": s.get("sourcing", {}).get("workforce", ""),
            }
        )
    return {"suppliers": rows}


# -- removal -----------------------------------------------------------------------------------
def _inventory(ctx: Context, sid: str) -> list[tuple[str, str]]:
    """What deleting this supplier's cleaned data removes, as (resource, size) rows."""
    st = _data.storage(ctx)
    lost: list[tuple[str, str]] = []
    for zone in CLEANED_ZONES:
        objs = list(st.list_objects(zone, supplier_prefix(sid)))
        lost.append(
            (f"{zone.value}/{sid}/", f"{len(objs)} objects, {sum(o['size'] for o in objs)} bytes")
        )
    kept = list(st.list_objects(Zone.QUARANTINE, supplier_prefix(sid)))
    lost.append(
        (
            f"quarantine/{sid}/ (kept, unreadable once the key is disabled)",
            f"{len(kept)} objects, {sum(o['size'] for o in kept)} bytes",
        )
    )
    return lost


def affected_versions(ctx: Context, sid: str) -> list[str]:
    """Dataset versions whose lineage names this supplier."""
    st = _data.storage(ctx)
    found = []
    for key in st.list_keys(Zone.DATASETS, ""):
        if not key.endswith("/lineage.json"):
            continue
        lin = st.get_json(Zone.DATASETS, key)
        if any(sid in shard.get("suppliers", []) for shard in lin.get("shards", [])):
            dtype, version = key.split("/")[:2]
            found.append(f"{dtype}@{version}")
    return sorted(found)


def affected_models(ctx: Context, sid: str, limit: int = 500) -> list[str]:
    """Training runs whose model card names this supplier."""
    st = _data.storage(ctx)
    found: set[str] = set()
    cards = [
        o["key"]
        for o in st.list_objects(Zone.ARTIFACTS, "runs/")
        if o["key"].rsplit("/", 1)[-1].startswith("model_card")
    ][:limit]
    for key in cards:
        if sid in st.get_bytes(Zone.ARTIFACTS, key).decode("utf-8", "replace"):
            found.add(key.split("/")[1])
    return sorted(found)


def remove_supplier(
    ctx: Context,
    sid: str,
    *,
    confirm: str | None = None,
    confirm_supplier: str | None = None,
) -> dict[str, Any]:
    """Class 2. Key disabled now and deleted in 30 days; cleaned data deleted; grants revoked."""
    ctl = _data.control(ctx)
    sup = _require(ctl, sid)
    if sup.get("removal"):
        raise Refused(
            f"{sid} is already removed (key deletes {sup['removal']['key_deletion_date']})"
        )
    account = _guard.check_account(ctx)
    lost = _inventory(ctx, sid)
    versions, models = affected_versions(ctx, sid), affected_models(ctx, sid)
    when = (datetime.now(UTC) + timedelta(days=DELETION_DAYS)).date().isoformat()
    items = [
        ("supplier", f"{sid} ({sup.get('name', '')})"),
        ("KMS key", f"disabled now (their data becomes unreadable); deleted on {when}"),
        ("grants", "all revoked"),
        ("upload links", "all revoked"),
        (
            "dataset versions made from this data (kept; republish without it)",
            ", ".join(versions) or "none",
        ),
        ("training runs that used it (kept; retrain)", ", ".join(models) or "none"),
        (
            "undo",
            f"`refinery supplier restore {sid}` until {when} brings the key back; "
            "deleted files do not return",
        ),
    ]
    plan = _guard.make_plan(
        ctx,
        f"supplier remove {sid}",
        Level.DATA_LOSS,
        account,
        items,
        data_lost=lost,
        supplier_id=sid,
    )
    if not _guard.run_guard(ctx, plan, confirm=confirm, confirm_supplier=confirm_supplier):
        return {"dry_run": True, "supplier_id": sid}
    rows = [i for i in ctl._query(f"SUP#{sid}")]
    backup = safety.backup_items(ctx.config_dir, f"{ctx.stage}-{sid}", rows)
    _guard.audit(ctx, plan, "started", sid=sid, control=ctl)
    arn = sup["kms_key_arn"]
    kms = ctx.session.client("kms", region_name=keys_kms._region(arn) or ctx.stage_settings.region)
    key_id = arn.rsplit("/", 1)[-1]
    kms.disable_key(KeyId=key_id)
    deletion = kms.schedule_key_deletion(KeyId=key_id, PendingWindowInDays=DELETION_DAYS)
    st = _data.storage(ctx)
    deleted = {z.value: st.delete_prefix(z, supplier_prefix(sid)) for z in CLEANED_ZONES}
    revoked = []
    for g in ctl.list_grants(sid):
        if not g.revoked:
            ctl.revoke_grant(sid, g.grant_id)
            revoked.append(g.grant_id)
    links = sum(ctl.revoke_tokens_for(r.run_id) for r in ctl.list_runs(sid))
    removal = {
        "at": datetime.now(UTC).isoformat(),
        "key_deletion_date": (
            deletion.get("DeletionDate") or datetime.now(UTC) + timedelta(days=DELETION_DAYS)
        )
        .date()
        .isoformat(),
        "revoked_grants": revoked,
    }
    ctl.table.update_item(
        Key={"pk": f"SUP#{sid}", "sk": "PROFILE"},
        UpdateExpression="SET removal = :r",
        ExpressionAttributeValues={":r": removal},
    )
    ctl.audit(
        sid,
        "supplier-removed",
        _guard.actor(),
        {"deleted_objects": deleted, "revoked_grants": revoked, "revoked_links": links},
    )
    safety.audit_local(ctx.config_dir, plan, "finished")
    return {
        "supplier_id": sid,
        "key_deletion_date": removal["key_deletion_date"],
        "deleted_objects": deleted,
        "revoked_grants": len(revoked),
        "revoked_links": links,
        "affected_versions": versions,
        "affected_models": models,
        "backup": str(backup),
    }


def restore_supplier(ctx: Context, sid: str) -> dict[str, Any]:
    """Bring the key back inside the 30-day window and re-enable the grants removal revoked."""
    ctl = _data.control(ctx)
    sup = _require(ctl, sid)
    removal = sup.get("removal")
    if not removal:
        raise Refused(f"{sid} was not removed")
    if ctx.dry_run:
        return {"dry_run": True, "supplier_id": sid}
    arn = sup["kms_key_arn"]
    kms = ctx.session.client("kms", region_name=keys_kms._region(arn) or ctx.stage_settings.region)
    key_id = arn.rsplit("/", 1)[-1]
    try:
        kms.cancel_key_deletion(KeyId=key_id)
        kms.enable_key(KeyId=key_id)
    except ClientError as e:
        raise Refused(
            f"the key cannot be restored ({e.response['Error']['Code']}); "
            "it may be past its deletion date"
        ) from None
    for gid in removal.get("revoked_grants", []):
        ctl.table.update_item(
            Key={"pk": f"SUP#{sid}", "sk": f"GRANT#{gid}"},
            UpdateExpression="SET revoked = :f",
            ExpressionAttributeValues={":f": False},
        )
    ctl.table.update_item(
        Key={"pk": f"SUP#{sid}", "sk": "PROFILE"}, UpdateExpression="REMOVE removal"
    )
    ctl.audit(
        sid, "supplier-restored", _guard.actor(), {"grants": removal.get("revoked_grants", [])}
    )
    return {
        "supplier_id": sid,
        "restored": True,
        "note": "deleted data is not recovered; upload links stay revoked: create new ones",
    }
