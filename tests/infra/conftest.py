from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INFRA = ROOT / "infra"
STACKS = [
    "core",
    "observability",
    "ingestion",
    "labeling",
    "training",
    "analytics",
]  # CLI apply order
