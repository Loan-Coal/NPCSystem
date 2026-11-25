"""
Package: engines.llm
Layer: engines
Purpose: LLM backend adapters and the backend registry/factory.
Public surface: factory (register_backend, registered_backends,
    create_llm_client_for_engine).

Each adapter module self-registers via register_backend() at import time (T31.1,
DEC-332). Importing this package triggers those registrations so registered_backends()
is fully populated on package import. New backends: add one line here.
Does NOT: orchestrate dialogue pipeline logic.
Dependencies injected: None.
"""

from __future__ import annotations

# factory must be imported first so _REGISTRY exists before adapter modules run.
from npc_engine.engines.llm import factory as factory  # noqa: F401

# Each of the following imports triggers the adapter's module-level register_backend()
# call. Order matches the declaration order in factory.py for readability only.
from npc_engine.engines.llm import mock_adapter as _mock_adapter  # noqa: F401
from npc_engine.engines.llm import ollama_adapter as _ollama_adapter  # noqa: F401
from npc_engine.engines.llm import openai_adapter as _openai_adapter  # noqa: F401
