"""Context shared by every ops function: stage settings, AWS session, deployed config."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import boto3

from refinery.config import CONFIG_DIR, Settings


@dataclass
class StageSettings:
    """What the operator chose for a stage; remembered between commands."""

    stage: str
    profile: str | None = None
    region: str = "us-west-2"
    account_id: str | None = None
    prelabel_model_id: str = ""
    alert_email: str = ""
    labeler_emails: list[str] = field(default_factory=list)
    budget_usd: float = 100.0
    protected: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    def path(stage: str, base: Path = CONFIG_DIR) -> Path:
        return base / f"{stage}.settings.json"

    @classmethod
    def load(cls, stage: str, base: Path = CONFIG_DIR) -> StageSettings:
        p = cls.path(stage, base)
        if not p.exists():
            return cls(stage=stage)
        return cls(**json.loads(p.read_text()))

    def save(self, base: Path = CONFIG_DIR) -> Path:
        base.mkdir(parents=True, exist_ok=True)
        p = self.path(self.stage, base)
        p.write_text(json.dumps(self.__dict__, indent=2, sort_keys=True))
        p.chmod(0o600)
        return p


@dataclass
class Context:
    stage: str
    stage_settings: StageSettings
    session: boto3.Session
    config_dir: Path = CONFIG_DIR
    _settings: Settings | None = None
    json_output: bool = False
    assume_yes: bool = False
    dry_run: bool = False

    @property
    def settings(self) -> Settings:
        """Deployed resource names; raises if nothing is deployed for this stage."""
        if self._settings is None:
            self._settings = Settings.load(self.stage, self.config_dir / f"{self.stage}.json")
        return self._settings

    def reload(self) -> None:
        self._settings = None

    @property
    def outputs_path(self) -> Path:
        return self.config_dir / f"{self.stage}.json"


def make_context(
    stage: str = "poc",
    profile: str | None = None,
    region: str | None = None,
    config_dir: Path = CONFIG_DIR,
    **flags: Any,
) -> Context:
    ss = StageSettings.load(stage, config_dir)
    prof = profile or ss.profile
    reg = region or ss.region
    session = (
        boto3.Session(profile_name=prof, region_name=reg)
        if prof
        else boto3.Session(region_name=reg)
    )
    return Context(stage=stage, stage_settings=ss, session=session, config_dir=config_dir, **flags)
