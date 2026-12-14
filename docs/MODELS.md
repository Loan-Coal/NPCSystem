# Models

NPC Engine uses three models. The Docker image bundles the embedding model and the reranker;
the dialogue model is pulled by Ollama on first use and cached locally. The image runs with `HF_HUB_OFFLINE=1`,
so it never contacts Hugging Face: to use another embedding model, rebuild with `--build-arg EMBEDDING_MODEL=...`,
or set `HF_HUB_OFFLINE=0` in `.env` to download it at boot.

| Model | Source | Licence | Fetched by |
|---|---|---|---|
| `qwen2.5:7b` | [Ollama](https://ollama.com/library/qwen2.5) | Apache 2.0 | Ollama pull on first LLM call; configured in `src/npc_engine/engines/*/llm_config.yaml` |
| `all-MiniLM-L6-v2` | [Hugging Face](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) | Apache 2.0 | bundled in the Docker image at build time; outside Docker, `sentence-transformers` on first embed call; configured via `Settings.EMBEDDING_MODEL` in `src/npc_engine/config.py` |
| `cross-encoder/ms-marco-MiniLM-L-6-v2` | [Hugging Face](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L-6-v2) | Apache 2.0 | bundled in the Docker image at build time; outside Docker, `sentence-transformers` on first rerank call (~80 MB); loaded in `src/npc_engine/retrieval/embedding/cross_encoder_reranker.py` |

All three are Apache 2.0 and are compatible with commercial use.
