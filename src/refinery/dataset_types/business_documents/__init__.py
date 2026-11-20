"""Business-document dataset type: free-form documents, used for de-identification checks."""

from __future__ import annotations

from refinery.dataset_types.business_documents import exporter, labeling, parsers, policy
from refinery.dataset_types.registry import DatasetType, register

DATASET_TYPE = register(
    DatasetType(
        name="business-documents",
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
