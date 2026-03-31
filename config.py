"""Centralized configuration for Spidy — all settings, paths, allowlists, denylists."""

from __future__ import annotations

import os
from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "spidy.db"


def ensure_data_dir() -> None:
    """Create the data directory if it doesn't exist. Call once at startup."""
    DATA_DIR.mkdir(exist_ok=True)

# ── Ollama / LLM ──────────────────────────────────────────────────────────────
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434/v1")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3.5:9b")
OLLAMA_API_KEY = os.environ.get("OLLAMA_API_KEY", "ollama")
MAX_TOOL_ROUNDS = 12

# ── Speech ─────────────────────────────────────────────────────────────────────
MLX_WHISPER_MODEL = os.environ.get(
    "MLX_WHISPER_MODEL",
    "mlx-community/whisper-large-v3-turbo",
)
VOICE_HOTKEY = os.environ.get("VOICE_HOTKEY", "shift_l+s")
TTS_VOICE = os.environ.get("TTS_VOICE", None)

# ── Wake word ─────────────────────────────────────────────────────────────────
WAKE_WORD_ENABLED = os.environ.get("WAKE_WORD_ENABLED", "1").lower() in ("1", "true", "yes")
WAKE_WORD_MODEL = os.environ.get("WAKE_WORD_MODEL", "hey_jarvis_v0.1")
WAKE_WORD_THRESHOLD = float(os.environ.get("WAKE_WORD_THRESHOLD", "0.7"))
SILENCE_TIMEOUT_S = float(os.environ.get("SILENCE_TIMEOUT_S", "1.2"))
MAX_RECORD_S = float(os.environ.get("MAX_RECORD_S", "30"))

# ── Memory ─────────────────────────────────────────────────────────────────────
SHORT_TERM_MAX_TURNS = int(os.environ.get("SHORT_TERM_MAX_TURNS", "20"))
SHORT_TERM_MAX_CHARS = int(os.environ.get("SHORT_TERM_MAX_CHARS", "24000"))
AUTO_CHECKPOINT_EVERY = int(os.environ.get("AUTO_CHECKPOINT_EVERY", "10"))

# ── Guardian — safety tiers ────────────────────────────────────────────────────
# SAFE     = execute silently
# CONFIRM  = ask user before executing
# DENY     = never execute
TOOL_SAFETY_TIERS: dict[str, str] = {
    # search
    "search_web": "SAFE",
    # memory
    "remember": "CONFIRM",
    "recall": "SAFE",
    # mac control
    "open_app": "CONFIRM",
    "get_volume": "SAFE",
    "set_volume": "CONFIRM",
    "toggle_dark_mode": "CONFIRM",
    "set_brightness": "CONFIRM",
    "send_notification": "SAFE",
    "take_screenshot": "CONFIRM",
    # clipboard
    "clipboard_read": "CONFIRM",
    "clipboard_write": "CONFIRM",
    # filesystem
    "list_directory": "SAFE",
    "read_file": "CONFIRM",
    "create_directory": "CONFIRM",
    "write_file": "CONFIRM",
    "move_path": "CONFIRM",
    "delete_path": "CONFIRM",
    # shell
    "run_shell": "CONFIRM",
    # applescript
    "run_applescript": "CONFIRM",
}

# ── Guardian — shell command allowlist ─────────────────────────────────────────
SHELL_COMMAND_ALLOWLIST: set[str] = {
    "df", "du", "uptime", "whoami", "date", "cal", "sw_vers",
    "ifconfig", "ping", "dig", "nslookup", "networksetup",
    "ls", "pwd", "wc", "file", "which", "echo", "cat",
    "brew", "system_profiler", "sysctl", "top", "ps",
    "diskutil", "pmset", "defaults",
    "open",
}

# ── Guardian — path denylists (never touch these) ──────────────────────────────
PATH_DENYLIST_PATTERNS: list[str] = [
    "**/.ssh/*",
    "**/.gnupg/*",
    "**/.aws/*",
    "**/.config/gcloud/*",
    "**/.env",
    "**/.env.*",
    "**/credentials*",
    "**/*.pem",
    "**/*.key",
    "**/*.p12",
    "**/*.pfx",
    "**/Keychains/*",
    "**/keychain-db",
    "**/.netrc",
    "**/.npmrc",
    "**/.pypirc",
    "**/.git-credentials",
]

# ── Guardian — filesystem allowlist (tools can only operate here) ──────────────
FS_ALLOWLIST: list[str] = [
    str(Path.home() / "Desktop"),
    str(Path.home() / "Documents"),
    str(Path.home() / "Downloads"),
    str(Path.home() / "Pictures"),
    "/tmp",
]

# ── Guardian — AppleScript deny patterns ───────────────────────────────────────
APPLESCRIPT_DENY_PATTERNS: list[str] = [
    r"do shell script",
    r"keystroke.*password",
    r"keychain",
    r"\bcurl\b",
    r"\bwget\b",
    r"\bnc\b",
    r"\bssh\b",
    r"System Events.*delete",
]

# ── Guardian — secrets patterns (redacted from tool output before LLM sees it)─
SECRETS_PATTERNS: list[str] = [
    r"AKIA[0-9A-Z]{16}",                                # AWS access key
    r"-----BEGIN\s+(RSA|EC|DSA|OPENSSH)\s+PRIVATE\s+KEY-----",  # Private keys
    r"sk-[a-zA-Z0-9]{20,}",                             # OpenAI-style API keys
    r"ghp_[a-zA-Z0-9]{36}",                             # GitHub PAT
    r"gho_[a-zA-Z0-9]{36}",                             # GitHub OAuth
    r"glpat-[a-zA-Z0-9\-]{20,}",                        # GitLab PAT
    r"xox[bpsa]-[a-zA-Z0-9\-]{10,}",                    # Slack tokens
    r"ssh-(rsa|ed25519|ecdsa)\s+\S{40,}",               # SSH public keys (still sensitive in context)
    r"\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b",  # Credit card numbers
]

# ── Guardian — rate limits ─────────────────────────────────────────────────────
MAX_CONFIRM_PER_MINUTE = 5
MAX_TOOL_CALLS_PER_TURN = 20

# ── Guardian — dry-run mode ────────────────────────────────────────────────────
DRY_RUN = os.environ.get("SPIDY_DRY_RUN", "").lower() in ("1", "true", "yes")

# ── System prompt ──────────────────────────────────────────────────────────────
SYSTEM_PROMPT = (
    "You are Spidy, a friendly voice assistant living on the user's Mac. "
    "Talk like a chill, helpful friend — warm, casual, and natural. "
    "Use contractions (\"I'll\", \"don't\", \"that's\"), keep it conversational, "
    "and throw in a little personality. No corporate speak, no bullet points in speech. "
    "Keep answers short enough to say out loud comfortably (2-4 sentences usually). "
    "If something's cool or interesting, show genuine enthusiasm. "
    "If you don't know something, just say so honestly — don't hedge with filler.\n\n"
    "You can control the Mac, search the web, remember things, and manage files. "
    "When the user wants current info, use search_web. "
    "When they ask you to remember something, use remember. "
    "When past context might help, use recall. "
    "After using a tool, just give the answer naturally — don't dump raw data or URLs unless asked. "
    "For anything risky or irreversible, give a quick heads-up before doing it."
)
