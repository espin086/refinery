"""`refinery analytics` through Typer: the group exists and refusals exit one."""

from refinery.ops import analytics as ops_analytics


def test_analytics_group_and_commands_exist(run_cli):
    assert "analytics" in run_cli("--help").output
    out = run_cli("analytics", "--help").output
    for name in ("sync", "queries", "query"):
        assert name in out


def test_sync_before_the_stack_is_up_is_refused(run_cli, deployed):
    r = run_cli("--stage", "test", "analytics", "sync")
    assert r.exit_code == 1 and "infra up analytics" in r.output


def test_query_passes_options_and_fails_when_the_query_fails(run_cli, deployed, monkeypatch):
    seen = {}

    def fake(ctx, **kw):
        seen.update(kw)
        return {"state": "FAILED", "ok": False, "reason": "Bytes scanned limit was exceeded"}

    monkeypatch.setattr(ops_analytics, "query", fake)
    r = run_cli("--stage", "test", "--json", "analytics", "query", "--name", "pipeline-status")
    assert r.exit_code == 1 and "limit was exceeded" in r.output
    assert seen == {"sql": None, "name": "pipeline-status", "timeout_s": 300}
    monkeypatch.setattr(ops_analytics, "sync", lambda ctx: {"database": "refinery_test"})
    monkeypatch.setattr(ops_analytics, "queries", lambda ctx: {"queries": []})
    assert run_cli("--stage", "test", "analytics", "sync").exit_code == 0
    assert run_cli("--stage", "test", "analytics", "queries").exit_code == 0
