"""`refinery doctor`."""

from __future__ import annotations

from typing import Annotated, Any

import typer

from refinery.ops import doctor as ops_doctor
from refinery.ops.context import Context


def doctor(
    ctx: Context,
    prelabel_model: Annotated[
        str | None,
        typer.Option("--prelabel-model", help="Bedrock model id to test with a 1-token call."),
    ] = None,
) -> dict[str, Any]:
    """Check tools, identity, region, Bedrock, quotas, secrets and what is deployed."""
    return ops_doctor.run(ctx, prelabel_model)
