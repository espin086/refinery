"""An open GLiNER model as a detector, and as a cross-check on another detector.

GLiNER models take the entity types to look for at run time, in plain words. Two uses here:

- `GlinerDetector` finds entities on its own.
- `CrossCheckedDetector` keeps another detector's entity only where the model also found
  something, which removes much of that detector's over-replacement, and adds the model's own
  finds for the types nothing else catches (sensitive attributes, organizations, identifier
  formats). Measured in docs/reports/2026-11-22-second-scan-comparison.md (issue #27).

`gliner` and `torch` are imported when the model is first loaded, so this module is safe to
import where they are not installed.
"""

from __future__ import annotations

import importlib
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from refinery.core.models import Entity

# Plain-word label -> (canonical type, weak). Weak types are the ones the Comprehend scans miss;
# the cross-check adds the model's own finds for those and for nothing else.
LABELS: dict[str, tuple[str, bool]] = {
    "person": ("PERSON", False),
    "organization": ("ORGANIZATION", True),
    "company": ("ORGANIZATION", True),
    "address": ("ADDRESS", False),
    "location": ("ADDRESS", False),
    "date": ("DATE", False),
    "email": ("EMAIL", False),
    "phone number": ("PHONE", False),
    "medical record number": ("ACCOUNT_NUMBER", True),
    "employee id": ("ACCOUNT_NUMBER", True),
    "customer id": ("ACCOUNT_NUMBER", True),
    "health plan beneficiary number": ("ACCOUNT_NUMBER", True),
    "biometric identifier": ("ACCOUNT_NUMBER", True),
    "device identifier": ("ACCOUNT_NUMBER", True),
    "certificate or license number": ("ACCOUNT_NUMBER", True),
    "account number": ("ACCOUNT_NUMBER", False),
    "unique identifier": ("ACCOUNT_NUMBER", True),
    "http cookie": ("SECRET", True),
    "api key": ("SECRET", True),
    "password": ("SECRET", False),
    "username": ("USERNAME", False),
    "race or ethnicity": ("SENSITIVE_ATTRIBUTE", True),
    "religious belief": ("SENSITIVE_ATTRIBUTE", True),
    "political view": ("SENSITIVE_ATTRIBUTE", True),
    "sexual orientation": ("SENSITIVE_ATTRIBUTE", True),
    "age": ("AGE", True),
}
_WORD = re.compile(r"\S+")


class Detector(Protocol):
    name: str

    def detect(self, texts: Sequence[str]) -> list[list[Entity]]: ...


def pieces(text: str, words: int, max_chars: int = 900) -> list[tuple[int, str]]:
    """(character offset, piece), each at most `words` words and `max_chars` characters.

    The model's memory and time grow with the number of tokens in a piece, and a log line or
    an encoded token is one "word" that can hold hundreds of them. So a piece is closed on
    either limit, and a single word longer than `max_chars` is cut.
    """
    out: list[tuple[int, str]] = []
    start = end = -1
    count = 0
    for m in _WORD.finditer(text):
        s, e = m.start(), m.end()
        while e - s > max_chars:  # one oversized word: emit it in slices
            if count:
                out.append((start, text[start:end]))
                count = 0
            out.append((s, text[s : s + max_chars]))
            s += max_chars
        if count and (count >= words or e - start > max_chars):
            out.append((start, text[start:end]))
            count = 0
        if not count:
            start = s
        end = e
        count += 1
    if count:
        out.append((start, text[start:end]))
    return out


def load_model(model_dir: str | Path) -> Any:
    """Load a GLiNER model from a local folder. Never reaches the network."""
    path = Path(model_dir)
    if not (path / "gliner_config.json").is_file():
        raise FileNotFoundError(f"no GLiNER model in {path}")
    gliner = importlib.import_module("gliner")  # heavy and optional; only where the model runs
    return gliner.GLiNER.from_pretrained(str(path), local_files_only=True).eval()


class GlinerDetector:
    name = "gliner"

    def __init__(
        self,
        model: Any = None,
        model_dir: str | Path | None = None,
        threshold: float = 0.3,
        batch_size: int = 2,
        words: int = 120,
    ) -> None:
        if model is None and model_dir is None:
            raise ValueError("give a loaded model or the folder that holds one")
        self._model, self._model_dir = model, model_dir
        self.threshold, self.batch_size, self.words = threshold, batch_size, words

    @property
    def model(self) -> Any:
        if self._model is None:
            self._model = load_model(self._model_dir)  # type: ignore[arg-type]
        return self._model

    def found(self, texts: Sequence[str]) -> list[list[tuple[int, int, str, float]]]:
        """Per text: (start, end, label, score) for every find at or above the threshold."""
        work = [(i, off, p) for i, t in enumerate(texts) for off, p in pieces(t, self.words)]
        work.sort(key=lambda w: len(w[2]))  # similar lengths per batch
        out: list[list[tuple[int, int, str, float]]] = [[] for _ in texts]
        labels = list(LABELS)
        for b in range(0, len(work), self.batch_size):
            batch = work[b : b + self.batch_size]
            results = self.model.batch_predict_entities(
                [w[2] for w in batch], labels, threshold=self.threshold, flat_ner=True
            )
            for (i, off, _), ents in zip(batch, results, strict=True):
                out[i].extend(
                    (off + e["start"], off + e["end"], str(e["label"]), float(e["score"]))
                    for e in ents
                    if e["label"] in LABELS and e["end"] > e["start"]
                )
        return out

    def _entity(self, start: int, end: int, label: str, score: float, name: str) -> Entity:
        return Entity(start=start, end=end, type=LABELS[label][0], score=score, detector=name)

    def detect(self, texts: Sequence[str]) -> list[list[Entity]]:
        return [[self._entity(*f, self.name) for f in per] for per in self.found(texts)]


class CrossCheckedDetector:
    """`primary`'s entities the model agrees with, plus the model's own weak-type finds."""

    def __init__(self, primary: Detector, checker: GlinerDetector, add_threshold: float = 0.5):
        self.primary, self.checker, self.add_threshold = primary, checker, add_threshold
        self.name = f"{primary.name}+{checker.name}"

    def detect(self, texts: Sequence[str]) -> list[list[Entity]]:
        proposed = self.primary.detect(texts)
        found = self.checker.found(texts)
        out: list[list[Entity]] = []
        for ents, model_finds in zip(proposed, found, strict=True):
            kept = [e for e in ents if any(s < e.end and x > e.start for s, x, _, _ in model_finds)]
            added = [
                self.checker._entity(s, x, label, score, self.name)
                for s, x, label, score in model_finds
                if LABELS[label][1] and score >= self.add_threshold
            ]
            out.append(kept + added)
        return out
