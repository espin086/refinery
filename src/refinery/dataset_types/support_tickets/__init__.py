"""Support-ticket dataset type: customer issues, optionally with an agent reply."""

from __future__ import annotations

from refinery.dataset_types.registry import DatasetType, register
from refinery.dataset_types.support_tickets import exporter, labeling, parsers, policy

DATASET_TYPE = register(
    DatasetType(
        name="support-tickets",
        schema_version=1,
        parsers=parsers.PARSERS,
        get_texts=parsers.get_texts,
        set_texts=parsers.set_texts,
        policy=policy.POLICY,
        task=policy.TASK,
        categories=policy.CATEGORIES,
        prelabel_prompt=labeling.prelabel_prompt,
        parse_model_output=labeling.parse_model_output,
        gt_template=labeling.gt_template,
        excerpt=labeling.excerpt,
        export=exporter.export,
    )
)
