"""terraform fmt / init / validate over bootstrap and every stack."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from .conftest import INFRA, STACKS

pytestmark = pytest.mark.skipif(shutil.which("terraform") is None, reason="terraform not installed")

DIRS = ["bootstrap", *[f"stacks/{s}" for s in STACKS]]


def run(args, cwd):
    return subprocess.run(["terraform", *args], cwd=cwd, capture_output=True, text=True)


def test_fmt():
    result = run(["fmt", "-check", "-recursive", "-diff"], INFRA)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.network
@pytest.mark.parametrize("directory", DIRS)
def test_init_and_validate(directory):
    cwd = INFRA / directory
    init = run(["init", "-backend=false", "-input=false", "-no-color"], cwd)
    assert init.returncode == 0, init.stdout + init.stderr
    result = run(["validate", "-json"], cwd)
    report = json.loads(result.stdout)
    assert report["valid"], report.get("diagnostics")


def test_state_machine_template_renders_to_json():
    """The ASL file is a template; with placeholders filled it must be valid JSON."""
    import re

    text = (INFRA / "statemachine" / "pipeline.asl.json").read_text()
    names = set(re.findall(r"\$\{(\w+)\}", text))
    assert names == {
        "parse_arn",
        "deidentify_arn",
        "gate_arn",
        "prelabel_arn",
        "finalize_arn",
        "concurrency",
    }
    rendered = re.sub(
        r"\$\{(\w+)\}",
        lambda m: "20" if m[1] == "concurrency" else "arn:aws:lambda:x:1:function:f",
        text,
    )
    doc = json.loads(rendered)
    states = doc["States"]
    assert doc["StartAt"] == "Defaults"
    for needed in [
        "Parse",
        "Deidentify",
        "Gate",
        "Passed",
        "Prelabel",
        "FinalizeReady",
        "FinalizeHeld",
        "FinalizeFailed",
        "Failed",
    ]:
        assert needed in states
    for name, state in states.items():
        for key in ("Next", "Default"):
            if key in state:
                assert state[key] in states, (name, key)
        for catch in state.get("Catch", []):
            assert catch["Next"] in states
