# llm_lab/train

Pinned Unsloth training image and its fixed settings.

- `Dockerfile`: `FROM unsloth/unsloth` at a pinned digest, nothing added.
- `compose.yml`: one GPU service, repo mounted at `/work`, HF cache in volume `npc-train-hf`.
- `config.yaml`: every training number (SFT, DPO, export); no run decides any.
- `settings.py`: loads the config into Pydantic models; no torch import.

Run: `docker compose -f llm_lab/train/compose.yml run --rm train`
