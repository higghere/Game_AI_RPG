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

FROZEN_PROPOSER_PARAMS_V2_HASH: str = (
    "16f5489a8166c0c75f1de32065a13d98868f8997f36a7aeacd8d74973104c843"
)

FROZEN_PROPOSER_PARAMS_V3_HASH: str = (
    "337edc93e2e6595ad85a827022a0fb7c915420043512f603fa16f3310f001afd"
)

FROZEN_PROPOSER_PARAMS_V4_HASH: str = (
    "699be8586b1a00af415b34fa34a56d3f81be7a76d0bdfa42d3f58ae35e700782"
)

FROZEN_PROPOSER_PARAMS_V5_HASH: str = (
    "2336cc13c6c13c97428b8bc0a007f6891242288d799883bc6a701e33012ce52a"
)

FROZEN_PROPOSER_PARAMS_V6_HASH: str = (
    "7046cd3ed91bfaf3585604f28e30e693beeb1f7cc8ace7c5dfbddc3feb261125"
)

_CACHED_PARAMS: Dict[str, Dict[str, Any]] = {}


def compute_canonical_params_hash(params_dict: Dict[str, Any]) -> str:
    """Compute SHA-256 over canonical JSON bytes (sort_keys, indent=2, LF, UTF-8)."""
    canonical = json.dumps(params_dict, indent=2, sort_keys=True).replace("\r\n", "\n") + "\n"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_proposer_params(version: str = "v2", verify_hash: bool = True) -> Dict[str, Any]:
    """Load, optionally hash-verify, and return the proposer parameters dictionary."""
    if verify_hash and version in _CACHED_PARAMS:
        return _CACHED_PARAMS[version]

    file_path = DATA_DIR / f"proposer_params_{version}.json"
    if not file_path.is_file():
        raise FileNotFoundError(f"Proposer parameter file not found: {file_path}")

    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if verify_hash:
        expected = (
            FROZEN_PROPOSER_PARAMS_V1_HASH if version == "v1"
            else FROZEN_PROPOSER_PARAMS_V2_HASH if version == "v2"
            else FROZEN_PROPOSER_PARAMS_V3_HASH if version == "v3"
            else FROZEN_PROPOSER_PARAMS_V4_HASH if version == "v4"
            else FROZEN_PROPOSER_PARAMS_V5_HASH if version == "v5"
            else FROZEN_PROPOSER_PARAMS_V6_HASH if version == "v6"
            else None
        )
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
