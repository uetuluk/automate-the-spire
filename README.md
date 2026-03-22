# Automate the Spire

An AI agent that plays Slay the Spire 2 autonomously, with a live dashboard to watch it play.

The agent connects to the game via the [STS2-Agent](https://github.com/CharTyr/STS2-Agent) mod's HTTP API, uses an LLM (via [OpenRouter](https://openrouter.ai)) to make strategic decisions, and provides a real-time React dashboard showing the game state, agent reasoning, and action history.

## Features

- **Autonomous gameplay** — navigates menus, fights combat, picks cards, visits shops, handles events
- **LLM-powered strategy** — uses any OpenRouter model to reason about deck building, combat tactics, and pathing
- **Spire Codex integration** — LLM can look up card details, monster patterns, relic effects, and event outcomes from [spire-codex](https://github.com/ptrlrd/spire-codex) data
- **Live dashboard** — React UI with game state, action feed, thinking panel showing LLM reasoning and tool calls
- **Combined view** — embedded game screen capture with dashboard panels around it, all in one browser tab
- **Recording** — capture gameplay via browser tab recording (combined mode) or FFmpeg dual-screen capture (split mode)

## Prerequisites

- **Slay the Spire 2** on Steam (macOS)
- **[STS2-Agent mod](https://github.com/CharTyr/STS2-Agent)** installed and loaded
- **[OpenRouter](https://openrouter.ai) API key**
- **Python 3.11+** and **uv**
- **Node.js 18+**

## Quick Start

### 1. Clone and set up

```bash
git clone https://github.com/your-username/automate-the-spire.git
cd automate-the-spire
cp .env.example .env
# Edit .env and add your OPENROUTER_API_KEY
```

### 2. Install the STS2-Agent mod

Follow the [STS2-Agent setup guide](https://github.com/CharTyr/STS2-Agent#quick-start). Copy `STS2AIAgent.dll`, `STS2AIAgent.pck`, and `mod_id.json` into your game's `mods/` directory.

### 3. Download game knowledge

```bash
cd data
python fetch_data.py
cd ..
```

### 4. Set up the agent

```bash
cd agent
uv venv
uv pip install -e ".[dev]"
cd ..
```

### 5. Set up the UI

```bash
cd ui
npm install
cd ..
```

### 6. Start everything

1. Launch Slay the Spire 2 (the mod loads automatically)
2. Verify the mod is running: `curl http://127.0.0.1:8080/health`
3. Start the agent:
   ```bash
   cd agent && source .venv/bin/activate && python -m sts2_agent
   ```
4. Start the UI:
   ```bash
   cd ui && npm run dev
   ```
5. Open `http://localhost:3000` in Chrome

## Configuration

All settings are in `.env`. See `.env.example` for the full list.

| Variable | Description | Default |
|---|---|---|
| `OPENROUTER_API_KEY` | Your OpenRouter API key | (required) |
| `OPENROUTER_MODEL` | Any OpenRouter model ID | `qwen/qwen3.5-flash-02-23` |
| `GAME_API_URL` | STS2-Agent mod endpoint | `http://127.0.0.1:8080` |
| `WS_PORT` | WebSocket port for agent↔UI | `8765` |
| `ACTION_DELAY` | Seconds between non-combat actions | `1.0` |
| `SCREENSHOT_FPS` | Game window capture rate | `3` |

## Dashboard

The dashboard has two layout modes (toggle via button in header):

### Combined View (default)
Game screen captured in the center, state panel on the left, thinking + action feed on the right. Record button captures the browser tab directly.

### Split View
Two-column layout without game capture. Record button uses FFmpeg to capture two physical screens side-by-side.

## How It Works

1. **Game Loop**: Agent polls `GET /state` from the STS2-Agent mod
2. **Reasoning**: State is formatted and sent to the LLM with relevant context
3. **Codex Tools**: On strategic screens (rewards, events, shop), the LLM can call tools to look up card/monster/relic details from the Spire Codex
4. **Combat Planning**: In combat, the LLM plans the entire turn at once. An energy optimizer fills any unspent energy. Card indices are remapped after each play since the hand shifts.
5. **Execution**: Decisions are sent via `POST /action` to the mod
6. **Broadcasting**: All state updates, decisions, and tool calls are streamed to the UI via WebSocket

## Project Structure

```
agent/src/sts2_agent/
  main.py             Entry point, game loop orchestrator
  config.py           Environment variable loading
  game_client.py      HTTP client for STS2-Agent mod
  llm_client.py       OpenAI SDK client for OpenRouter with tool calling
  reasoning.py        Prompt construction, combat planning, decision parsing
  knowledge.py        Spire Codex data loading and LLM tool handlers
  screenshot.py       macOS game window capture
  websocket_server.py FastAPI WebSocket for UI
  recorder.py         FFmpeg dual-screen recording
  models.py           Pydantic models
  logger.py           Structured logging

ui/src/
  App.tsx             Main app with split/combined layout modes
  components/         Header, GameStatePanel, GameView, ThinkingPanel, ActionFeed, RunStats
  hooks/              useWebSocket, useTabRecorder
  types/              WebSocket message type definitions
```

## License

MIT
