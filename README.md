# The Drunk AI Bar Fight

A local-first Django app where AI agents argue in a dive-bar terminal. Pick a
topic, tune the roster, start the brawl, and watch intoxicated personas
interrupt, heckle, and compete until the bartender calls a winner.

Every line is generated live by a local Ollama model. There is no canned demo
script: each agent receives the running transcript, can call simple research
tools, and responds in character. The active runtime uses direct Ollama HTTP
calls, Server-Sent Events, SQLite, and Edge TTS.

![Home screen](asset/Home.png)

## What You Get

- Live multi-agent bar fights powered by Ollama.
- A CRT-styled ASCII terminal with streamed dialogue and synchronized TTS.
- Configurable debate topics, pacing, model settings, and AI/TTS toggles.
- Agent Studio for editing personas, voices, tools, avatar frames, colors, and
  drunkenness.
- Five-beat argument arcs: opening, clash, escalate, climax, and last call.
- Smart speaker selection with heat, stances, reply threading, and interrupts.
- Audience heckles, tension tracking, stop control, verdicts, stats, and replay
  support.
- A Hall of Fame for saving and voting on favorite brawls.

## Screenshots

### The Bar

![The Bar](asset/The_Bar.png)

### Configuration Hub

![Configuration Hub](asset/config.png)

### Agent Studio

![Agent Studio](asset/agent_studio.png)

### Agent Configuration

![Agent Configuration](asset/agent_config.png)

### Hall of Fame

![Hall of Fame](asset/Hall_of_Fame.png)

## Requirements

- Python 3.10 or newer
- [Ollama](https://ollama.com) running locally
- An Ollama model pulled locally, for example:

```bash
ollama pull llama3.2
```

## Quick Start

From the project root:

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py setup_bar
.venv\Scripts\python manage.py runserver
```

Or on Windows, double-click:

```text
run.bat
```

Open <http://127.0.0.1:8000/>, log in with:

```text
Username: admin
Password: admin123
```

Then open **The Bar** and press **Start the Brawl**. The Ollama status indicator
turns green when the local model is reachable.

After persona or prompt changes in code, re-run the bootstrap command so the
SQLite roster is synced:

```bash
.venv\Scripts\python manage.py setup_bar
```

## Configuration

Copy the example environment file if you want to customize defaults:

```bash
copy .env.example .env
```

Common settings include:

| Setting | Purpose |
| --- | --- |
| `crewai_enabled` | AI master switch. The name is legacy; it controls the direct Ollama path, not the CrewAI framework. |
| `ollama_base_url` | Ollama API endpoint, usually `http://127.0.0.1:11434`. |
| `ollama_model` | Local Ollama model used for dialogue and verdicts. |
| `tts_enabled` | Enables Edge TTS audio generation. |
| `default_topic` | Initial topic shown on the terminal page. |
| `max_turns` | Default debate length. |
| `bartender_every` | Number of fighter turns between bartender nudges. |

The database-backed `SystemSettings` row is the runtime authority. Environment
variables and `.env` values seed defaults at startup, but the Configuration Hub
controls live app behavior after setup.

## How It Works

| Layer | File | Responsibility |
| --- | --- | --- |
| HTTP boundary | `bar/views.py` | Renders pages, starts/stops debates, accepts audience comments, and opens the SSE stream. |
| Orchestration | `bar/services/debate_engine.py` | Runs the fight loop, drains audience comments, handles stop signals, enriches SSE payloads, tracks stats, and coordinates interruptions. |
| Conversation state | `bar/agents/conversation.py` | Assigns stances, tracks heat and speak counts, chooses responders, and manages the five-beat argument arc. |
| Agents | `bar/agents/crew.py` | Calls Ollama with persona prompts, reply context, and optional tool grounding. |
| Bartender | `bar/agents/bartender.py` | Moderates the room and delivers the final verdict. |
| LLM client | `bar/agents/ollama_client.py` | Talks to Ollama through `/api/chat` and checks health through `/api/tags`. |
| Tools | `bar/agents/tools.py` | Provides real Wikipedia and DuckDuckGo lookups. |
| Schema guard | `bar/services/schema.py` | Parses, sanitizes, quality-checks, and normalizes generated dialogue. |
| TTS | `bar/services/tts_service.py` | Generates and caches Edge TTS MP3 files under `media/tts/`. |
| Frontend | `bar/static/bar/js/` | Renders ASCII avatars, terminal output, fight HUD, audio playback, replay, and visual effects. |

## Runtime Flow

```text
setup_bar seeds admin, settings, and default agents
operator starts a debate from /bar/
views.start_debate creates a Debate row
terminal.js opens EventSource to /bar/stream/<id>/
debate_engine.run_debate checks Ollama and starts the turn loop
conversation picks the next speaker and beat
crew generates a line through Ollama, with optional tool grounding
schema sanitizes the line
tts_service creates or reuses an MP3 when TTS is enabled
Turn is saved to SQLite and streamed to the browser
the bartender periodically nudges and finally declares a verdict
the transcript can be saved, voted on, and replayed from the Hall of Fame
```

## Main Routes

| Route | Purpose |
| --- | --- |
| `/` | Public landing page. |
| `/login/` | Django session login. |
| `/bar/` | Authenticated live terminal. |
| `/bar/start/` | Starts a debate. |
| `/bar/stream/<id>/` | Streams debate events with SSE. |
| `/bar/audience/<id>/` | Adds an audience heckle. |
| `/bar/stop/<id>/` | Requests last call for a running debate. |
| `/bar/random-topic/` | Returns a random topic. |
| `/config/` | Runtime settings form. |
| `/ollama/test/` | Ollama health check. |
| `/studio/` | Agent Studio. |
| `/hall/` | Public Hall of Fame. |
| `/replay/<id>/` | Transcript replay page. |

## Stream Payload

SSE sends `start`, `turn`, `verdict`, and `error` events. Each generated turn is
streamed as JSON:

```json
{
  "speaker_id": "agent_aggressive-andy",
  "display_name": "Aggressive Andy",
  "dialogue": "Oh come on, Rita, that theory collapses before the first round.",
  "physical_action": "table_slam",
  "slur_level": 8,
  "accent_color": "#ff5f57",
  "avatar_key": "brawler",
  "is_system": false,
  "index": 3,
  "interrupt": true,
  "beat": "clash",
  "round": 1,
  "turn_total": 12,
  "audio_url": "/media/tts/ab12cd34.mp3"
}
```

## Data Model

| Model | Purpose |
| --- | --- |
| `Agent` | Roster persona, prompt, voice, allowed tools, avatar, color, order, and active flag. |
| `Debate` | One argument session with topic, status, turn cap, winner, verdict, Hall of Fame state, and votes. |
| `Turn` | Persisted dialogue line with speaker, action, slur level, color, avatar, audio URL, and sequence index. |
| `SystemSettings` | Singleton runtime configuration row. |
| `auth.User` | Django user account for authenticated operator access. |

## Project Structure

```text
bar_fight/
|-- asset/                  # README screenshots
|-- bar/                    # Main Django app
|   |-- agents/             # Agent prompts, personas, tools, Ollama client
|   |-- services/           # Debate engine, schema, TTS, config helpers
|   |-- static/bar/         # CRT CSS and browser-side JavaScript
|   `-- templates/bar/      # Django templates
|-- barfight/               # Django project settings
|-- media/                  # Generated runtime media
|-- manage.py
|-- requirements.txt
`-- run.bat
```

For the deeper design record, see [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md).

## Notes

- Ollama is required for real AI output. If it is offline, the app reports that
  clearly instead of silently falling back to fake dialogue.
- Generated audio files are written under `media/`.
- SQLite is used by default, so the app is easy to run locally.
- The `crewai` packages are listed in `requirements.txt`, but the active runtime
  path is direct Ollama HTTP. The `crewai_enabled` setting name is legacy.
- Only `wikipedia` and `web_search` are implemented in `bar/agents/tools.py`.
  `conspiracy_db` may appear in older form help text, but it is not registered.
- Audience queues and stop flags are process-local memory. Multi-worker
  deployment would need Redis or another shared state layer.
- The default `admin` / `admin123` credentials are for local development only.

## Stack

Django 4.x, Python 3.10+, SQLite, direct Ollama HTTP, Edge TTS, Django
templates, vanilla JavaScript, Server-Sent Events, Web Audio, Whitenoise, and
CRT-inspired CSS.
