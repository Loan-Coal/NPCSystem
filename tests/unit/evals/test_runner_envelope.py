"""
Module: tests.unit.evals.test_runner_envelope
Layer: test (unit)
Purpose: RED anchor for T32.3b3 — runner._run_case must surface the NPC reply from under
         the OkEnvelope data key after T32.3b2 wrapped POST /v1/dialogue in ok_response().
Dependencies: runner (evals/), unittest.mock
Used by: pytest (make test / make check)
"""

from __future__ import annotations

from unittest.mock import MagicMock

from runner import _run_case


def _make_case() -> dict:
    return {
        "case_id": "tc_envelope_01",
        "seed": {"npc_id": "npc_1", "player_id": "player_eval"},
        "input": {"player_message": "Hello"},
        "expected": [{"kind": "min_length", "min": 3}],
    }


def _make_client(npc_reply: str) -> MagicMock:
    client = MagicMock()
    get_resp = MagicMock()
    get_resp.status_code = 200
    client.get.return_value = get_resp
    post_resp = MagicMock()
    post_resp.raise_for_status = MagicMock()
    post_resp.json.return_value = {
        "success": True,
        "data": {"npc_response": npc_reply},
        "meta": None,
    }
    client.post.return_value = post_resp
    return client


def test_runner_extracts_npc_reply_from_enveloped_response() -> None:
    """_run_case must surface the NPC reply from under the OkEnvelope data key.

    After T32.3b2 wrapped POST /v1/dialogue in ok_response(), the response body is
    {"success": True, "data": {"npc_response": "..."}, "meta": None}. The runner must
    unwrap `data` before storing response_body, so result["response"]["npc_response"]
    returns the NPC's text, not None.
    """
    client = _make_client("Hello, traveller!")
    result = _run_case(_make_case(), client, "http://test")

    assert result["response"] is not None, "response must not be None when NPC replied"
    assert result["response"].get("npc_response") == "Hello, traveller!", (
        f"npc_response not unwrapped from envelope; response={result['response']!r}"
    )
