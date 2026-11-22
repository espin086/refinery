"""The open-model detector and the cross-check, with a stub in place of the model (issue #27)."""

from __future__ import annotations

import pytest

from refinery.core.detectors.chain import normalize_type
from refinery.core.models import Entity
from refinery.dataset_types import registry
from refinery.detectors import gliner
from refinery.detectors.gliner import CrossCheckedDetector, GlinerDetector

TEXT = "Jane Doe of Acme Corp, ref MRN-3456789, is Mexican and bought a laptop on Monday"


class StubModel:
    """Answers like GLiNER.batch_predict_entities for one fixed sentence."""

    FINDS = (
        ("Jane Doe", "person", 0.95),
        ("Acme Corp", "organization", 0.90),
        ("MRN-3456789", "medical record number", 0.45),  # weak type, below the add threshold
        ("Mexican", "race or ethnicity", 0.80),
        ("laptop", "not a label we asked for", 0.99),
    )

    def __init__(self):
        self.calls = []

    def batch_predict_entities(self, texts, labels, threshold, flat_ner):
        self.calls.append((list(texts), list(labels), threshold))
        out = []
        for t in texts:
            ents = []
            for value, label, score in self.FINDS:
                i = t.find(value)
                if i >= 0 and score >= threshold:
                    ents.append({"start": i, "end": i + len(value), "label": label, "score": score})
            out.append(ents)
        return out


class Primary:
    """Stands in for the Comprehend entity scan: one right, one over-replacement."""

    name = "comprehend-entities"

    def detect(self, texts):
        out = []
        for t in texts:
            ents = []
            for value, kind in (("Acme Corp", "ORGANIZATION"), ("laptop", "ACCOUNT_NUMBER")):
                i = t.find(value)
                if i >= 0:
                    ents.append(Entity(start=i, end=i + len(value), type=kind, detector=self.name))
            out.append(ents)
        return out


def _by_text(ents):
    return {TEXT[e.start : e.end]: e.type for e in ents}


def test_detector_maps_labels_to_policy_types_and_drops_unknown_labels():
    d = GlinerDetector(model=StubModel())
    out = d.detect([TEXT, "nothing here"])
    assert _by_text(out[0]) == {
        "Jane Doe": "PERSON",
        "Acme Corp": "ORGANIZATION",
        "MRN-3456789": "ACCOUNT_NUMBER",
        "Mexican": "SENSITIVE_ATTRIBUTE",
    }
    assert out[1] == [] and {e.detector for e in out[0]} == {"gliner"}


def test_long_text_is_split_and_offsets_point_into_the_original():
    long = ("word " * 500) + TEXT
    stub = StubModel()
    out = GlinerDetector(model=stub, words=100).detect([long])[0]
    assert all(len(t.split()) <= 100 for call in stub.calls for t in call[0])
    assert {long[e.start : e.end] for e in out} >= {"Acme Corp", "Mexican"}


def test_cross_check_keeps_agreed_entities_and_adds_weak_types_only():
    d = CrossCheckedDetector(Primary(), GlinerDetector(model=StubModel()))
    found = _by_text(d.detect([TEXT])[0])
    assert found == {
        "Acme Corp": "ORGANIZATION",  # the scan found it and the model agrees (and adds it too)
        "Mexican": "SENSITIVE_ATTRIBUTE",  # the model's own find in a weak type
    }
    # "laptop": the scan's over-replacement, dropped because the model saw nothing there.
    # "Jane Doe": not a weak type, so the model does not add it by itself.
    # "MRN-3456789": a weak type but below the add threshold.
    assert d.name == "comprehend-entities+gliner"


def test_sensitive_attribute_is_a_replaceable_type_in_both_policies():
    for label in ("race_ethnicity", "religious_belief", "political_view", "sexuality"):
        assert normalize_type(label) == "SENSITIVE_ATTRIBUTE"
    for name in registry.names():
        assert "SENSITIVE_ATTRIBUTE" in registry.get(name).policy.replace_types


def test_model_is_loaded_from_a_local_folder_only(tmp_path):
    with pytest.raises(ValueError, match="loaded model or the folder"):
        GlinerDetector()
    with pytest.raises(FileNotFoundError, match="no GLiNER model"):
        gliner.load_model(tmp_path)


def test_pieces_are_bounded_by_words_and_by_characters():
    # Issue #27: a log line or an encoded token is one "word" with hundreds of model tokens,
    # which ran the function out of memory on AWS.
    text = "a b c d e " + "x" * 2500 + " tail words here"
    out = gliner.pieces(text, words=3, max_chars=1000)
    assert all(len(p) <= 1000 for _, p in out)
    assert all(text[off : off + len(p)] == p for off, p in out)  # offsets point into the text
    assert "".join(p for _, p in out).replace(" ", "") == text.replace(" ", "")  # nothing lost
    assert [p for _, p in out][:2] == ["a b c", "d e"]
    assert gliner.pieces("", 3) == [] and gliner.pieces("one", 3) == [(0, "one")]
