"""
test_architecture_conformance.py - Enforces core architecture constraints.

Does NOT: validate runtime business behavior.

Dependencies injected: None.
"""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3] / "src" / "npc_engine"


def test_engines_do_not_import_concrete_llm_adapters() -> None:
    """Engine modules must depend on abstractions, not concrete adapters."""

    engines_dir = PROJECT_ROOT / "engines"
    if not engines_dir.exists():
        return

    for path in engines_dir.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if path.name == "factory.py":
            continue
        if path.parent.name == "llm" and path.name.endswith("_adapter.py"):
            continue
        if path.parent.name == "llm" and path.name == "__init__.py":
            # llm/__init__.py imports adapter modules by name to trigger self-registration (T31.1)
            continue
        banned_imports = (
            "mistral_adapter",
            "llama_adapter",
            "openai_adapter",
        )
        for banned_import in banned_imports:
            assert banned_import not in text, f"Concrete adapter import found in {path}"
