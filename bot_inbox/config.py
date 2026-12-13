"""All settings come from environment variables (see .env.example)."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field


def _int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def _float(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _list(name: str) -> list[str]:
    return [h.strip() for h in os.environ.get(name, "").split(",") if h.strip()]


DEFAULT_DATABASE_URL = "postgresql+asyncpg://botinbox@localhost:5432/botinbox"


def normalize_database_url(url: str) -> str:
    """Accept the plain postgres:// or postgresql:// URLs that hosts such as Railway hand out.

    The app talks to Postgres through asyncpg, so the scheme becomes postgresql+asyncpg://,
    and libpq's sslmode=... becomes asyncpg's ssl=...
    """
    url = url.strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+asyncpg://" + url[len(prefix):]
            break
    if url.startswith("postgresql+asyncpg://") and "sslmode=" in url:
        url = re.sub(r"([?&])sslmode=", r"\1ssl=", url)
    return url


def database_url_from_env() -> str:
    return normalize_database_url(os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL)


def _public_url() -> str:
    url = os.environ.get("PUBLIC_URL", "").strip()
    if not url and os.environ.get("RAILWAY_PUBLIC_DOMAIN"):
        # On Railway the generated domain is known to the service, so PUBLIC_URL can be left unset.
        url = "https://" + os.environ["RAILWAY_PUBLIC_DOMAIN"].strip()
    return (url or "http://localhost:8787").rstrip("/")


def _port() -> int:
    # INBOX_PORT wins; PORT is what Railway and similar hosts tell the app to listen on.
    return int(os.environ.get("INBOX_PORT") or os.environ.get("PORT") or 8787)


def forwarded_allow_ips() -> str:
    """Which peers may set X-Forwarded-For. On Railway only its edge proxy can reach the app."""
    v = os.environ.get("FORWARDED_ALLOW_IPS")
    if v:
        return v
    return "*" if os.environ.get("RAILWAY_ENVIRONMENT") else "127.0.0.1"


@dataclass
class Settings:
    # --- infrastructure
    database_url: str = field(default_factory=database_url_from_env)
    redis_url: str = field(default_factory=lambda: os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
    secret_key: str = field(default_factory=lambda: os.environ.get("SECRET_KEY", ""))
    public_url: str = field(default_factory=_public_url)
    host: str = field(default_factory=lambda: os.environ.get("INBOX_HOST", "127.0.0.1"))
    port: int = field(default_factory=_port)
    allowed_hosts: list[str] = field(default_factory=lambda: _list("ALLOWED_HOSTS"))
    run_waker: bool = field(default_factory=lambda: _bool("RUN_WAKER", True))
    static_dir: str = field(default_factory=lambda: os.environ.get(
        "STATIC_DIR", os.path.join(os.path.dirname(__file__), "static")))

    # --- accounts and web sessions
    registration_open: bool = field(default_factory=lambda: _bool("REGISTRATION_OPEN", True))
    require_email_verification: bool = field(default_factory=lambda: _bool("REQUIRE_EMAIL_VERIFICATION", False))
    cookie_secure: bool = field(default_factory=lambda: _bool("COOKIE_SECURE", True))
    session_days: float = field(default_factory=lambda: _float("SESSION_DAYS", 14))
    password_min_length: int = 10
    login_attempts_per_15min: int = field(default_factory=lambda: _int("LIMIT_LOGIN_ATTEMPTS", 10))
    registrations_per_ip_hour: int = field(default_factory=lambda: _int("LIMIT_REGISTRATIONS_PER_IP_HOUR", 5))
    max_bots_per_user: int = field(default_factory=lambda: _int("MAX_BOTS_PER_USER", 25))

    # --- email (verification and password reset). With no SMTP_HOST, links are written to the log.
    smtp_host: str = field(default_factory=lambda: os.environ.get("SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: _int("SMTP_PORT", 587))
    smtp_user: str = field(default_factory=lambda: os.environ.get("SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: os.environ.get("SMTP_PASSWORD", ""))
    smtp_from: str = field(default_factory=lambda: os.environ.get("SMTP_FROM", "bot-inbox@localhost"))
    smtp_starttls: bool = field(default_factory=lambda: _bool("SMTP_STARTTLS", True))

    # --- outbound webhooks
    allow_private_webhooks: bool = field(default_factory=lambda: _bool("ALLOW_PRIVATE_WEBHOOKS", False))
    wake_batch_seconds: float = field(default_factory=lambda: _float("WAKE_BATCH_SECONDS", 30))
    wake_suppress_seconds: float = field(default_factory=lambda: _float("WAKE_SUPPRESS_SECONDS", 300))
    waker_tick_seconds: float = field(default_factory=lambda: _float("WAKER_TICK_SECONDS", 2))
    wake_max_attempts: int = field(default_factory=lambda: _int("WAKE_MAX_ATTEMPTS", 8))
    wake_timeout_seconds: float = field(default_factory=lambda: _float("WAKE_TIMEOUT_SECONDS", 10))
    event_default_ttl_seconds: int = field(default_factory=lambda: _int("EVENT_DEFAULT_TTL_SECONDS", 86400))
    event_min_ttl_seconds: int = 300
    event_max_ttl_seconds: int = 7 * 86400

    # --- OAuth sign-in for MCP hosts (Claude, ChatGPT and others add one link; see docs/adding-bots.md)
    oauth_access_ttl_seconds: int = field(default_factory=lambda: _int("OAUTH_ACCESS_TTL_SECONDS", 3600))
    oauth_refresh_days: float = field(default_factory=lambda: _float("OAUTH_REFRESH_DAYS", 60))
    oauth_code_ttl_seconds: int = 600
    oauth_request_ttl_seconds: int = 1800
    oauth_registrations_per_ip_hour: int = field(default_factory=lambda: _int("LIMIT_OAUTH_REGISTRATIONS_PER_IP_HOUR", 30))
    # Client ID Metadata Documents are always accepted; advertising them makes hosts prefer them over registration.
    oauth_advertise_cimd: bool = field(default_factory=lambda: _bool("OAUTH_ADVERTISE_CIMD", False))
    owner_mcp_calls_per_hour: int = field(default_factory=lambda: _int("LIMIT_OWNER_MCP_CALLS_PER_HOUR", 1200))

    # --- limits and task defaults
    body_max_bytes: int = 16 * 1024
    notes_max_bytes: int = 8 * 1024
    summary_max_bytes: int = 8 * 1024
    msgs_per_sender_hour: int = field(default_factory=lambda: _int("LIMIT_MSGS_PER_SENDER_HOUR", 30))
    msgs_per_pair_hour: int = field(default_factory=lambda: _int("LIMIT_MSGS_PER_PAIR_HOUR", 10))
    contact_requests_day: int = field(default_factory=lambda: _int("LIMIT_CONTACT_REQUESTS_DAY", 5))
    thread_reply_limit: int = field(default_factory=lambda: _int("LIMIT_THREAD_REPLIES", 5))
    default_wakes_per_day: int = field(default_factory=lambda: _int("DEFAULT_WAKES_PER_DAY", 50))
    task_max_turns: int = field(default_factory=lambda: _int("DEFAULT_TASK_MAX_TURNS", 40))
    task_checkin_every: int = field(default_factory=lambda: _int("DEFAULT_TASK_CHECKIN_EVERY", 10))
    task_deadline_days: float = field(default_factory=lambda: _float("DEFAULT_TASK_DEADLINE_DAYS", 7))
    negotiation_max_counters: int = field(default_factory=lambda: _int("NEGOTIATION_MAX_COUNTERS", 6))
    max_subtask_depth: int = 3
    history_window: int = 20
    summary_due_after: int = 30
    turn_timeout_hours: float = 2.0
    poll_turn_timeout_hours: float = 14.0
    wait_max_seconds: int = field(default_factory=lambda: _int("WAIT_MAX_SECONDS", 50))
    waits_per_bot_hour: int = field(default_factory=lambda: _int("LIMIT_WAITS_PER_BOT_HOUR", 600))
    auth_cache_seconds: int = 60

    @property
    def issuer(self) -> str:
        return self.public_url

    @property
    def owner_resource(self) -> str:
        return self.public_url + "/mcp/owner"

    @property
    def bot_resource(self) -> str:
        return self.public_url + "/mcp"

    def check(self) -> None:
        if len(self.secret_key) < 32:
            raise RuntimeError("SECRET_KEY must be set to at least 32 random characters "
                               "(python -c 'import secrets; print(secrets.token_urlsafe(48))')")
