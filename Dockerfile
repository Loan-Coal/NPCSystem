FROM python:3.14.10-slim

# Non-root user (CR-L16-07), created before the installs so every file is written with its final
# owner. A `chown -R /app` after COPY rewrote the whole venv layer on each source change (~4 min).
RUN useradd --create-home --uid 10001 npcengine && install -d -o npcengine -g npcengine /app
WORKDIR /app

# Install uv from pinned image (DEC-345)
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

# Layer 1: dependency manifests — cache key is uv.lock, not source files.
USER npcengine
COPY --chown=npcengine:npcengine pyproject.toml uv.lock ./

# Layer 2: stub package so uv can install all deps without the real source.
RUN mkdir -p src/npc_engine && touch src/npc_engine/__init__.py

# Layer 3: install all dependencies (CPU torch resolved via uv.lock for Linux — DEC-345).
RUN uv sync --frozen --no-cache

# Layer 4: the default embedding model (88 MB). Startup loads it before /health answers, so a container
# that downloads it boots as fast as Hugging Face happens to be. Must match Settings.EMBEDDING_MODEL.
ARG EMBEDDING_MODEL=all-MiniLM-L6-v2
RUN .venv/bin/python -c "import sys; from sentence_transformers import SentenceTransformer; SentenceTransformer(sys.argv[1], device='cpu')" "$EMBEDDING_MODEL"

# The reranker (about 80 MB) loads on the first rerank, inside a player's request. Must match
# cross_encoder_reranker._MODEL_NAME.
ARG RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2
RUN .venv/bin/python -c "import sys; from sentence_transformers import CrossEncoder; CrossEncoder(sys.argv[1], device='cpu')" "$RERANKER_MODEL"

# Use the bundled copies only: otherwise every boot asks Hugging Face for updates, and retries for minutes
# when it is down. To run another model, rebuild with its ARG, or set HF_HUB_OFFLINE=0 in .env.
ENV HF_HUB_OFFLINE=1

# Layer 5: overwrite stub with real source code (invalidated on code changes; layers 3 and 4 stay cached).
COPY --chown=npcengine:npcengine src/ ./src/

# Layer 6: remaining runtime files (prompts, config yamls, .env, etc.)
COPY --chown=npcengine:npcengine . .

# Put the synced venv on PATH so CMD and HEALTHCHECK find installed packages.
ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000
EXPOSE 8081

# The container reports its own liveness, so `depends_on: service_healthy` and any
# orchestrator can tell "process up" from "actually serving". /health is auth-exempt.
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

# Build identifier surfaced on GET /health (L9-05) so a stale image is detectable.
# Pass via: docker build --build-arg BUILD_SHA=$(git rev-parse --short HEAD)
ARG BUILD_SHA=dev
ENV BUILD_SHA=$BUILD_SHA

CMD ["python", "-m", "npc_engine.serve"]
