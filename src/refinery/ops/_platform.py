"""Lazy bridges to the platform half of `ops` (CONTRACTS section 21).

The ML half calls these instead of importing the platform modules directly, so it imports
cleanly while those modules are being written, and tests replace one function per call.
Each wrapper imports at call time.
"""

from __future__ import annotations

from typing import Any


def get_secret(ctx: Any, name: str) -> str:
    from refinery.ops import secrets

    return str(secrets.get_secret(ctx, name))


def infra_up(ctx: Any, components: list[str], **overrides: Any) -> dict[str, Any]:
    from refinery.ops import infra

    return dict(infra.up(ctx, components, **overrides))


def infra_down(ctx: Any, components: list[str], **kw: Any) -> dict[str, Any]:
    from refinery.ops import infra

    return dict(infra.down(ctx, components, **kw))


def datasets_export(ctx: Any, dataset_type: str, version: str, **kw: Any) -> dict[str, Any]:
    from refinery.ops import datasets

    return dict(datasets.export(ctx, dataset_type, version, **kw))


def datasets_publish(
    ctx: Any, dataset_type: str, version: str, run_ids: list[str]
) -> dict[str, Any]:
    from refinery.ops import datasets

    return dict(datasets.publish(ctx, dataset_type, version, run_ids))


def add_supplier(ctx: Any, name: str, profile: dict[str, Any] | None = None) -> dict[str, Any]:
    from refinery.ops import suppliers

    return dict(suppliers.add_supplier(ctx, name, profile))


def add_grant(
    ctx: Any, supplier_id: str, uses: list[str], agreement_path: Any, **kw: Any
) -> dict[str, Any]:
    from refinery.ops import grants

    return dict(grants.add_grant(ctx, supplier_id, uses, agreement_path, **kw))


def create_intake(ctx: Any, supplier_id: str, dataset_type: str, **kw: Any) -> dict[str, Any]:
    from refinery.ops import intake

    return dict(intake.create_intake(ctx, supplier_id, dataset_type, **kw))


def upload_via_link(url: str, files: list[Any], **kw: Any) -> dict[str, Any]:
    from refinery.ops import intake

    return dict(intake.upload_via_link(url, files, **kw))


def runs_wait(ctx: Any, run_id: str, until: tuple[str, ...], **kw: Any) -> dict[str, Any]:
    from refinery.ops import runs

    return dict(runs.wait(ctx, run_id, until, **kw))


def runs_status(ctx: Any, run_id: str) -> dict[str, Any]:
    from refinery.ops import runs

    return dict(runs.status(ctx, run_id))


def label_verify(ctx: Any, run_id: str, **kw: Any) -> dict[str, Any]:
    from refinery.ops import labeling

    return dict(labeling.verify(ctx, run_id, **kw))


def label_wait(ctx: Any, job_id: str, timeout_s: int) -> dict[str, Any]:
    from refinery.ops import labeling

    return dict(labeling.wait_job(ctx, job_id, timeout_s))


def label_consolidate(ctx: Any, run_id: str) -> dict[str, Any]:
    from refinery.ops import labeling

    return dict(labeling.consolidate(ctx, run_id))


def review_approve(ctx: Any, run_id: str, by: str) -> dict[str, Any]:
    from refinery.ops import review

    return dict(review.approve(ctx, run_id, by))


def infra_status(ctx: Any) -> dict[str, Any]:
    from refinery.ops import infra

    return dict(infra.status(ctx))
