import base64
import hashlib

import boto3
import pytest
import requests
from botocore.exceptions import ClientError

from refinery.aws import comprehend, keys_kms, tenant
from refinery.aws.comprehend import ComprehendDetector, chunk_text
from refinery.aws.storage import Storage
from refinery.core.keys import Zone
from tests.aws import helpers as h


def test_storage_basic(env):
    st = Storage(env)
    st.put_bytes(Zone.CLEAN, "a/b", b"hi")
    assert st.get_bytes(Zone.CLEAN, "a/b") == b"hi" and st.exists(Zone.CLEAN, "a/b")
    assert not st.exists(Zone.CLEAN, "a/nope")
    st.put_json(Zone.CLEAN, "j", {"x": 1})
    assert st.get_json(Zone.CLEAN, "j") == {"x": 1}
    st.put_jsonl_gz(Zone.CLEAN, "p/1.jsonl.gz", [{"a": 1}, {"a": 2}])
    st.put_jsonl_gz(Zone.CLEAN, "p/2.jsonl.gz", [{"a": 3}])
    assert st.get_jsonl_gz(Zone.CLEAN, "p/1.jsonl.gz") == [{"a": 1}, {"a": 2}]
    assert st.list_keys(Zone.CLEAN, "p/") == ["p/1.jsonl.gz", "p/2.jsonl.gz"]
    assert st.delete_prefix(Zone.CLEAN, "p/") == 2
    assert st.list_keys(Zone.CLEAN, "p/") == []


def test_storage_kms_encryption(env):
    arn = keys_kms.create_supplier_key("sup_x", env)
    st = Storage(env)
    st.put_bytes(Zone.QUARANTINE, "k", b"x", arn)
    head = st.head(Zone.QUARANTINE, "k")
    assert head["ServerSideEncryption"] == "aws:kms" and head["SSEKMSKeyId"] == arn


def test_multipart_roundtrip_and_presign(env):
    st = Storage(env)
    arn = keys_kms.create_supplier_key("sup_x", env)
    uid = st.create_multipart(Zone.QUARANTINE, "up/f.bin", arn)
    p1, p2 = b"a" * (5 * 1024 * 1024), b"tail"
    for n, data in ((1, p1), (2, p2)):
        url = st.presign_part(Zone.QUARANTINE, "up/f.bin", uid, n)
        assert "X-Amz-Signature" in url or "Signature" in url
        # moto mock intercepts requests through responses/botocore, so send via boto directly
        st.s3.upload_part(
            Bucket=env.bucket("quarantine"), Key="up/f.bin", UploadId=uid, PartNumber=n, Body=data
        )
    parts = st.list_parts(Zone.QUARANTINE, "up/f.bin", uid)
    assert [p["PartNumber"] for p in parts] == [1, 2]
    st.complete_multipart(Zone.QUARANTINE, "up/f.bin", uid, parts)
    assert st.get_bytes(Zone.QUARANTINE, "up/f.bin") == p1 + p2
    assert "up/f.bin" in st.presign_get(Zone.QUARANTINE, "up/f.bin", filename="f.bin")
    _ = (hashlib, requests)


def test_keys_kms_roundtrip(env):
    arn = keys_kms.create_supplier_key("sup_abc", env)
    kms = boto3.client("kms", region_name=h.REGION)
    assert kms.list_aliases()["Aliases"][0]["AliasName"] == "alias/refinery-test-sup_abc"
    tags = kms.list_resource_tags(KeyId=arn)["Tags"]
    assert {"TagKey": "refinery:supplier_id", "TagValue": "sup_abc"} in tags
    sess = boto3.Session(region_name=h.REGION)
    plain, ct = keys_kms.new_secret(arn, sess)
    assert len(plain) == 32 and base64.b64decode(ct)
    assert keys_kms.decrypt_secret(ct, sess) == plain
    keys_kms.schedule_deletion(arn, 7)
    assert kms.describe_key(KeyId=arn)["KeyMetadata"]["KeyState"] == "PendingDeletion"


def test_session_for_default_and_assume(env):
    s = tenant.session_for(h.nid("sup"), h.nid("run"), env)
    assert s.region_name == h.REGION
    with pytest.raises(ValueError):
        tenant.session_for("bad", h.nid("run"), env)
    iam = boto3.client("iam", region_name=h.REGION)
    role = iam.create_role(RoleName="data", AssumeRolePolicyDocument="{}")["Role"]["Arn"]
    settings = h.make_settings(data_role_arn=role)
    sid = h.nid("sup")
    a = tenant.session_for(sid, h.nid("run"), settings)
    b = tenant.session_for(sid, h.nid("run"), settings)
    assert a is b  # cached
    assert a.get_credentials().access_key != "testing"
    assert tenant.session_for(h.nid("sup"), h.nid("run"), settings) is not a


class StubClient:
    def __init__(self, fail_first=0):
        self.calls, self.fail_first = [], fail_first

    def detect_pii_entities(self, Text, LanguageCode):  # noqa: N803
        self.calls.append(Text)
        if self.fail_first:
            self.fail_first -= 1
            raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "x"}}, "op")
        i = Text.find("Jane")
        ents = (
            [{"Score": 0.99, "Type": "NAME", "BeginOffset": i, "EndOffset": i + 4}]
            if i >= 0
            else []
        )
        return {"Entities": ents}


def test_comprehend_maps_and_retries():
    stub = StubClient(fail_first=2)
    d = ComprehendDetector(client=stub, sleep=lambda s: None)
    out = d.detect(["hello Jane", "none", ""])
    assert out[0][0].type == "PERSON" and (out[0][0].start, out[0][0].end) == (6, 10)
    assert out[0][0].detector == "comprehend" and out[1] == [] and out[2] == []


def test_comprehend_raises_on_other_errors():
    class Bad:
        def detect_pii_entities(self, **kw):
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": "x"}}, "op")

    with pytest.raises(ClientError):
        ComprehendDetector(client=Bad(), sleep=lambda s: None).detect(["x"])


def test_comprehend_chunks_long_text_with_offsets():
    text = ("word " * 30000) + "Jane " + ("word " * 5000)  # > 100,000 bytes
    assert len(text.encode()) > comprehend.MAX_BYTES
    chunks = chunk_text(text)
    assert len(chunks) > 1 and "".join(p for _, p in chunks) == text
    assert all(len(p.encode()) <= 90_000 for _, p in chunks)
    stub = StubClient()
    ents = ComprehendDetector(client=stub).detect([text])[0]
    assert len(ents) == 1 and text[ents[0].start : ents[0].end] == "Jane"
    assert max(len(c.encode()) for c in stub.calls) <= comprehend.MAX_BYTES


class EntityStub:
    """DetectEntities answers for one fixed sentence."""

    TEXT = "Jane of Acme Corp in Austin, ref MRN-3456789, bought a laptop for work on Monday"

    def __init__(self):
        self.calls = []

    def detect_entities(self, **kw):
        text = kw["Text"]
        self.calls.append(text)

        def ent(kind, value):
            i = text.find(value)
            return {"Score": 0.9, "Type": kind, "BeginOffset": i, "EndOffset": i + len(value)}

        if text != self.TEXT:
            return {"Entities": []}
        return {
            "Entities": [
                ent("PERSON", "Jane"),
                ent("ORGANIZATION", "Acme Corp"),
                ent("LOCATION", "Austin"),
                ent("OTHER", "MRN-3456789"),
                ent("COMMERCIAL_ITEM", "laptop"),
                ent("OTHER", "work"),
                ent("DATE", "Monday"),
            ]
        }


def test_entity_detector_keeps_identifying_types_and_digit_bearing_other():
    # Issue #25: organizations and identifier formats come from general entity detection.
    stub = EntityStub()
    d = comprehend.ComprehendEntityDetector(client=stub, sleep=lambda s: None)
    out = d.detect([EntityStub.TEXT])[0]
    found = {EntityStub.TEXT[e.start : e.end]: e.type for e in out}
    assert found == {
        "Jane": "PERSON",
        "Acme Corp": "ORGANIZATION",
        "Austin": "ADDRESS",
        "MRN-3456789": "ACCOUNT_NUMBER",
        "Monday": "DATE",
    }  # the product name and the plain word tagged OTHER stay in the text
    assert {e.detector for e in out} == {"comprehend-entities"}


def test_entity_detector_retries_throttling():
    class Throttled(EntityStub):
        fail = 2

        def detect_entities(self, **kw):
            if self.fail:
                self.fail -= 1
                raise ClientError({"Error": {"Code": "ThrottlingException", "Message": "x"}}, "op")
            return super().detect_entities(**kw)

    d = comprehend.ComprehendEntityDetector(client=Throttled(), sleep=lambda s: None)
    assert len(d.detect([EntityStub.TEXT])[0]) == 5
