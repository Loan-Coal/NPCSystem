# NPC Engine

A game backend that gives non-player characters a memory: they remember the player, change how they feel about them, and pass on news (which gets distorted as it spreads), all running on a local LLM with no cloud API.

## What it does

- **Talks in character.** A game sends the player's line; the NPC answers using only what it knows, and its mood and relationship to the player update after every turn.
- **Remembers.** Characters, places, events and who-knows-what live in a Neo4j knowledge graph, so a conversation today can depend on something that happened hours ago.
- **Gossips.** When game time moves forward, news travels between NPCs, and each retelling can change the details.
- **Keeps secrets.** An NPC only shares a fact once the player has earned enough trust; before that it hints or refuses.
- **Plugs into any engine.** A plain HTTP + WebSocket API, described by an OpenAPI contract ([contracts/openapi.json](contracts/openapi.json)).
- **Runs offline.** Dialogue comes from a local model (`qwen2.5:7b` through Ollama) on a single consumer GPU.

## How it works

```mermaid
flowchart LR
    Game["Game client<br/>(Unity, ...)"] -->|"POST /v1/dialogue"| API["FastAPI service"]
    API --> Ctx["Build context:<br/>what this NPC knows,<br/>feels and may share"]
    Ctx <--> Graph[("Neo4j<br/>knowledge graph")]
    Ctx --> LLM["Local LLM<br/>(Ollama)"]
    LLM --> Check["Parse and check<br/>the reply"]
    Check -->|"save memory, mood,<br/>relationship"| Graph
    Check -->|"reply + emotion<br/>+ relationship change"| Game
```

For each turn the engine pulls the relevant slice of the graph (the NPC's memories, relationships, current mood, and what it is allowed to say), asks the LLM for a short reply, validates it, and writes the result back. If the model fails, the API returns a clear error code instead of a made-up line, and nothing is saved, so the game can simply retry. Background engines (gossip, events, emotions, daily routines) run when the game advances its clock. More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## How it fits

- [NpcDemoUnity](https://github.com/Loan-Coal/NpcDemoUnity) is a Unity 6 game built on this engine's API.
- [AssetLab](https://github.com/Loan-Coal/AssetLab) makes the 3D characters and props that game uses.

## Results

Small model comparison: 102 real dialogue prompts captured from the engine and replayed against four local models, one run each ([llm_lab/runs/compare/comparison.md](llm_lab/runs/compare/comparison.md)).

| Model | Usable replies | Over 3 sentences | Typical / slow reply | Memory |
|---|---|---|---|---|
| qwen2.5:7b (current) | 102/102 | 32 | 3.7 / 5.3 s | 5.4 GB |
| qwen3.5:4b | 102/102 | 1 | 5.5 / 6.0 s | 3.5 GB |
| granite4.2:3b | 98/102 | 32 | 3.6 / 4.8 s | 3.3 GB |
| ministral-3:3b | 99/102 | 79 | 3.6 / 4.5 s | 3.7 GB |

"Usable" means valid JSON the engine accepts. These are checks code can make; reply *quality* is not scored yet, because no LLM judge has passed its calibration bar. For the same reason the project publishes no anti-hallucination rate: an earlier test set could not tell the engine apart from a fixed "I can't say" reply, so that claim was withdrawn ([planning/DECISIONS.md](planning/DECISIONS.md), DEC-250).

## Quick start

Needs Docker, Python 3.14+, [uv](https://docs.astral.sh/uv/), `make`, and [Ollama](https://ollama.com) running on the host.

```bash
# Windows only, before cloning: some paths are longer than 260 characters
git config --global core.longpaths true

ollama pull qwen2.5:7b
cp .env.example .env          # then set NEO4J_PASSWORD; the stack refuses the default
uv sync --frozen --extra dev

docker compose up -d           # Neo4j + the API on http://127.0.0.1:8000
make hello                     # seed one NPC, send one line, print the reply
make chat NPC=<npc_id>         # talk to an NPC in the terminal
make test                      # unit tests
```

The API key the game must send is `API_KEY_SECRET` in your `.env`. Routes and fields: [contracts/openapi.json](contracts/openapi.json). More docs: [docs/overview.md](docs/overview.md).

## Status

v0.1.0 released (2026-12-08, tag `engine-v0.1.0`; see [CHANGELOG.md](CHANGELOG.md) for what it covers and its known limits). Next: player actions and quests for 0.2.0, and a small fine-tuned NPC model that fits in 4 GB of GPU memory ([planning/LLM_TRAINING_PLAN.md](planning/LLM_TRAINING_PLAN.md)). Open tasks: [planning/specs/BACKLOG.md](planning/specs/BACKLOG.md).

## License

See [LICENSE](LICENSE).
