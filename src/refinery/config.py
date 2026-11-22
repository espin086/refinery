"""Settings and resource naming. Adapter layer: reads env and files, never imported by core."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from refinery.core.keys import Zone

CONFIG_DIR = Path.home() / ".refinery"


@dataclass(frozen=True)
class Settings:
    stage: str
    account_id: str
    region: str
    table: str
    buckets: dict[str, str]
    data_role_arn: str = ""
    state_machine_arn: str = ""
    ner: str = "comprehend"
    recall_threshold: float = 0.99
    recall_gate: str = "record"
    prelabel_model_id: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def bucket(self, zone: Zone | str) -> str:
        return self.buckets[Zone(zone).value]

    @staticmethod
    def bucket_name(stage: str, zone: Zone | str, account_id: str, region: str) -> str:
        return f"refinery-{stage}-{Zone(zone).value}-{account_id}-{region}"

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        e = dict(os.environ if env is None else env)
        stage = e.get("REFINERY_STAGE", "poc")
        account = e.get("REFINERY_ACCOUNT_ID", "000000000000")
        region = e.get("REFINERY_REGION") or e.get("AWS_REGION", "us-west-2")
        buckets = {
            z.value: e.get(f"REFINERY_BUCKET_{z.name}", cls.bucket_name(stage, z, account, region))
            for z in Zone
        }
        return cls(
            stage=stage,
            account_id=account,
            region=region,
            table=e.get("REFINERY_TABLE", f"refinery-{stage}-control"),
            buckets=buckets,
            data_role_arn=e.get("REFINERY_DATA_ROLE_ARN", ""),
            state_machine_arn=e.get("REFINERY_STATE_MACHINE_ARN", ""),
            ner=e.get("REFINERY_NER", "comprehend"),
            recall_threshold=float(e.get("REFINERY_RECALL_THRESHOLD", "0.99")),
            recall_gate=e.get("REFINERY_RECALL_GATE", "record"),
            prelabel_model_id=e.get("REFINERY_PRELABEL_MODEL_ID", ""),
        )

    @classmethod
    def from_outputs(cls, outputs: dict[str, Any]) -> Settings:
        """Build from `terraform output -json` of infra/platform (values under ["value"])."""
        v = {
            k: (o["value"] if isinstance(o, dict) and "value" in o else o)
            for k, o in outputs.items()
        }
        return cls(
            stage=v["stage"],
            account_id=v["account_id"],
            region=v["region"],
            table=v["table"],
            buckets=v["buckets"],
            data_role_arn=v.get("data_role_arn", ""),
            state_machine_arn=v.get("state_machine_arn", ""),
            ner=v.get("ner", "comprehend"),
            recall_threshold=float(v.get("recall_threshold", 0.99)),
            recall_gate=v.get("recall_gate", "record"),
            prelabel_model_id=v.get("prelabel_model_id", ""),
            extra={
                k: x
                for k, x in v.items()
                if k not in {"stage", "account_id", "region", "table", "buckets"}
            },
        )

    @classmethod
    def load(cls, stage: str = "poc", path: Path | None = None) -> Settings:
        p = path or CONFIG_DIR / f"{stage}.json"
        if not p.exists():
            raise FileNotFoundError(f"{p} not found: run `refinery deploy` first or pass --config")
        return cls.from_outputs(json.loads(p.read_text()))
