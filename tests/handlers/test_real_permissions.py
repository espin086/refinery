"""Handlers under the control-table permissions a real account enforces (issue #20).

moto does not evaluate IAM, so a handler that read `SUP#<supplier>` items with the function's
own credentials passed every test and failed on AWS. The guard here applies the two leading-key
conditions from the Terraform: function roles reach `TOKEN#`, `SHARE#` and `BUYER#` items only
(`infra/modules/stage_function/main.tf`), and the per-supplier data role reaches
`SUP#<its supplier>` only (`infra/stacks/core/iam_data.tf`).
"""

import hashlib
import time
from contextlib import contextmanager

import boto3
import pytest
from botocore.exceptions import ClientError

from refinery.aws.control import Control
from refinery.handlers import _common as common
from refinery.handlers import deidentify, finalize, gate, link_broker, parse, start_run
from tests.aws import helpers as h
from tests.handlers.test_link_broker import MIB5, jcall, put
from tests.handlers.test_pipeline_handlers import _sfn, _sqs_event, _stub, ev, rows

FUNCTION_PREFIXES = ("TOKEN#", "SHARE#", "BUYER#")


class SupplierSession(boto3.Session):
    """Stands in for the session `sts:AssumeRole` returns with a supplier_id session tag."""

    supplier_id = ""


def _leading_key(op: str, kw: dict) -> str:
    if op == "put_item":
        return str(kw["Item"]["pk"])
    if op == "query":
        stack = [kw["KeyConditionExpression"]]
        while stack:
            cond = stack.pop()
            values = cond.get_expression()["values"]
            if getattr(values[0], "name", None) == "pk":
                return str(values[1])
            stack.extend(v for v in values if hasattr(v, "get_expression"))
        raise AssertionError("query without a partition key")
    return str(kw["Key"]["pk"])


class GuardedTable:
    OPS = frozenset({"get_item", "put_item", "update_item", "delete_item", "query"})

    def __init__(self, table, allowed):
        self._table, self._allowed = table, allowed

    def __getattr__(self, name):
        attr = getattr(self._table, name)
        if name == "scan":
            raise AssertionError("no role in the pipeline may scan the control table")
        if name not in self.OPS:
            return attr

        def call(**kw):
            pk = _leading_key(name, kw)
            if not self._allowed(pk):
                raise ClientError(
                    {"Error": {"Code": "AccessDeniedException", "Message": f"leading key {pk}"}},
                    name,
                )
            return attr(**kw)

        return call


@pytest.fixture
def real_permissions(monkeypatch):
    """Returns a context manager; inside it every new Control obeys the role it was built with."""

    @contextmanager
    def active():
        def fake_session_for(supplier_id, run_id, settings):
            s = SupplierSession(region_name=settings.region)
            s.supplier_id = supplier_id
            return s

        orig_init = Control.__init__

        def init(self, settings, session=None):
            orig_init(self, settings, session)
            if isinstance(session, SupplierSession):
                own = f"SUP#{session.supplier_id}"
                self.table = GuardedTable(self.table, lambda pk: pk == own)
            else:
                self.table = GuardedTable(self.table, lambda pk: pk.startswith(FUNCTION_PREFIXES))

        with monkeypatch.context() as m:
            m.setattr(common, "session_for", fake_session_for)
            m.setattr(Control, "__init__", init)
            yield

    return active


def test_function_credentials_cannot_read_supplier_items(env, real_permissions):
    control = Control(env)
    sid = h.create_supplier(env, control)
    with real_permissions():
        with pytest.raises(ClientError) as e:
            Control(env).get_supplier(sid)
        assert e.value.response["Error"]["Code"] == "AccessDeniedException"
        assert common.tenant_control(sid, h.nid("run"), env).get_supplier(sid)["supplier_id"] == sid
        with pytest.raises(ClientError):  # supplier A's session never reaches supplier B
            common.tenant_control(h.nid("sup"), h.nid("run"), env).get_supplier(sid)


def test_upload_through_link_broker_with_real_permissions(env, monkeypatch, real_permissions):
    monkeypatch.setenv("REFINERY_PART_SIZE", str(MIB5))
    control = Control(env)
    sid = h.create_supplier(env, control)
    run = h.add_run(control, sid)
    tok = control.create_token("upload", sid, run.run_id, int(time.time()) + 3600, 1, 20 * MIB5)
    data = b"x" * 100
    with real_permissions():
        code, s = jcall("POST", f"/u/{tok}/start", {"name": "data.jsonl", "size": len(data)})
        assert code == 200
        code, p = jcall(
            "POST", f"/u/{tok}/part", {"uploadId": s["uploadId"], "key": s["key"], "partNumber": 1}
        )
        assert code == 200
        put(p["url"], data)
        body = {"uploadId": s["uploadId"], "key": s["key"], "parts": [1]}
        assert jcall("POST", f"/u/{tok}/complete", body)[0] == 200
        sha = hashlib.sha256(data).hexdigest()
        files = {"files": [{"name": "data.jsonl", "bytes": len(data), "sha256": sha}]}
        assert jcall("POST", f"/u/{tok}/finish", files)[0] == 200
    assert any(a["action"] == "upload-finished" for a in control.list_audit(sid))


def test_pipeline_stages_with_real_permissions(env, monkeypatch, real_permissions):
    control = Control(env)
    sid = h.create_supplier(env, control)
    h.add_grant(control, sid)
    rid = h.add_run(control, sid).run_id
    _sfn(env, monkeypatch)
    _stub(monkeypatch, {"Jane Doe": "PERSON"})
    h.write_upload(env, sid, rid, rows())
    with real_permissions():
        assert start_run.handler(_sqs_event(sid, rid))["results"] == [{"started": rid}]
        p = parse.handler(ev(sid, rid))
        assert p["records"] == 3
        for i in p["shards"]:
            deidentify.handler(ev(sid, rid, shard=i))
        g = gate.handler(ev(sid, rid))
        assert g["passed"] is True and g["recall"] == 1.0
        out = finalize.handler(ev(sid, rid, mode="ready", gate=g))
        assert out["status"] == "prelabeled"
    assert control.get_run(sid, rid).status == "prelabeled"


def test_link_broker_logs_the_aws_error_code(env, monkeypatch):
    control = Control(env)
    sid = h.create_supplier(env, control)
    run = h.add_run(control, sid)
    tok = control.create_token("upload", sid, run.run_id, int(time.time()) + 3600, 1, 1000)

    def denied(self, t):
        raise ClientError({"Error": {"Code": "AccessDeniedException"}}, "GetItem")

    logged = []
    monkeypatch.setattr(link_broker.Broker, "_kms", denied)
    monkeypatch.setattr(link_broker.c, "log", lambda event, **f: logged.append((event, f)))
    assert jcall("POST", f"/u/{tok}/start", {"name": "data.jsonl", "size": 10})[0] == 404
    event, fields = logged[-1]
    assert event == "link_broker.error"
    assert fields["code"] == "AccessDeniedException" and fields["operation"] == "GetItem"


def test_error_fields_without_an_aws_response():
    assert common.error_fields(ValueError("x")) == {"error": "ValueError"}
