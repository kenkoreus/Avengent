"""Configuration is read explicitly at startup."""

import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"


def snowflake(env, key):
    value = env.get(key, "").strip()
    if not (value.isascii() and value.isdigit() and len(value) <= 19 and 0 < int(value) < 2**63):
        raise ValueError(key)
    return int(value)


def config(env):
    token = env.get("DISCORD_BOT_TOKEN", "").strip()
    if not token or token == "put_your_token_here" or any(c.isspace() for c in token):
        raise ValueError("DISCORD_BOT_TOKEN")
    return token, snowflake(env, "DISCORD_GUILD_ID"), snowflake(env, "DISCORD_ADMIN_ID"), database_path(env)


def worker_mode(env):
    mode = env.get("WORKER_MODE", "embedded").strip().lower()
    if mode not in ("embedded", "external"):
        raise ValueError("WORKER_MODE")
    return mode


def database_path(env):
    legacy = ROOT / "avengent.sqlite3"
    default = legacy if legacy.exists() else ROOT / "data" / legacy.name
    path = env.get("DATABASE_PATH", str(default)).strip()
    database = ROOT / path
    if not path or path == ":memory:" or database.is_dir() or not database.parent.is_dir():
        raise ValueError("DATABASE_PATH")
    return database


@dataclass
class Settings:
    model: str
    key: str = field(repr=False)
    daily: int = 10
    maximum: int = 6
    retries: int = 1
    input_limit: int = 32000
    output_limit: int = 6000
    search: bool = True
    improvement_rounds: int = 2
    timeout_seconds: int = 90
    crossref: bool = False
    rpm: int = 12
    tpm: int = 200000
    use_buffer: bool = True
    semantic_review: bool = False
    idea_review: bool = True

    @classmethod
    def read(cls, env):
        if env.get("AI_ENABLED", "false").lower() != "true":
            return None
        model = env.get("GEMINI_MODEL", "")
        key = env.get("GEMINI_API_KEY", "").strip()
        if not re.fullmatch(r"gemini-[a-z0-9.-]{2,70}", model) or not key or any(c.isspace() for c in key):
            raise ValueError("Gemini configuration")

        def limit(name, default, ceiling, low=1):
            value = int(env.get(name, default))
            if not low <= value <= ceiling:
                raise ValueError(name)
            return value

        return cls(
            model,
            key,
            limit("AI_DAILY_CALLS", 10, 500),
            limit("AI_TASK_CALLS", 6, 20),
            limit("AI_RETRIES", 1, 3, 0),
            limit("AI_INPUT_TOKENS", 32000, 64000),
            limit("AI_OUTPUT_TOKENS", 6000, 12000),
            env.get("WIKI_SEARCH", "true").lower() == "true",
            limit("AI_IMPROVEMENT_ROUNDS", 2, 2, 0),
            limit("GEMINI_TIMEOUT_SECONDS", 90, 100, 10),
            env.get("CROSSREF_SEARCH", "false").lower() == "true",
            limit("AI_RPM_LIMIT", 12, 15),
            limit("AI_TPM_LIMIT", 200000, 250000),
            env.get("USE_BUFFER", "true").lower() == "true",
            env.get("SEMANTIC_REVIEW", "false").lower() == "true",
            env.get("IDEA_REVIEW", "true").lower() == "true",
        )


def channel_scope(env):
    scope = env.get("AVENGENT_CHANNEL", "legacy")
    if not isinstance(scope, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", scope):
        raise ValueError("AVENGENT_CHANNEL")
    return scope
