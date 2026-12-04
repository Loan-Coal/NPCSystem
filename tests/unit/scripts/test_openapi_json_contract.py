"""
test_openapi_json_contract.py - Verify contracts/openapi.json is committed and valid.

Does NOT: generate the file or invoke the app.

Dependencies injected: None.
"""

from __future__ import annotations

import json
from pathlib import Path

CONTRACTS_DIR = Path(__file__).resolve().parents[3] / "contracts"
OPENAPI_JSON = CONTRACTS_DIR / "openapi.json"


def test_openapi_json_is_tracked() -> None:
    """contracts/openapi.json must exist as a committed file."""
    assert OPENAPI_JSON.exists(), (
        f"{OPENAPI_JSON} not found — run `make generate-openapi` and commit the result."
    )


def test_openapi_json_parses_as_valid_json() -> None:
    """contracts/openapi.json must be parseable as valid JSON."""
    assert OPENAPI_JSON.exists(), (
        f"{OPENAPI_JSON} not found — run `make generate-openapi` and commit the result."
    )
    document = json.loads(OPENAPI_JSON.read_text(encoding="utf-8"))
    assert isinstance(document, dict), "openapi.json root must be a JSON object"
    assert "openapi" in document, "openapi.json must contain the 'openapi' key"
