"""Shared resolver for the operator-owned Paper risk/cost configuration.

The override must remain inside DATA_ROOT and must not traverse symlink
components. This keeps the Mother cost evaluator, Paper runtime and outcome
projector on the same configuration identity and trust boundary.
"""
from __future__ import annotations

from pathlib import Path


def resolve_paper_config_path(
    raw: str | None,
    *,
    data_root: str | Path,
    code_root: str | Path,
) -> Path:
    """Resolve the immutable default or a safe operator-owned override."""
    if not raw:
        return Path(code_root) / "forward/paper_risk_context_v1.json"

    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        raise ValueError("PAPER_CONFIG_OVERRIDE_MUST_BE_ABSOLUTE")

    root = Path(data_root).expanduser().resolve(strict=False)
    try:
        candidate.resolve(strict=False).relative_to(root)
    except ValueError as exc:
        raise ValueError("PAPER_CONFIG_OVERRIDE_OUTSIDE_DATA_ROOT") from exc

    for component in (candidate, *candidate.parents):
        if component.is_symlink():
            raise ValueError("PAPER_CONFIG_OVERRIDE_SYMLINK_FORBIDDEN")

    if candidate.exists() and not candidate.is_file():
        raise ValueError("PAPER_CONFIG_OVERRIDE_NOT_REGULAR_FILE")
    return candidate
