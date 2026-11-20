"""Shared test helpers for the labeling and training adapters."""

from __future__ import annotations

from typing import Any

import boto3
from botocore.stub import Stubber

REGION = "us-west-2"


def set_env(monkeypatch: Any) -> None:
    for k, v in {
        "AWS_ACCESS_KEY_ID": "test",
        "AWS_SECRET_ACCESS_KEY": "test",
        "AWS_DEFAULT_REGION": REGION,
        "AWS_REGION": REGION,
    }.items():
        monkeypatch.setenv(k, v)


class StubSession:
    """Looks like a boto3 Session; each service is a real client with an attached Stubber."""

    def __init__(self, services: tuple[str, ...] = (), real: Any = None) -> None:
        self._real = real or boto3.Session(region_name=REGION)
        self.clients: dict[str, Any] = {}
        self.stubbers: dict[str, Stubber] = {}
        for name in services:
            c = self._real.client(name)
            s = Stubber(c)
            s.activate()
            self.clients[name] = c
            self.stubbers[name] = s

    def client(self, name: str, **kw: Any) -> Any:
        return self.clients[name] if name in self.clients else self._real.client(name, **kw)
