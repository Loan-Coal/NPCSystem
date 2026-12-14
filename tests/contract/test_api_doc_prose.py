"""
test_api_doc_prose.py - The hand-written sections of docs/API.md describe the current API (T46.2).

Does NOT: check the generated route tables; tests/unit/scripts/test_check_api_doc.py does.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOC = (ROOT / "docs" / "API.md").read_text(encoding="utf-8")
OPENAPI = json.loads((ROOT / "contracts" / "openapi.json").read_text(encoding="utf-8"))

SECTION_KEYWORDS = [
    "base url",
    "authentication",
    "routes",
    "envelope",
    "dialogue",
    "action",
    "quests",
    "health",
    "admin",
]
_MARKED = re.compile(r"<!-- routes:(\w+) start -->.*?<!-- routes:\1 end -->", re.DOTALL)
_PATH = re.compile(r"/(?:v1|health|readiness|setup)[A-Za-z0-9_/{}.\-]*")


def _h2_headings() -> list[str]:
    """Return the level-2 headings of the document, outside code fences."""
    headings: list[str] = []
    in_fence = False
    for line in DOC.splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
        elif not in_fence and line.startswith("## "):
            headings.append(line[3:].strip().lower())
    return headings


def _prose() -> str:
    """Return the document with the generated tables removed."""
    return _MARKED.sub("", DOC)


def _section(keyword: str) -> str:
    """Return the text of the first H2 section whose heading holds the keyword."""
    parts = re.split(r"^## ", _prose(), flags=re.MULTILINE)
    for part in parts[1:]:
        if keyword in part.splitlines()[0].lower():
            return part
    return ""


def test_no_section_about_a_removed_route() -> None:
    """The removed offer, investigation and chapter routes are not mentioned."""
    assert re.findall(r"v1/quest/offer|/v1/investigations|/v1/chapters", DOC) == []


def test_the_nine_sections_exist_in_order() -> None:
    """The first nine H2 headings match the required topics in the required order."""
    headings = _h2_headings()
    positions = []
    for keyword in SECTION_KEYWORDS:
        matches = [i for i, h in enumerate(headings) if keyword in h]
        assert matches, f"no H2 section about {keyword!r}"
        positions.append(matches[0])
    assert positions == sorted(positions)
    assert len(set(positions)) == len(SECTION_KEYWORDS)


def test_prose_paths_are_in_the_openapi_contract_or_admin_table() -> None:
    """Every route path written in the prose is served: in openapi.json or the admin table."""
    served = {re.sub(r"\{[^}]*\}", "{}", p) for p in OPENAPI["paths"]}
    admin = re.search(r"<!-- routes:admin start -->(.*?)<!-- routes:admin end -->", DOC, re.DOTALL)
    assert admin is not None
    served |= {re.sub(r"\{[^}]*\}", "{}", p) for p in re.findall(r"`(/[^`]+)`", admin.group(1))}
    unknown = set()
    for path in _PATH.findall(_prose()):
        norm = re.sub(r"\{[^}]*\}", "{}", path.rstrip(".,/"))
        if norm not in served and not any(s.startswith(norm + "/") for s in served):
            unknown.add(path)
    assert unknown == set()


def test_base_url_gives_both_ports_and_the_windows_advice() -> None:
    """The base URL section names ports 8000 and 8081 and the 127.0.0.1 advice with its date."""
    text = _section("base url")
    assert "8000" in text and "8081" in text
    assert "127.0.0.1" in text and "localhost" in text
    assert "2026-12-07" in text


def test_authentication_section_covers_cors_rate_limit_and_idempotency() -> None:
    """Auth, scopes, CORS, rate limiting and the idempotency header with its /v1/action exemption."""
    text = _section("authentication").lower()
    for word in ("scope", "cors", "rate limit", "x-idempotency-key", "/v1/action"):
        assert word in text, word


def test_error_table_lists_codes_status_and_retry() -> None:
    """The envelope section holds a table of error codes with an HTTP status and a retry column."""
    text = _section("envelope")
    assert "retry" in text.lower()
    assert re.search(r"^\|.*\b(?:400|404|422|429|503)\b.*\|", text, re.MULTILINE)
    for code in ("llm_unavailable", "llm_timeout", "llm_invalid_output", "llm_output_blocked", "graph_unavailable"):
        assert f"`{code}`" in text, code


def test_dialogue_section_documents_every_ws_frame_and_llm_codes() -> None:
    """The dialogue section names each WS frame type and the llm_* codes with graph_unavailable."""
    text = _section("dialogue")
    for frame in ("token", "done", "error", "proactive_line"):
        assert f'"{frame}"' in text or f"`{frame}`" in text, frame
    for code in ("llm_unavailable", "llm_timeout", "llm_invalid_output", "llm_output_blocked", "graph_unavailable"):
        assert code in text, code


def test_action_section_has_retry_with_action_id_and_dec_383_gap() -> None:
    """The action section explains retry with the same action_id and cites DEC-383."""
    text = _section("action")
    assert "/v1/action" in text
    assert "action_id" in text
    assert "DEC-383" in text
    assert "retry" in text.lower()


def test_action_section_has_an_example_for_every_action_type() -> None:
    """Every action type /v1/action accepts appears in a JSON example in the action section."""
    mapping = OPENAPI["components"]["schemas"]["ActionRequest"]["properties"]["action"]["discriminator"]["mapping"]
    text = _section("action")
    blocks = re.findall(r"```json\n(.*?)```", text, re.DOTALL)
    examples = "\n".join(blocks)
    missing = [t for t in sorted(mapping) if f'"{t}"' not in examples]
    assert missing == []


def test_quest_section_uses_the_amulet_fork() -> None:
    """The quests section covers accept, complete, choices, the quest log and the amulet example."""
    text = _section("quests").lower()
    for word in ("amulet", "accept", "complete", "choice", "log"):
        assert word in text, word


def test_health_section_covers_readiness_and_the_clock() -> None:
    """Health, readiness and the clock are all described."""
    text = _section("health").lower()
    for word in ("/health", "/readiness", "clock"):
        assert word in text, word


def test_admin_section_is_short_and_points_at_the_table() -> None:
    """The admin section is short and says its routes are in the table."""
    text = _section("admin")
    assert "table" in text.lower()
    assert len(text.splitlines()) <= 25


def test_old_unrelated_sections_are_gone() -> None:
    """Sections outside the nine (setup wizard, seeding, graph CRUD) are deleted."""
    gone = [h for h in _h2_headings() if "setup wizard" in h or "seeding" in h or "graph crud" in h]
    assert gone == []
