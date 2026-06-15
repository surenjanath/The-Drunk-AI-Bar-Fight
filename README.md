# The Drunk AI Bar Fight 🍺 — ASCII Terminal Edition

A local-first, multi-agent AI toy. Three drunk AI personas — **The Aggressive**,
**The Reasonable**, and **The Dumb** — argue about a topic in a dive bar while
**The Bartender** keeps order and, at last call, declares a winner. Output
streams to a zero-lag, CRT-styled web terminal rendered entirely in **ASCII**
with synchronized **text-to-speech**.

> **Every line is generated live by a local LLM (Ollama).** There is no demo or
> canned content — the agents actually argue, reply to each other by name, and
> ground claims with web/Wikipedia search.

## Requirements

- Python 3.10+
- [**Ollama**](https://ollama.com) running locally with a model pulled:
  ```bash
  ollama pull llama3.2
  ```

## Quick start

```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py setup_bar
.venv\Scripts\python manage.py runserver
```

Or double-click **`run.bat`** on Windows.

Make sure Ollama is running, then open <http://127.0.0.1:8000/> — login
**admin / admin123**, hit **THE BAR**, then **START THE BRAWL**. The OLLAMA
status chip turns green when the model is reachable.

## How it works

| Layer | What it does |
|-------|--------------|
| **Orchestration** (`bar/services/debate_engine.py`) | Round-robins the roster, assigns each agent a stance, and lets them interrupt each other. Requires Ollama; stops with a clear error if it's offline. |
| **Agents** (`bar/agents/crew.py`) | Each turn is a live Ollama call, prompted with the running transcript + who just spoke so replies flow like a real argument. |
| **Tools** (`bar/agents/tools.py`) | `web_search`, `wikipedia`, `conspiracy_db` ground the AI's claims. |
| **The Bartender** | Also AI-generated — nudges every few turns and delivers the closing verdict (winner chosen from live fight stats). |
| **TTS** (`bar/services/tts_service.py`) | **Edge-TTS** renders each line to audio; the URL rides along on the payload. |
| **Streaming** (`bar/views.py::stream`) | `StreamingHttpResponse` emits Server-Sent Events, one JSON turn at a time. |
| **ASCII engine** (`bar/static/bar/js/`) | `EventSource` → audio queue → synchronized ASCII frame swaps + the **Drunk Matrix** sway + word-by-word crawl with mid-speech cut-offs. |

### Output schema

```json
{
  "speaker_id": "agent_aggressive-andy",
  "display_name": "Aggressive Andy",
  "dialogue": "Oh come ON, Rita — tinfoil through the Van Allen belt?!",
  "physical_action": "table_slam",
  "slur_level": 8,
  "interrupt": true,
  "audio_url": "/media/tts/ab12cd34.mp3"
}
```

## Features

- **Configuration Hub** — topic, pacing, model, AI/TTS toggles.
- **Agent Studio** — full CRUD over the roster (persona, voice, tools, slur, avatar, color).
- **Audience participation** — heckle the agents; the Bartender relays it.
- **Stop control**, **random topic 🎲**, **tension meter**, **live verdict + stats**.
- **Transcript Hall of Fame** — induct, vote on, and replay the funniest brawls.

## Stack

Django 4.x · SQLite · **Ollama** (required) · Edge-TTS · Vanilla JS + SSE · CRT CSS.
