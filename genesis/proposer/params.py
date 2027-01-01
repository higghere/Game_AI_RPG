"""GENESIS Phase 4 Proposer Parameters Loader.

Loads and verifies the hash-pinned Phase 4 proposer specification.
Zero external dependencies (stdlib only).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict

DATA_DIR = Path(__file__).resolve().parent / "data"

# Canonical SHA-256 over json.dumps(data, indent=2, sort_keys=True) + "\n" (UTF-8, LF).
FROZEN_PROPOSER_PARAMS_V1_HASH: str = (
    "51156d13253c1f1091b82720f44ddfd057a88658c9e9c6f7c1295f14ad21089a"
)

_CACHED_PARAMS: Dict[str, Dict[str, Any]] = {}


def compute_canonical_params_hash(params_dict: Dict[str, Any]) -> str:
    """Compute SHA-256 over canonical JSON bytes (sort_keys, indent=2, LF, UTF-8)."""
    canonical = json.dumps(params_dict, indent=2, sort_keys=True).replace("\r\n", "\n") + "\n"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_proposer_params(version: str = "v1", verify_hash: bool = True) -> Dict[str, Any]:
    """Load, optionally hash-verify, and return the proposer parameters dictionary."""
    if verify_hash and version in _CACHED_PARAMS:
        return _CACHED_PARAMS[version]

    file_path = DATA_DIR / f"proposer_params_{version}.json"
    if not file_path.is_file():
        raise FileNotFoundError(f"Proposer parameter file not found: {file_path}")

    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if verify_hash:
        expected = FROZEN_PROPOSER_PARAMS_V1_HASH if version == "v1" else None
        computed = compute_canonical_params_hash(data)
        if expected is not None and computed != expected:
            raise ValueError(
                f"Proposer params {version} hash mismatch!\n"
                f"  Expected: {expected}\n"
                f"  Computed: {computed}\n"
                "The frozen proposer specification has been modified without bumping the version."
            )
        _CACHED_PARAMS[version] = data

    return data
