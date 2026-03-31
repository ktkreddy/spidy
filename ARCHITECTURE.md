# Spidy v2 — Architecture

A fully local, privacy-first voice assistant for macOS.
Everything runs on your machine — no API keys, no cloud, no data leaves your Mac.

```
 ┌─────────────────────────────────────────────────────────────────┐
 │                          main.py                                │
 │                     (orchestration loop)                         │
 │                                                                 │
 │   ┌──────────┐    ┌───────────┐    ┌──────────┐    ┌─────────┐ │
 │   │  Speech   │───▶│    LLM    │───▶│ Guardian │───▶│  Text   │ │
 │   │ to Text   │    │  Engine   │◀──▶│          │    │to Speech│ │
 │   └──────────┘    └───────────┘    └──────────┘    └─────────┘ │
 │        │               │               │                        │
 │        │               ▼               ▼                        │
 │        │         ┌───────────┐   ┌──────────┐                   │
 │        │         │  Memory   │   │  Tools   │                   │
 │        │         │  System   │   │ (20 tools)│                  │
 │        │         └───────────┘   └──────────┘                   │
 │        │                                                        │
 │        ▼                                                        │
 │   ┌──────────┐                                                  │
 │   │ config.py│  (all settings, allowlists, safety tiers)        │
 │   └──────────┘                                                  │
 └─────────────────────────────────────────────────────────────────┘
```

---

## Data Flow (one turn)

```
 ┌────────┐  hold F8   ┌────────────┐  float32   ┌────────────────┐
 │  Mic   │──────────▶│ sounddevice │──────────▶│  MLX Whisper    │
 │        │  release   │ (16 kHz)    │  numpy    │  large-v3-turbo │
 └────────┘            └────────────┘            └───────┬────────┘
                                                         │ text
                                                         ▼
                                              ┌──────────────────┐
                                              │  Auto-Recall     │
                                              │  (FTS5 search    │
                                              │   long-term mem) │
                                              └────────┬─────────┘
                                                       │ context
                                                       ▼
                                              ┌──────────────────┐
                                              │  Short-Term      │
                                              │  Memory          │
                                              │  (sliding window │
                                              │   20 turns /     │
                                              │   24k chars)     │
                                              └────────┬─────────┘
                                                       │ [system, memories, ...history, user]
                                                       ▼
                                              ┌──────────────────┐
                                              │  Ollama          │
                                              │  qwen3.5:9b      │
                                              │  (localhost:11434)│
                                              └────────┬─────────┘
                                                       │
                                          ┌────────────┴────────────┐
                                          │                         │
                                    tool_calls?                 no tools
                                          │                         │
                                          ▼                         │
                           ┌──────────────────────────┐             │
                           │   LLM Engine Defenses    │             │
                           │  • Dedup cache (same      │             │
                           │    call → cached result)  │             │
                           │  • 3 consecutive errors   │             │
                           │    → stop directive       │             │
                           └────────────┬─────────────┘             │
                                        ▼                           │
                                ┌───────────────┐                   │
                                │   Guardian     │                   │
                                │  (5 layers)    │                   │
                                └───────┬───────┘                   │
                                        │                           │
                                  ┌─────┴─────┐                     │
                                  ▼           ▼                     │
                              EXECUTE      BLOCK                    │
                                  │        (error                   │
                                  │        to LLM)                  │
                                  ▼                                 │
                            ┌───────────┐                           │
                            │ Redact    │                           │
                            │ secrets   │                           │
                            │ from      │                           │
                            │ output    │                           │
                            └─────┬─────┘                           │
                                  │                                 │
                                  ▼                                 │
                            result back                             │
                            to Ollama                               │
                            (loop until                             │
                            no more                                 │
                            tool calls)                             │
                                  │                                 │
                                  └───────────┬─────────────────────┘
                                              │ final text
                                              ▼
                                     ┌────────────────────┐
                                     │ Sentence Splitter  │
                                     │ (abbrev-aware)     │
                                     │ ↓ ↓ ↓              │
                                     │ macOS `say`        │
                                     │ (sentence-streamed)│
                                     └────────────────────┘
```

---

## File Structure

```
spidy/
├── main.py                      Orchestration loop — wires everything together
│                                 Supports --resume <session_id> for checkpoint restore
├── config.py                    All settings, env vars, allowlists, denylists
├── guardian.py                  5-layer security gate + SQLite audit log (WAL mode)
├── llm_engine.py                OpenAI-compatible client → Ollama (with dedup + failure escalation)
├── speech_to_text.py            Hold-to-talk + MLX Whisper transcription
├── text_to_speech.py            macOS `say` with sentence-level streaming (abbrev-aware)
│
├── memory/
│   ├── __init__.py
│   ├── short_term.py            Sliding-window buffer (turn + char cap)
│   ├── long_term.py             SQLite + FTS5 full-text search (WAL mode)
│   └── checkpoint.py            Save / load / list session snapshots (WAL mode)
│
├── tools/
│   ├── __init__.py              Auto-aggregates all tool modules (cached dispatch)
│   ├── search.py                search_web — DuckDuckGo
│   ├── mac_control.py           open_app, get/set_volume, toggle_dark_mode,
│   │                            set_brightness, send_notification, take_screenshot
│   │                            (AppleScript-injection-safe)
│   ├── applescript_runner.py    run_applescript — generic macOS scripting
│   ├── clipboard.py             clipboard_read, clipboard_write
│   ├── filesystem.py            list_directory, read_file, write_file,
│   │                            create_directory, move_path, delete_path
│   │                            (AppleScript-injection-safe delete)
│   ├── shell.py                 run_shell — subprocess.run(shell=False) + shlex.split
│   └── memory_tools.py          remember, recall — LLM-callable long-term memory
│
├── data/                        Created at startup via config.ensure_data_dir()
│   └── spidy.db                 SQLite (WAL) — checkpoints, facts (FTS5), audit log
│
├── requirements.txt
└── ARCHITECTURE.md              ← you are here
```

---

## Component Details

### 1. Speech-to-Text (`speech_to_text.py`)

| Setting | Value |
|---------|-------|
| Model | `mlx-community/whisper-large-v3-turbo` (809M params, ~50x realtime on Apple Silicon) |
| Sample rate | 16 kHz mono float32 |
| Input | `sounddevice.InputStream` (live microphone) |
| Hotkey | Hold **F8** to record, release to transcribe (configurable via `VOICE_HOTKEY`) |
| Library | `pynput` for global hotkeys |

### 2. LLM Engine (`llm_engine.py`)

| Setting | Value |
|---------|-------|
| Server | Ollama at `http://localhost:11434/v1` (OpenAI-compatible API) |
| Model | `qwen3.5:9b` (S-tier, supports tool/function calling) |
| Protocol | OpenAI `chat.completions.create()` with `tools=` parameter |
| Tool loop | Up to 12 rounds of tool calls per turn |
| Dedup | Identical `(tool, args)` calls return cached result instantly |
| Failure escalation | After 3 consecutive tool errors, LLM is told to stop and answer |
| Logging | Per-round latency, token usage, finish reason |

### 3. Text-to-Speech (`text_to_speech.py`)

| Setting | Value |
|---------|-------|
| Engine | macOS `say` (built-in, zero-latency startup) |
| Streaming | Sentence-level — text is split on `.!?…` boundaries |
| Abbreviations | `Dr.`, `Mr.`, `Mrs.`, `etc.`, `vs.` — not treated as sentence ends |
| Behavior | First sentence starts speaking immediately; no waiting for full synthesis |
| Voice | Configurable via `TTS_VOICE` env var |

### 4. Memory System (`memory/`)

#### Short-Term Memory (`short_term.py`)
- **In-memory** sliding window of the last 20 user/assistant turns
- **Character budget** of 24,000 chars (prevents context window overflow)
- Eviction triggers on *either* turn or char limit exceeded
- Prepends system prompt before every LLM call
- Serializable for checkpointing

#### Long-Term Memory (`long_term.py`)
- **SQLite + FTS5** (full-text search) — zero external dependencies
- **WAL journal mode** for concurrent reads
- FTS5 virtual table auto-synced via triggers on INSERT/UPDATE/DELETE
- Ranked results using BM25 (built into FTS5)
- Falls back to `LIKE` search if FTS5 query has no matchable tokens
- Soft-delete (facts are never permanently removed)
- **Auto-recall** at each turn start — relevant memories injected as context
- Exposed to the LLM via `remember(fact)` and `recall(query)` tools

#### Checkpoints (`checkpoint.py`)
- SQLite table `checkpoints` — JSON snapshot of full `messages[]` + metadata
- **WAL journal mode**
- **Auto-checkpoint** every 10 turns (configurable via `AUTO_CHECKPOINT_EVERY`)
- **Shutdown checkpoint** saved on Ctrl+C
- **`--resume <session_id>`** flag to restore from latest checkpoint
- Load by checkpoint ID or most recent for a session

### 5. Startup Sequence

1. `config.ensure_data_dir()` — creates `data/` directory
2. **Ollama health check** — sends a ping message, exits with helpful error if unreachable
3. Initialize Guardian, Memory, Checkpoint, LTM
4. Resume from checkpoint if `--resume` flag provided
5. Start microphone + hotkey listener
6. Enter main loop

### 6. Tools (20 registered)

| Tool | Module | Safety Tier |
|------|--------|-------------|
| `search_web` | `search.py` | SAFE |
| `open_app` | `mac_control.py` | CONFIRM |
| `get_volume` | `mac_control.py` | SAFE |
| `set_volume` | `mac_control.py` | CONFIRM |
| `toggle_dark_mode` | `mac_control.py` | CONFIRM |
| `set_brightness` | `mac_control.py` | CONFIRM |
| `send_notification` | `mac_control.py` | SAFE |
| `take_screenshot` | `mac_control.py` | CONFIRM |
| `run_applescript` | `applescript_runner.py` | CONFIRM |
| `clipboard_read` | `clipboard.py` | CONFIRM |
| `clipboard_write` | `clipboard.py` | CONFIRM |
| `list_directory` | `filesystem.py` | SAFE |
| `read_file` | `filesystem.py` | CONFIRM |
| `write_file` | `filesystem.py` | CONFIRM |
| `create_directory` | `filesystem.py` | CONFIRM |
| `move_path` | `filesystem.py` | CONFIRM |
| `delete_path` | `filesystem.py` | CONFIRM |
| `run_shell` | `shell.py` | CONFIRM |
| `remember` | `memory_tools.py` | SAFE |
| `recall` | `memory_tools.py` | SAFE |

### 7. Guardian (`guardian.py`) — 5-Layer Security

Every tool call flows through `guardian.guarded_run()` before execution:

```
 LLM requests tool
       │
       ▼
 ┌─────────────────────────────────────────────┐
 │  Layer 1: Safety Tier                       │
 │  ┌──────┐  ┌─────────┐  ┌──────┐           │
 │  │ SAFE │  │ CONFIRM │  │ DENY │           │
 │  │ pass │  │ ask user│  │ block│           │
 │  └──────┘  └─────────┘  └──────┘           │
 ├─────────────────────────────────────────────┤
 │  Layer 2: Pre-Execution Checks              │
 │  • Shell: shlex.split + allowlist check     │
 │    (28 commands: ls, df, uptime, ping...)   │
 │  • Shell: destructive pattern scan          │
 │    (rm -rf, mkfs, dd if=, diskutil erase)  │
 │  • Paths: denylist (.ssh, .aws, .env...)    │
 │  • Paths: allowlist (Desktop, Documents)    │
 │  • move_path: BOTH src and dest validated   │
 │  • AppleScript: blocked pattern scan        │
 │    (do shell script, curl, keychain...)     │
 ├─────────────────────────────────────────────┤
 │  Layer 3: User Confirmation (CONFIRM tier)  │
 │  • Print action + args to terminal          │
 │  • Wait for [y/N] input                     │
 │  • Rate-limited: max 5 confirms/minute      │
 ├─────────────────────────────────────────────┤
 │  Layer 4: Post-Execution Secrets Scan       │
 │  • AWS keys (AKIA...)                       │
 │  • Private keys (-----BEGIN...)             │
 │  • API tokens (sk-..., ghp_..., xox...)     │
 │  • Credit card numbers                      │
 │  • SSH keys                                 │
 │  All matches → [REDACTED] before LLM sees   │
 ├─────────────────────────────────────────────┤
 │  Layer 5: Audit Log + Rate Limits           │
 │  • Every action → SQLite audit_log (WAL)    │
 │  • Arguments redacted before logging        │
 │  • Max 20 tool calls per turn               │
 │  • Max 5 confirmations per minute           │
 │  • Dry-run mode (SPIDY_DRY_RUN=1)          │
 └─────────────────────────────────────────────┘
       │
       ▼
 Tool executes (or error returned to LLM)
```

#### Injection Prevention

| Surface | Defense |
|---------|---------|
| Shell commands | `shlex.split()` + `subprocess.run(shell=False)` — shell metacharacters are harmless |
| AppleScript strings | `_sanitize_applescript_str()` — escapes `\` and `"` in all user-controlled values |
| `open_app` | Path traversal blocked (`/`, `..`), bumped to CONFIRM tier |
| `delete_path` | AppleScript path sanitized, uses Finder (moves to Trash) |
| `send_notification` | Title and body sanitized before AppleScript embedding |
| `move_path` | Both source AND destination paths validated against denylist + allowlist |

#### Audit Log Schema

```sql
audit_log (
    id, ts, tool_name, arguments,  -- arguments are secret-redacted
    safety_tier,
    verdict,           -- EXECUTED | DENIED | BLOCKED | USER_DENIED | RATE_LIMITED | DRY_RUN
    user_confirmed,    -- 0/1/NULL
    result_preview,    -- first 500 chars
    latency_ms,
    session_id
)
```

---

## Configuration (`config.py`)

All settings are environment-variable overridable:

| Env Variable | Default | Description |
|-------------|---------|-------------|
| `OLLAMA_BASE_URL` | `http://localhost:11434/v1` | Ollama server URL |
| `OLLAMA_MODEL` | `qwen3.5:9b` | LLM model name |
| `MLX_WHISPER_MODEL` | `mlx-community/whisper-large-v3-turbo` | Whisper model repo |
| `VOICE_HOTKEY` | `f8` | Hold-to-talk key (f8/f9/f10/f13) |
| `SHORT_TERM_MAX_TURNS` | `20` | Conversation window size |
| `SHORT_TERM_MAX_CHARS` | `24000` | Max total chars in short-term memory |
| `AUTO_CHECKPOINT_EVERY` | `10` | Auto-save every N turns |
| `SPIDY_DRY_RUN` | `false` | If true, tools print but don't execute |
| `TTS_VOICE` | system default | macOS `say` voice name |

---

## Tech Stack

| Component | Technology | Runs on |
|-----------|-----------|---------|
| Speech-to-text | MLX Whisper large-v3-turbo | Apple Silicon GPU (MLX) |
| LLM | qwen3.5:9b via Ollama | Local (CPU/GPU) |
| Long-term memory | SQLite FTS5 (BM25 ranking, WAL) | Built into Python |
| Structured storage | SQLite (WAL) | Local file |
| Text-to-speech | macOS `say` (sentence-streamed) | Built-in |
| Hotkeys | pynput | System-level |
| Web search | DuckDuckGo (duckduckgo-search) | Public API |

**External dependencies:** 7 pip packages. No ONNX, no gRPC, no Docker.

---

## Prerequisites

```bash
# 1. Ollama
brew install ollama
ollama pull qwen3.5:9b
ollama serve

# 2. Python environment
cd spidy
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. macOS permissions
#    System Settings → Privacy & Security → Accessibility → enable Terminal/Cursor
#    System Settings → Privacy & Security → Microphone → enable Terminal/Cursor

# 4. Run
python main.py                          # fresh session
python main.py --resume <session_id>    # resume previous session
```

---

## Future Roadmap

| Phase | Capability | Tech |
|-------|-----------|------|
| Wake word | "Hey Spidy" instead of F8 | Silero VAD or Porcupine |
| LLM streaming TTS | Speak tokens as they generate | `stream=True` + sentence chunking |
| Screen awareness | LLM can "see" the screen | `screencapture` → Ollama `llava` |
| Scheduled tasks | "Remind me at 3pm" | APScheduler |
| Multi-step plans | Chained tool execution | LangGraph StateGraph |
| Plugin system | Drop-in Python tool files | Auto-discovery in `tools/` |
| Web dashboard | Live conversation + metrics | FastAPI + WebSocket |
| Calendar / Messages | Read calendar, send iMessages | AppleScript → Calendar.app / Messages.app |
