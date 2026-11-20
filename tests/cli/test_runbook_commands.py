"""Every `refinery ...` command shown in a runbook code block exists in the CLI, with its flags."""

from __future__ import annotations

import shlex
from pathlib import Path

import pytest
import typer.main

from refinery.cli.main import app

RUNBOOKS = Path(__file__).resolve().parents[2] / "docs" / "runbooks"
ML_GROUPS = {"model", "train", "fireworks", "eval", "report", "poc"}
SEPARATORS = {"&&", "||", ";", "|"}

ROOT = typer.main.get_command(app)


def _segments(tokens: list[str]) -> list[list[str]]:
    out: list[list[str]] = [[]]
    for t in tokens:
        if t in SEPARATORS:
            out.append([])
        else:
            out[-1].append(t)
    return out


def runbook_commands() -> list[tuple[str, list[str]]]:
    found: list[tuple[str, list[str]]] = []
    for md in sorted(RUNBOOKS.glob("*.md")):
        in_block, buf = False, ""
        for line in md.read_text().splitlines():
            if line.lstrip().startswith("```"):
                in_block, buf = not in_block, ""
                continue
            if not in_block:
                continue
            text = line.strip()
            buf += text.removesuffix("\\") + " "
            if text.endswith("\\"):
                continue
            tokens = shlex.split(buf, comments=True)
            buf = ""
            for seg in _segments(tokens):
                if seg and seg[0] in {"refinery", ".venv/bin/refinery"}:
                    found.append((md.name, seg))
    return found


COMMANDS = runbook_commands()


def _options(cmd) -> dict:
    """Option string -> parameter. (Typer 0.29 ships its own click, so this duck-types.)"""
    table: dict = {}
    for p in cmd.params:
        if hasattr(p, "opts"):
            for o in [*p.opts, *getattr(p, "secondary_opts", [])]:
                table[o] = p
    return table


def _is_group(cmd) -> bool:
    return hasattr(cmd, "commands")


def check(tokens: list[str]) -> str | None:
    """None when the command is valid; otherwise what is wrong."""
    cmd = ROOT
    i = 1
    path = ["refinery"]
    while True:
        opts = _options(cmd)
        # options of this level may come before the next sub-command word
        while i < len(tokens) and tokens[i].startswith("-"):
            name = tokens[i].split("=", 1)[0]
            if name == "--":
                return None
            if name not in opts:
                return f"{' '.join(path)}: unknown option {name}"
            i += 1 if ("=" in tokens[i] or opts[name].is_flag) else 2
        if not _is_group(cmd) or i >= len(tokens):
            break
        word = tokens[i]
        if word not in cmd.commands:
            return f"{' '.join(path)}: no command {word!r}"
        cmd = cmd.commands[word]
        path.append(word)
        i += 1
    # leaf command: flags after it
    opts = _options(cmd)
    while i < len(tokens):
        t = tokens[i]
        if t == "--":
            return None
        if t.startswith("-") and len(t) > 1 and not t[1].isdigit():
            name = t.split("=", 1)[0]
            if name not in opts:
                return f"{' '.join(path)}: unknown option {name}"
            i += 1 if ("=" in t or opts[name].is_flag) else 2
        else:
            i += 1
    return None


def _is_skippable(tokens: list[str]) -> bool:
    """Commands of the machine-learning half, when that half is not importable yet."""
    group = next((t for t in tokens[1:] if not t.startswith("-")), None)
    return group in ML_GROUPS and group not in ROOT.commands


def test_runbooks_contain_commands():
    assert len(COMMANDS) > 40
    assert len({name for name, _ in COMMANDS}) >= 8  # most runbooks show commands


@pytest.mark.parametrize(
    "runbook, tokens", COMMANDS, ids=[f"{n}:{' '.join(t)[:70]}" for n, t in COMMANDS]
)
def test_runbook_command_exists(runbook, tokens):
    if _is_skippable(tokens):
        pytest.skip("machine-learning command group not importable yet")
    problem = check(tokens)
    assert problem is None, f"{runbook}: {problem}\n  {' '.join(tokens)}"


def test_the_parser_notices_a_bad_command():
    assert check(["refinery", "infra", "up", "all", "--nope"]) is not None
    assert check(["refinery", "infra", "sideways"]) is not None
    assert (
        check(["refinery", "dataset", "export", "x@y", "--profile", "fireworks", "--dest", "d"])
        is None
    )
    assert check(["refinery", "aws", "--", "s3", "ls"]) is None
    assert check(["refinery", "--version"]) is None


def test_dataset_versions_in_runbooks_are_valid():
    import re

    from refinery.core.publish import is_valid_version

    seen = 0
    for runbook, tokens in COMMANDS:
        for i, t in enumerate(tokens):
            m = re.search(r"@(\d{4}\.\d{2}\.\d+)$", t)
            version = (
                m.group(1)
                if m
                else (tokens[i + 1] if t == "--version" and i + 1 < len(tokens) else None)
            )
            if version:
                seen += 1
                assert is_valid_version(version), (
                    f"{runbook}: {version} is not a valid dataset version"
                )
    assert seen >= 5
