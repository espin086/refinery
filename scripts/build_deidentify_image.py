#!/usr/bin/env python3
"""Build the deidentify container image and push it to the stage's ECR repository.

    python scripts/build_deidentify_image.py --repository <ECR repository URL> [--profile P]

The repository is created by the ingestion stack (output `deidentify_repository_url`). Prints the
image URI with its digest; set that as `deidentify_image_uri` for the stage and run
`refinery infra up ingestion`. Needs Docker and the AWS CLI.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / "infra" / "images" / "deidentify" / "Dockerfile"


def run(cmd: list[str], **kw: object) -> subprocess.CompletedProcess[str]:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, check=True, text=True, **kw)  # type: ignore[call-overload]  # noqa: S603


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--repository", required=True, help="<account>.dkr.ecr.<region>.amazonaws.com/<name>"
    )
    ap.add_argument("--tag", default="latest")
    ap.add_argument("--profile")
    ap.add_argument("--no-push", action="store_true", help="build only")
    a = ap.parse_args(argv)

    registry = a.repository.split("/", 1)[0]
    region = registry.split(".")[3]
    image = f"{a.repository}:{a.tag}"
    # Lambda accepts single-platform images without provenance attestations.
    run(["docker", "build", "--platform", "linux/arm64", "--provenance=false",
         "-f", str(DOCKERFILE), "-t", image, str(ROOT)])  # fmt: skip
    if a.no_push:
        return 0
    aws = ["aws", "ecr", "get-login-password", "--region", region]
    if a.profile:
        aws += ["--profile", a.profile]
    password = run(aws, capture_output=True).stdout
    run(["docker", "login", "--username", "AWS", "--password-stdin", registry], input=password)
    run(["docker", "push", image])
    digest = run(
        ["docker", "inspect", "--format", "{{index .RepoDigests 0}}", image], capture_output=True
    ).stdout.strip()
    print(f"image: {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
