# CLAUDE.md

## Project Overview

Automate the Spire is an AI agent that plays Slay the Spire 2 autonomously. It consists of a Python agent that communicates with the game via the STS2-Agent mod's HTTP API, makes decisions using an LLM (via OpenRouter), and a TypeScript/React dashboard UI for monitoring.

## Architecture

```
agent/          Python — game loop, LLM reasoning, WebSocket server, recording
ui/             TypeScript/React — dashboard with game view, action feed, controls
data/           Local knowledge base (spire-codex JSON snapshots)
recordings/     FFmpeg output (gitignored)
logs/           Debug logs (gitignored)
```

### Key Components

- **Game Client** (`agent/src/sts2_agent/game_client.py`): HTTP client for STS2-Agent mod at `GET /state`, `POST /action`
- **LLM Client** (`agent/src/sts2_agent/llm_client.py`): OpenAI SDK talking to OpenRouter. Handles tool calling for codex lookups, JSON parsing with fallbacks
- **Reasoning** (`agent/src/sts2_agent/reasoning.py`): Prompt construction per screen type, combat turn planning, energy optimization, enemy strategy cache
- **Knowledge** (`agent/src/sts2_agent/knowledge.py`): Loads spire-codex JSON data, provides LLM tool handlers for card/relic/monster/potion/event lookups
- **Screenshot** (`agent/src/sts2_agent/screenshot.py`): macOS window capture via CGWindowList + screencapture, sends base64 JPEG to UI
- **WebSocket Server** (`agent/src/sts2_agent/websocket_server.py`): FastAPI WebSocket for real-time UI communication
- **Recorder** (`agent/src/sts2_agent/recorder.py`): FFmpeg process manager for split-mode screen recording

### Game Flow

The agent polls `GET /state` from the STS2-Agent mod, formats the state for the LLM, gets a decision, then executes via `POST /action`. In combat, it plans the entire turn in one LLM call and executes card plays sequentially with index remapping.

## Development Commands

```bash
# Agent
cd agent
uv venv && uv pip install -e ".[dev]"
source .venv/bin/activate
python -m sts2_agent                    # Run agent

# UI
cd ui
npm install
npm run dev                              # Dev server on port 3000

# Knowledge data
cd data
python fetch_data.py                     # Download from spire-codex.com

# Tests
cd agent && pytest
```

## Configuration

All config is in `.env` (see `.env.example`). Key variables:
- `OPENROUTER_API_KEY` — required, your OpenRouter key
- `OPENROUTER_MODEL` — any OpenRouter model ID
- `GAME_API_URL` — STS2-Agent mod HTTP endpoint (default: http://127.0.0.1:8080)
- `WS_PORT` — WebSocket port for agent↔UI (default: 8765)

## Key Patterns

- **Combat**: Full-turn planning in one LLM call → sequential execution with card index remapping (hand shifts after each play)
- **Codex tools**: LLM can call `lookup_card`, `lookup_monster`, etc. on strategic screens (rewards, events, shop)
- **Enemy strategy cache**: First encounter with an enemy type caches the strategy; subsequent encounters reuse it
- **Energy optimizer**: Safety net that fills unused energy with remaining playable cards after LLM planning
- **Option index remapping**: Auto-maps `card_index` → `option_index` for actions that need it

## Dependencies

- Python: openai, httpx, fastapi, uvicorn, pydantic, python-dotenv, pyobjc-framework-Quartz (macOS)
- Node: react, vite, tailwindcss, typescript

## Prerequisites

- Slay the Spire 2 on Steam
- STS2-Agent mod installed (https://github.com/CharTyr/STS2-Agent)
- OpenRouter API key
- macOS (for screenshot capture; recording works cross-platform)
