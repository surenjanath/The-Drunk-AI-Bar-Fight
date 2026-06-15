# SYSTEM_ARCHITECTURE.md

> **Living source of truth** for **The Drunk AI Bar Fight** — a local-first, multi-agent AI orchestration platform where intoxicated personas argue in a CRT-styled ASCII terminal while a Bartender referee declares a winner.
>
> **Document version:** 1.4.0  
> **Last updated:** 2026-06-14  
> **Primary codebase entry:** `bar_fight/bar/services/debate_engine.py` → `bar_fight/bar/agents/crew.py` → `bar_fight/bar/agents/ollama_client.py`

---

## System Overview

### Purpose

The Drunk AI Bar Fight is an interactive entertainment and orchestration demo. Three configurable AI personas — **The Aggressive**, **The Reasonable**, and **The Dumb** — debate a user-chosen topic in a dive-bar setting. A fourth persona, **The Bartender**, intervenes periodically and delivers a closing verdict. Every spoken line is generated live by a **local Ollama LLM**; there is no canned or demo dialogue fallback.

The platform exposes:

- A **CRT-styled web terminal** with ASCII avatars, synchronized text-to-speech, and interrupt-driven argument flow
- An **Agent Studio** for CRUD over personas, voices, tools, and visual identity
- A **Configuration Hub** for runtime pacing, model selection, and feature toggles
- A **Transcript Hall of Fame** for saving, voting on, and replaying past brawls

### Primary Users

| User | Role | Typical actions |
|---|---|---|
| **Operator / demo host** | Authenticated Django user (`admin` by default) | Start/stop brawls, configure agents, manage settings, induct debates into Hall of Fame |
| **Audience member** | Same authenticated session on the terminal page | Heckle via audience comment box; comments are relayed by the Bartender |
| **Public visitor** | Unauthenticated | View landing page and Hall of Fame; cannot start live debates |

### Core Lifecycle Flow (Input → Output)

```
1. SETUP
   Operator runs setup_bar → default roster + admin user + SystemSettings seeded
   Ollama must be running locally with a pulled model (e.g. llama3.2)

2. CONFIGURE (optional)
   Operator edits SystemSettings (model, turns, TTS) and Agent roster in Agent Studio

3. START
   Operator logs in → /bar/ terminal → enters topic → POST /bar/start/
   → Debate row created (status=idle → running)

4. ORCHESTRATE (server-side generator loop)
   GET /bar/stream/<debate_id>/ opens SSE connection
   debate_engine.run_debate() loop:
     a. Check Ollama online + AI enabled
     b. Assign stances (conversation.init_state)
     c. For each turn (up to max_turns):
        - Drain audience heckle queue (if any) → Bartender wrapper line
        - Maybe interrupt (heat-weighted) → `conversation.pick_responder()` chooses who cuts in
        - crew.generate_turn() → Ollama chat + optional tool grounding
        - schema.parse_turn() → sanitize JSON dialogue
        - tts_service.synthesize() → Edge-TTS MP3 cached in media/tts/
        - Turn persisted to SQLite → SSE payload yielded
        - Every N rounds: Bartender nudge via crew.generate_bartender()
     d. Closing verdict: Bartender picks winner from argument (LLM) or stats fallback
     e. Debate marked finished; verdict + stats SSE event

5. RENDER (client-side)
   terminal.js EventSource receives JSON turns
   → turn queue → synchronized audio + ASCII frame animation + word crawl
   → tension meter updates → verdict panel on finish

6. PERSIST & REPLAY
   Full transcript stored as Turn rows
   → Hall of Fame induction, voting, replay via /replay/<id>/data/
```

### System Boundary Diagram

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                         EXTERNAL SYSTEMS (outside repo)                       │
│   Ollama (local LLM)  │  Edge-TTS (Microsoft neural voices)  │  Wikipedia   │
│   DuckDuckGo API      │  Operator browser (SSE + Web Audio)                   │
└────────────┬──────────────────────────┬───────────────────────┬──────────────┘
             │ HTTP /api/chat           │ async MP3 synth       │ HTTP lookups
             ▼                          ▼                       ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  PRESENTATION LAYER — Django templates + static assets                        │
│  landing │ login │ terminal (CRT) │ config │ agent_studio │ hall_of_fame     │
│  terminal.js (SSE client) │ ascii.js (avatar frames) │ crt.css               │
└────────────────────────────────────┬─────────────────────────────────────────┘
                                     │ HTTP (session auth, CSRF on POST)
                                     ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  APPLICATION LAYER — bar/views.py                                           │
│  Page renders │ POST start/stop/audience │ SSE stream │ JSON helpers         │
└────────────────────────────────────┬─────────────────────────────────────────┘
                                     │
                                     ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  ORCHESTRATION LAYER — bar/services/debate_engine.py                        │
│  Turn loop │ interrupt logic │ audience queue │ stop signals │ fight stats   │
│  In-memory: _AUDIENCE[debate_id], _STOP set (process-local, not persisted) │
└───────────────┬──────────────────────────────┬───────────────────────────────┘
                │                              │
                ▼                              ▼
┌───────────────────────────┐    ┌─────────────────────────────────────────────┐
│  AGENT LAYER              │    │  SERVICE LAYER                              │
│  crew.py (turn gen)       │    │  schema.py (JSON parse/sanitize)            │
│  personas.py (prompts)    │    │  tts_service.py (audio pipeline)            │
│  ollama_client.py (LLM)   │    │  speech_text.py (TTS normalization)         │
│  tools.py (grounding)     │    │  config.py (runtime_config singleton)       │
│  conversation.py (stance) │    │                                             │
│  bartender.py (stats)     │    │                                             │
└───────────────┬───────────┘    └──────────────────────┬──────────────────────┘
                │                                         │
                └─────────────────┬───────────────────────┘
                                  ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│  DATA LAYER — SQLite (db.sqlite3) via Django ORM                            │
│  Agent │ Debate │ Turn │ SystemSettings │ auth.User                         │
│  Media files: media/tts/<hash>.mp3 (TTS cache, content-addressed)           │
└──────────────────────────────────────────────────────────────────────────────┘
```

---

## Technology Stack

| Layer | Technology | Version / Notes |
|---|---|---|
| **Frontend** | Django server-rendered HTML templates | No SPA framework |
| | Vanilla JavaScript (`terminal.js`, `ascii.js`) | SSE via `EventSource`, Web Audio API |
| | CRT CSS (`crt.css`) | Phosphor-green terminal aesthetic |
| **Backend** | Django | `>=4.2,<5` (monolith, single app `bar`) |
| | Python | 3.10+ |
| | WSGI dev server / optional Gunicorn | `runserver` locally; `gunicorn` in requirements |
| **Database** | SQLite | Default `bar_fight/db.sqlite3`; path overridable via `SQLITE_PATH` env |
| | Django ORM + migrations | 3 migrations (`0001`–`0003`) |
| **LLM / Orchestration** | Ollama HTTP API | `/api/chat` (primary), `/api/tags` (health) |
| | Direct HTTP client | `bar/agents/ollama_client.py` — **not** active CrewAI framework usage |
| | `crewai` package | Listed in `requirements.txt` but unused in runtime path; `crewai_enabled` flag means "AI agents on" |
| **Text-to-Speech** | Edge-TTS (`edge-tts`) | Microsoft neural voices; cached MP3s under `media/tts/` |
| **Agent Tools** | Wikipedia REST API | `en.wikipedia.org` search + page summary |
| | DuckDuckGo Instant Answer API | `api.duckduckgo.com` |
| **Static / Media** | Whitenoise (optional) | Compressed static in production if installed |
| | Django `FileSystemStorage` | TTS audio files |
| **Deployment** | Local-first | Windows `run.bat` one-click launcher |
| | Environment config | `python-dotenv` + `.env` (see `.env.example`) |
| | No Docker / cloud stack in repo | Single-process Django; no Celery/Redis |

### Key Third-Party Libraries

| Package | Purpose |
|---|---|
| `Django` | Web framework, ORM, auth, admin |
| `requests` | Ollama client, Wikipedia, DuckDuckGo |
| `edge-tts` | Neural TTS synthesis |
| `python-dotenv` | Load `.env` at startup |
| `whitenoise` | Optional production static serving |
| `gunicorn` | Optional production WSGI server |
| `crewai`, `crewai-tools` | Declared dependency; **not wired into active code path** |

---

## Core Services & Modules

### Repository Layout

```
Drunken_AI/
├── SYSTEM_ARCHITECTURE.md          ← this document (workspace root)
└── bar_fight/                      ← Django project root
    ├── manage.py
    ├── requirements.txt
    ├── run.bat                       ← Windows bootstrap + runserver
    ├── .env.example
    ├── db.sqlite3                    ← runtime DB (created on migrate)
    ├── media/tts/                    ← TTS cache (created on first synthesis)
    ├── barfight/                     ← Django project package
    │   ├── settings.py
    │   ├── urls.py
    │   ├── wsgi.py
    │   └── asgi.py
    └── bar/                          ← sole custom Django app
        ├── models.py
        ├── views.py
        ├── urls.py
        ├── forms.py
        ├── admin.py
        ├── context_processors.py
        ├── agents/                   ← LLM personas, prompts, tools
        ├── services/                 ← orchestration, TTS, schema, config
        ├── management/commands/
        │   └── setup_bar.py
        ├── migrations/
        ├── templates/bar/
        └── static/bar/
            ├── css/crt.css
            └── js/{terminal.js, ascii.js}
```

### Module Responsibilities & Communication

#### `bar/views.py` — HTTP boundary

| Endpoint | Method | Auth | Delegates to |
|---|---|---|---|
| `/` | GET | Public | `landing` — roster preview + hall snippets |
| `/login/` | GET/POST | Public | Django `authenticate` / `login` |
| `/logout/` | GET | Public | `logout` |
| `/bar/` | GET | Login required | `terminal` — main stage |
| `/bar/start/` | POST | Login required | Creates `Debate`, returns `{debate_id}` |
| `/bar/stream/<id>/` | GET (SSE) | Login required | `debate_engine.run_debate()` generator |
| `/bar/audience/<id>/` | POST | Login required | `debate_engine.submit_audience_comment()` |
| `/bar/stop/<id>/` | POST | Login required | `debate_engine.request_stop()` |
| `/bar/random-topic/` | GET | Public | `topics.random_topic()` |
| `/config/` | GET/POST | Login required | `SystemSettingsForm` |
| `/ollama/test/` | GET | Login required | `ollama_client.is_online()` |
| `/studio/` | GET | Login required | Agent list |
| `/studio/new/`, `/studio/<pk>/` | GET/POST | Login required | `AgentForm` CRUD |
| `/studio/<pk>/delete/` | POST | Login required | Agent delete |
| `/hall/` | GET | Public | Hall of Fame listing |
| `/hall/<id>/save/` | POST | Login required | Induct debate |
| `/hall/<id>/vote/` | POST | Public | Increment vote counter |
| `/replay/<id>/` | GET | Public | Terminal template in replay mode |
| `/replay/<id>/data/` | GET | Public | JSON transcript bundle |

**Streaming contract:** `StreamingHttpResponse` with `Content-Type: text/event-stream`. Each event is `data: <json>\n\n`.

#### `bar/services/debate_engine.py` — Orchestration core

- Owns the main `run_debate(debate)` generator consumed by the SSE view
- Maintains **in-process** state:
  - `_AUDIENCE: dict[int, queue.Queue[str]]` — heckle queue per debate
  - `_STOP: set[int]` — stop requests per debate
- Turn selection: **smart responder** via `conversation.pick_responder()` (weighted by archetype, stance opposition, speak balance, audience heckles) — not strict round-robin
- Interrupts: heat-weighted via `conversation.should_interrupt()` (base ~22%, up to ~48% when bar is heated)
- Conversation state: `heat`, `speak_counts`, `off_topic_streak`, beat arc, mood, reply threading in `conversation.build_reply_context()`
- Anti-drift: when `off_topic_streak >= 2`, injects Bartender redirect turn before normal cadence
- SSE turn payloads enriched with `beat`, `round` (bartender cycles), `turn_total`
- Escalating intoxication: `_slur_for()` uses base slur + heat + lines spoken
- Fight stats tallied per speaker for verdict fallback
- Yields event types: `start`, `turn`, `verdict`, `error`

#### `bar/agents/crew.py` — Turn generation

Calls `ollama_client.chat()` with multi-turn message history (`conversation.build_chat_messages()`):
- **System prompt:** agent `persona_prompt` + optional tool context
- **Chat history:** last 10 transcript lines as alternating user/assistant roles
- **User prompt:** `build_turn_prompt()` with `>>> RESPOND TO THIS` reply targeting from `conversation.build_reply_context()`
- Archetype-specific temperature (reasonable 0.72, aggressive 0.95, dumb 0.92)
- Output parsed by `schema.parse_turn()`; verdict winner extracted via `schema.extract_winner()`

#### `bar/agents/ollama_client.py` — LLM transport

- Health: `GET {base}/api/tags`
- Generation: `POST {base}/api/chat` with `stream: false`
- `chat(messages)` — multi-turn history for agent lines; `generate()` — single-shot for Bartender
- Raises `LLMUnavailableError` on failure (no silent fallback)
- Config sourced from `runtime_config()` (DB), not raw env at call time

#### `bar/agents/tools.py` — Grounding

| Tool name | Implementation | Registered |
|---|---|---|
| `wikipedia` | Wikipedia search + summary | Yes |
| `web_search` | DuckDuckGo instant answers | Yes |
| `conspiracy_db` | — | **Referenced in forms/README but NOT implemented** |

Tools run against the latest non-system dialogue line; failures return empty string silently.

#### `bar/agents/personas.py` — Prompt engineering

- `DEFAULT_ROSTER` — seed data for `setup_bar` (Andy, Rita, Dave)
- `BARTENDER` — static persona dict (not a DB model)
- `build_turn_prompt()` — thread continuation, beat guidance, drift steer, stance/concession/alliance hints, interrupt instructions
- `build_bartender_prompt()` — reactive nudge/verdict/redirect modes; must reference clash or topic (not generic filler)

#### `bar/agents/conversation.py` — Threading & speaker selection

- `init_state()` — stances, `heat`, `speak_counts`, per-agent `mood`, `off_topic_streak`, reply tracking
- `current_beat()` — 5-state arc: `opening | clash | escalate | climax | last_call` (replaces 3-state phase)
- `pick_responder()` — weighted next speaker (not round-robin)
- `should_interrupt()` — heat/long-line/action-based interrupt chance
- `build_reply_context()` — last line to respond to, beat, drifting flag, audience heckle
- `detect_drifting()` / `topic_relevance()` — anti-drift tracking from generalized topic keywords
- `build_chat_messages()` — Ollama multi-turn history window
- `record_turn()` / `record_audience()` — update heat, mood, off-topic streak, and threading state
- `tool_query()` — richer search query from recent thread

#### `bar/agents/bartender.py` — Non-LLM Bartender helpers

- `audience_line()` — wraps heckle text (not AI-generated)
- `build_redirect_line()` — deterministic off-topic redirect when `off_topic_streak >= 2`
- `pick_winner(stats)` — deterministic chaos scoring fallback when LLM verdict fails

#### `bar/services/schema.py` — Output contract enforcement

Parses LLM JSON into:

```json
{
  "dialogue": "string (max 600 chars, sanitized)",
  "physical_action": "idle | table_slam | point_finger | drink | stumble | throw_chair | shrug | facepalm | fists_up | fall_over",
  "slur_level": 0-10
}
```

Strips banned tokens (tool names, JSON field names) so TTS never reads metadata aloud.

- `topic_keywords()` / `line_matches_topic()` — derive relevance nouns from any topic (not hardcoded lists)
- `dialogue_quality_issues()` — off-topic retry from turn 1; `repetition_issues()` for reused openers and `"You're X, Name!"` template
- `_normalize_unicode()` — maps `\ufffd` to em dash; normalizes smart quotes/dashes before persist

#### `bar/services/tts_service.py` — Audio pipeline

1. `normalize_for_speech()` — numbers → words, pause trimming
2. SHA1 cache key from `voice|rate|pitch|spoken_text`
3. `edge_tts.Communicate.save()` → `media/tts/<hash>.mp3`
4. Returns `/media/tts/<hash>.mp3` URL or `""` if disabled/failed

#### `bar/services/config.py` — Runtime settings

`runtime_config()` → `SystemSettings.load()` (singleton row `pk=1`). DB is source of truth; Django `settings.py` env vars seed defaults on first create only.

#### `bar/static/bar/js/terminal.js` — Client orchestration

- `EventSource` → `handlePayload()` → turn queue (SSE turns include `beat`, `round`, `turn_total`)
- `playTurn()` synchronizes: audio duration, ASCII animation (`BarAscii.drunkMatrix`), word-by-word crawl
- Speaking spotlight: dims non-active fighters, glows active avatar, speech bubble above speaker
- Fight HUD: `ROUND n` + beat label; "the bar simmers…" pulse while prefetching next line
- Colored crawl lines per speaker, inline action badges, jump-to-latest when scrolled up
- `showVerdict()` — winner spotlight, ASCII flourish, phosphor stat bars
- `comfort-mode` toggle — reduced scanlines/contrast for readability
- Supports mid-speech interrupt cut-off when next queued turn has `interrupt: true`
- `checkOllama()` polls `/ollama/test/` for status chip
- `BarTerminal.replay()` for Hall of Fame playback

#### `bar/static/bar/js/ascii.js` — Visual engine

Pure-text avatar poses keyed by `avatar_key` + `physical_action`. No canvas/WebGL.

#### `bar/management/commands/setup_bar.py` — Bootstrap

Creates `admin` / `admin123`, enables `crewai_enabled`, seeds `DEFAULT_ROSTER` agents.

**After persona/prompt changes in code**, re-run to sync SQLite roster:

```bash
cd bar_fight && python manage.py setup_bar
```

Then restart Django and hard-refresh the terminal (`Ctrl+Shift+R`).

### Inter-Module Communication Summary

```
Browser ──SSE──► views.stream ──iter──► debate_engine.run_debate
                                              │
                    ┌─────────────────────────┼─────────────────────────┐
                    ▼                         ▼                         ▼
              conversation.init_state    crew.generate_turn        tts_service.synthesize
                    │                         │                         │
                    │                    ollama_client.generate          │
                    │                         │                         │
                    │                    tools.run_tools (optional)       │
                    │                         │                         │
                    └─────────────────────────┼─────────────────────────┘
                                              ▼
                                    Turn.objects.create (SQLite)
                                              │
                                    yield SSE JSON ──► terminal.js queue
```

---

## Data Models & State Management

### Database Schema (Django ORM)

#### `Agent` — Roster persona

| Field | Type | Description |
|---|---|---|
| `slug` | SlugField (unique) | Machine id; `speaker_id` = `agent_{slug}` |
| `display_name` | CharField(80) | UI + prompt name |
| `archetype` | choices | `aggressive`, `reasonable`, `dumb`, `custom` |
| `persona_prompt` | TextField | Ollama system prompt |
| `voice_profile` | CharField(80) | Edge-TTS voice id |
| `voice_rate` | CharField(12) | e.g. `+14%` |
| `voice_pitch` | CharField(12) | e.g. `-3Hz` |
| `allowed_tools` | JSONField (list) | e.g. `["web_search", "wikipedia"]` |
| `base_slur_level` | 0–10 | Starting intoxication |
| `avatar_key` | choices | `brawler`, `scholar`, `goon`, `bartender` |
| `accent_color` | CharField(16) | Hex phosphor color |
| `order` | int | Turn rotation order |
| `is_active` | bool | Included in brawls when true |
| `created_at` | datetime | Auto |

#### `Debate` — One bar argument session

| Field | Type | Description |
|---|---|---|
| `topic` | CharField(240) | Argument subject |
| `status` | choices | `idle`, `running`, `finished`, `failed` |
| `max_turns` | int | Turn cap for this session |
| `used_ai` | bool | True when Ollama was used |
| `created_at` / `finished_at` | datetime | Lifecycle timestamps |
| `created_by` | FK → User (nullable) | Operator |
| `winner_name` | CharField(80) | Bartender verdict winner |
| `verdict_text` | TextField | Closing dialogue |
| `in_hall_of_fame` | bool | Inducted flag |
| `hall_title` | CharField(160) | Display title in hall |
| `votes` | int | Public vote counter |

#### `Turn` — Single dialogue line (persisted output schema)

| Field | Type | Description |
|---|---|---|
| `debate` | FK → Debate | Parent session |
| `index` | int | Sequential turn number |
| `agent` | FK → Agent (nullable) | Null for system/Bartender lines |
| `speaker_id` | CharField(80) | e.g. `agent_aggressive-andy` |
| `display_name` | CharField(80) | Speaker label |
| `dialogue` | TextField | Spoken text |
| `physical_action` | CharField(40) | ASCII animation key |
| `slur_level` | 0–10 | Intoxication at this line |
| `accent_color` | CharField(16) | Line color |
| `avatar_key` | CharField(20) | ASCII avatar |
| `is_system` | bool | Bartender / audience relay |
| `audio_url` | CharField(300) | `/media/tts/...` path |
| `created_at` | datetime | Auto |

`Turn.to_payload()` adds SSE fields; `interrupt` is runtime-only (not stored).

#### `SystemSettings` — Singleton configuration (`pk=1`)

| Field | Type | Default | Description |
|---|---|---|---|
| `crewai_enabled` | bool | false | **AI master switch** (misnamed; controls Ollama path) |
| `ollama_base_url` | CharField(200) | `http://127.0.0.1:11434` | Ollama endpoint |
| `ollama_model` | CharField(80) | `llama3.2` | Model name |
| `tts_enabled` | bool | true | TTS on/off |
| `tts_engine` | CharField(20) | `edge` | Only `edge` implemented |
| `default_topic` | CharField(240) | Moon landing question | Terminal default |
| `max_turns` | int | 12 | Default debate length |
| `bartender_every` | int | 4 | Rounds between Bartender nudges |
| `updated_at` | datetime | auto | Last config change |

#### `auth.User` (Django built-in)

Used for operator login. Created by `setup_bar` as superuser `admin`.

### SSE Event Payloads (Runtime, not DB tables)

| Event | Key fields |
|---|---|
| `start` | `debate_id`, `topic`, `used_ai` |
| `turn` | Full turn payload + `interrupt` bool |
| `verdict` | `winner`, `verdict`, `stats`, `stopped`, `turns` |
| `error` | `message` |

**Turn payload (API contract):**

```json
{
  "speaker_id": "agent_aggressive-andy",
  "display_name": "Aggressive Andy",
  "dialogue": "Oh come ON, Rita — tinfoil through the Van Allen belt?!",
  "physical_action": "table_slam",
  "slur_level": 8,
  "accent_color": "#ff5f57",
  "avatar_key": "brawler",
  "is_system": false,
  "audio_url": "/media/tts/ab12cd34.mp3",
  "index": 3,
  "interrupt": true
}
```

### State Management Layers

| Layer | What is stored | Lifetime | Location |
|---|---|---|---|
| **Persistent** | Agents, debates, turns, settings, users | Indefinite | SQLite + `media/tts/` |
| **Debate runtime (server)** | Transcript, fight stats, stance map, heat, speak counts, reply threading | Single SSE connection | `debate_engine.run_debate()` + `conversation` state dict |
| **Ephemeral (server)** | Audience queue, stop flag | Per debate, process memory | `_AUDIENCE`, `_STOP` module globals |
| **Client** | Turn queue, tension meter, EventSource handle | Browser session tab | `terminal.js` closures |

**Important:** Audience queues and stop signals are **not** shared across multiple Django worker processes. A multi-worker Gunicorn deployment would need Redis or similar — not implemented today.

### Configuration Precedence

1. `SystemSettings` DB row (edited via `/config/` or Django admin) — **runtime authority**
2. Django `settings.py` env-backed defaults — seed values + TTS rate boost (`TTS_RATE_BOOST`)
3. `.env` file — loaded at startup via `python-dotenv`

---

## Security & Authentication

### Authentication Model

- **Mechanism:** Django session authentication (cookie-based)
- **Login:** `/login/` — standard username/password form
- **Protected routes:** `@login_required` on terminal, config, agent studio, debate control endpoints
- **Public routes:** Landing, Hall of Fame (view/vote), replay data, random topic
- **Default credentials:** `admin` / `admin123` (created by `setup_bar`) — **must be changed for any non-local deployment**

### Authorization

- No role-based permissions beyond Django's `is_staff` / superuser for `/admin/`
- All authenticated users have equal access to start debates, edit agents, and change system settings
- Hall of Fame voting is unauthenticated (no vote deduplication)

### API Keys & Secrets

| Secret | Storage | Risk |
|---|---|---|
| `SECRET_KEY` | `.env` / env var; insecure dev default in `settings.py` | Session forgery if exposed |
| Ollama | No API key (local trust boundary) | Assumes localhost |
| Edge-TTS | No API key (public Microsoft endpoint) | Network dependency |
| Wikipedia / DuckDuckGo | No keys | Rate limits possible |

### CSRF Protection

All state-changing POST endpoints require Django CSRF token. `terminal.js` reads `csrftoken` cookie and sends `X-CSRFToken` header.

### Sensitive Data Handling

- No PII collection beyond Django user accounts
- Debate transcripts stored in SQLite without encryption
- TTS cache files are content-derived hashes (no user data in filename)
- `DEBUG=true` by default — exposes stack traces; disable in production
- `ALLOWED_HOSTS` defaults to localhost only

### Content Safety

- Personas prompt for bar-style profanity; no server-side content moderation
- `schema.sanitize_dialogue()` strips tool/metadata leakage from LLM output
- Audience comments truncated to 200 characters server-side

---

## Current State & Known Limitations

### Fully Functional

| Capability | Status |
|---|---|
| Live multi-agent debate via Ollama | ✅ Required; fails clearly if offline |
| SSE streaming to CRT terminal | ✅ |
| ASCII avatar animation + Drunk Matrix sway | ✅ |
| Edge-TTS synchronized playback | ✅ (graceful silent fallback) |
| Agent Studio CRUD | ✅ |
| Configuration Hub | ✅ |
| Audience heckle injection | ✅ |
| Stop / last-call control | ✅ |
| Bartender nudges + AI verdict | ✅ with stats fallback |
| Hall of Fame save / vote / replay | ✅ |
| Ollama health chip | ✅ |
| Wikipedia + DuckDuckGo tool grounding | ✅ |
| Smart conversational threading (reply-to-last-line prompts + Ollama chat history) | ✅ Added v1.1.0 |
| Django admin for all models | ✅ |
| Windows `run.bat` bootstrap | ✅ |

### Mocked, Hardcoded, or Incomplete

| Item | Detail |
|---|---|
| **`conspiracy_db` tool** | Listed in `AgentForm` help text and README; **not in `TOOL_REGISTRY`** |
| **CrewAI framework** | In `requirements.txt` and `crewai_enabled` flag name; runtime uses direct Ollama HTTP only |
| **Demo / canned dialogue** | Explicitly removed — system refuses to run without Ollama |
| **Audience Bartender line** | Template strings in `bartender.audience_line()`, not LLM |
| **Verdict fallback** | `bartender.pick_winner(stats)` when LLM unavailable at close |
| **Topic bank** | 20 hardcoded topics in `topics.py` (not DB-driven) |
| **TTS engine switch** | `tts_engine` field exists; only `"edge"` path implemented |
| **Multi-worker SSE state** | `_AUDIENCE` / `_STOP` are in-process only |
| **Production hardening** | No HTTPS, Docker, Postgres, or secrets management in repo |
| **Vote integrity** | Hall votes are increment-only with no user binding |

### Immediate Next Development Steps

1. **Rename `crewai_enabled`** → `ai_enabled` (or wire actual CrewAI) to reduce confusion
2. **Implement or remove `conspiracy_db`** from forms and docs
3. **Externalize audience/stop state** (Redis/cache) if deploying multi-worker
4. **Rotate default admin password** and document production checklist
5. **Add PostgreSQL option** if transcript volume grows
6. **Rate-limit Hall votes** and optionally require auth
7. **Structured logging** for debate runs (currently console INFO only)

### Technical Debt

- `requirements.txt` comment still says "demo mode without these" for CrewAI — contradicts current no-fallback design
- `context_processors.branding` reads `settings.CREWAI_ENABLED` env, not DB `runtime_config()` — template chip may disagree with Configuration Hub
- README references `conspiracy_db` tool that does not exist
- No automated tests in repo
- SSE stream has no reconnection / resume protocol on client disconnect

---

## The Update Protocol

> **Mandatory instructions for the AI assistant** whenever the user modifies this system. Follow exactly — do not skip steps.

### When to Update This Document

Update `SYSTEM_ARCHITECTURE.md` when ANY of the following occur:

- New feature, endpoint, page, or user-facing capability
- Refactor that moves, renames, or splits modules
- Database schema change (model field add/remove/alter, new model, migration)
- New or removed third-party integration
- Security, auth, or deployment change
- Bug fix that changes documented behavior or limitations
- Removal of mocked/hardcoded behavior (move from Limitations → Functional)

**Do NOT update** for: typo fixes, comment-only changes, dependency version bumps with no behavior change (unless security-relevant).

### How to Update

1. **Read the changed files** — verify actual behavior, not assumptions.
2. **Identify affected sections** — only edit sections that changed; keep unrelated content stable.
3. **Bump document version** using semantic versioning:
   - **MAJOR** (x.0.0): Breaking API/schema changes, architectural rewrites
   - **MINOR** (1.x.0): New features, new models/endpoints, new integrations
   - **PATCH** (1.0.x): Clarifications, limitation removals, small behavior fixes
4. **Update `Last updated`** to the current date (YYYY-MM-DD).
5. **Add a Version History row** (see table below) with version, date, and a one-line summary.
6. **Sync cross-references** — if a module path, endpoint, or schema field changes, grep the full document and update all mentions.
7. **Reconcile limitations** — if a listed limitation is fixed, remove it from "Mocked/Hardcoded" and add to "Fully Functional".
8. **Never delete Version History rows** — append only.
9. **Never change past version descriptions** — history is append-only audit trail.

### Section-Specific Update Rules

| Change type | Sections to update |
|---|---|
| New Django model / field | Data Models, Core Services (if new module), Version History |
| New URL / view | Core Services (`views.py` table), System Overview (if user-facing flow changes) |
| New external API | Technology Stack, System Boundary diagram, Security |
| Orchestration logic change | System Overview lifecycle, Core Services (`debate_engine`), Data Models (if payload changes) |
| Frontend behavior | Core Services (`terminal.js`), System Overview render step |
| Deployment change | Technology Stack, Security, Current State |

### Schema Change Template

When a model changes, append to the relevant model table AND add to Version History:

```
| `<field>` | <type> | <description> | Added in vX.Y.Z |
```

For removed fields, strike through in place or move to a "Removed fields" subsection — do not silently delete.

### Feature Addition Template

When a feature ships, add:

1. One bullet under **Fully Functional** in Current State
2. Module entry under **Core Services** if new file or responsibility
3. Lifecycle step in **System Overview** if it changes input→output flow
4. Version History row

### Review Checklist (AI self-check before finishing)

- [ ] Document version bumped
- [ ] Last updated date current
- [ ] Version History row added
- [ ] No references to removed/wrong project (this is Drunk AI Bar Fight, not Claims AI)
- [ ] Code paths cited match actual files under `bar_fight/`
- [ ] Limitations section reflects post-change reality

---

## Version History

| Version | Date | Summary |
|---|---|---|
| **1.4.0** | 2026-06-14 | Realism & UI overhaul: anti-drift topic anchoring + Bartender redirect; 5-beat argument arcs; mood/concession/alliance hints; repetition guard; reactive Bartender + reliable verdict synthesis; Unicode dash/quote cleanup; SSE `beat`/`round`/`turn_total`; CRT terminal spotlight, speech bubbles, fight HUD, colored crawl, verdict stat bars, comfort mode. Re-run `setup_bar` after deploy. |
| **1.3.2** | 2026-06-14 | Verdict retries + template fallback (no more `...hic...` endings); aggressive archetype mic-share weighting; argument-loop detection with angle-change prompts; fighter panel labels (`DRUNK X/10`) and portable ASCII avatars. |
| **1.3.1** | 2026-06-14 | Replaced JSON output with SAY/DO/DRUNK line format; aggressive leak cutoff; removed heat/profanity metadata from prompts (model was echoing as fake JSON). |
| **1.3.0** | 2026-06-14 | Ollama JSON mode, topic lock/anchor, malformed JSON recovery, bartender echo guard, edgier personas (fuck etc.), shorter AI topics, copy transcript + topic ticker UI. |
| **1.2.0** | 2026-06-14 | AI random topics (Ollama), edgier bar personas + name-lock, JSON/stage-direction cleanup, reply-to-barfly-after-bartender fix, quality retry, procedural bar ambience with TTS ducking. |
| **1.1.0** | 2026-06-14 | Conversation fluency overhaul: smart speaker selection, heat-weighted interrupts, multi-turn Ollama chat history, reply-to-last-line prompts, richer tool queries, updated default personas. |
| **1.0.0** | 2026-06-14 | Initial architecture document for The Drunk AI Bar Fight (`bar_fight/`). Documents Ollama orchestration, SSE terminal, SQLite schema, Edge-TTS pipeline, and known gaps (`conspiracy_db`, CrewAI naming). |
