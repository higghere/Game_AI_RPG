"""GENESIS Phase 3 Agents Parameters Loader.

Loads, verifies, and provides access to frozen pre-registered agent parameters.
Enforces bit-for-bit SHA-256 hash pinning against the canonical specification.
"""

from __future__ import annotations
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional

DATA_DIR = Path(__file__).resolve().parent / "data"

FROZEN_AGENTS_PARAMS_V1_HASH: str = (
    "d6ce25cac9d58b15e5548b44c5285fde818d71a60306a6e453115839ec39c80e"
)

FROZEN_AGENTS_PARAMS_V2_HASH: str = (
    "46b4be4e31e3086dd30e086bf6949e1b1cdd4eb7cf8ffa7eb2a3b2369df8e05a"
)

FROZEN_AGENTS_PARAMS_V3_HASH: str = (
    "e04918798b87c58d4578d0a6896bd1d9a099597fcbe1fae6537c374bf4e2d809"
)

FROZEN_AGENTS_PARAMS_V4_HASH: str = (
    "5e8a041a5b5842c43966ecff6c652655489d0538483024dd9d8a37424518c5c4"
)

FROZEN_AGENTS_PARAMS_V4_1_HASH: str = (
    "97051de7e0ce0a5a85b630b9051568a33535d5ac35575a7b3e1c536e6f7c10ee"
)

FROZEN_AGENTS_PARAMS_V4_2_HASH: str = (
    "841f0d1de20ccc2311d2238184c6fb532f1db26dba697fe4e40d7ca97cc6f466"
)

FROZEN_AGENTS_PARAMS_V4_2_1_HASH: str = (
    "1538db1ccd45d1d6655a8ec79445ba2029db9bb4a64382c4195f9e1c6db5c1fb"
)

_CACHED_PARAMS: Dict[str, Dict[str, Any]] = {}


def compute_canonical_params_hash(params_dict: Dict[str, Any]) -> str:
    """Compute the SHA-256 hash over canonical JSON bytes (sort keys, indent 2, LF, UTF-8)."""
    canonical_str = json.dumps(params_dict, indent=2, sort_keys=True).replace("\r\n", "\n") + "\n"
    return hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()


def load_agents_params(version: str = "v4_1", verify_hash: bool = True) -> Dict[str, Any]:
    """Load, validate, and return the agent parameters dictionary.

    Raises:
        FileNotFoundError: If parameter file does not exist.
        ValueError: If file content does not match the frozen hash.
    """
    norm_version = (
        "v4_1" if version in ("v4_1", "v4.1")
        else "v4_2" if version in ("v4_2", "v4.2")
        else "v4_2_1" if version in ("v4_2_1", "v4.2.1")
        else version
    )
    if norm_version in _CACHED_PARAMS:
        return _CACHED_PARAMS[norm_version]

    file_path = DATA_DIR / f"agents_params_{norm_version}.json"
    if not file_path.is_file():
        raise FileNotFoundError(f"Agent parameter file not found: {file_path}")

    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if verify_hash:
        computed_hash = compute_canonical_params_hash(data)
        expected_hash = (
            FROZEN_AGENTS_PARAMS_V1_HASH if norm_version == "v1"
            else FROZEN_AGENTS_PARAMS_V2_HASH if norm_version == "v2"
            else FROZEN_AGENTS_PARAMS_V3_HASH if norm_version == "v3"
            else FROZEN_AGENTS_PARAMS_V4_HASH if norm_version == "v4"
            else FROZEN_AGENTS_PARAMS_V4_1_HASH if norm_version == "v4_1"
            else FROZEN_AGENTS_PARAMS_V4_2_HASH if norm_version == "v4_2"
            else FROZEN_AGENTS_PARAMS_V4_2_1_HASH if norm_version == "v4_2_1"
            else None
        )
        if expected_hash is not None and computed_hash != expected_hash:
            raise ValueError(
                f"Agent params {version} hash mismatch!\n"
                f"  Expected: {expected_hash}\n"
                f"  Computed: {computed_hash}\n"
                f"The frozen specification has been modified without bumping the version."
            )

    _CACHED_PARAMS[norm_version] = data
    return data
