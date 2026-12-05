FROM python:3.14-slim

WORKDIR /app

# Install uv from pinned image (DEC-345)
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

# Layer 1: dependency manifests — cache key is uv.lock, not source files.
COPY pyproject.toml uv.lock ./

# Layer 2: stub package so uv can install all deps without the real source.
RUN mkdir -p src/npc_engine && touch src/npc_engine/__init__.py

# Layer 3: install all dependencies (CPU torch resolved via uv.lock for Linux — DEC-345).
RUN uv sync --frozen --no-cache

# Layer 4: overwrite stub with real source code (invalidated on code changes; layer 3 stays cached).
COPY src/ ./src/

# Layer 5: remaining runtime files (prompts, config yamls, .env, etc.)
COPY . .

# Put the synced venv on PATH so CMD and HEALTHCHECK find installed packages.
ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000
EXPOSE 8081

# Run as a non-root user (CR-L16-07). Created after the installs so uv can write
# to the venv during the build; /app is chowned so the app can read its own source.
RUN useradd --create-home --uid 10001 npcengine \
    && chown -R npcengine:npcengine /app
USER npcengine

# The container reports its own liveness, so `depends_on: service_healthy` and any
# orchestrator can tell "process up" from "actually serving". /health is auth-exempt.
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=5 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

# Build identifier surfaced on GET /health (L9-05) so a stale image is detectable.
# Pass via: docker build --build-arg BUILD_SHA=$(git rev-parse --short HEAD)
ARG BUILD_SHA=dev
ENV BUILD_SHA=$BUILD_SHA

CMD ["python", "-m", "npc_engine.serve"]
