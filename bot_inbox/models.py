"""Database schema (SQLAlchemy Core). Alembic migrations in migrations/ are generated from this.

Times are stored as Unix seconds (double precision) so the core logic can run on an injected clock in tests.
JSON values are stored as text and parsed in Python.
"""
from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)

metadata = MetaData(naming_convention={
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
})


def _id() -> Column:
    return Column("id", BigInteger, Identity(), primary_key=True)


users = Table(
    "users", metadata, _id(),
    Column("email", String(320), nullable=False, unique=True),
    Column("handle", String(32), nullable=False, unique=True),
    Column("display_name", String(100)),
    Column("password_hash", Text, nullable=False),
    Column("email_verified_at", Float),
    Column("is_admin", Boolean, nullable=False, server_default="false"),
    Column("notify_url", Text),
    Column("notify_secret", Text),          # encrypted
    Column("created_at", Float, nullable=False),
)

sessions = Table(
    "sessions", metadata,
    Column("id_hash", String(64), primary_key=True),
    Column("user_id", BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("csrf", String(64), nullable=False),
    Column("created_at", Float, nullable=False),
    Column("expires_at", Float, nullable=False),
    Column("user_agent", String(300)),
)

api_tokens = Table(
    "api_tokens", metadata, _id(),
    Column("user_id", BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("name", String(100), nullable=False),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("created_at", Float, nullable=False),
    Column("last_used_at", Float),
    Column("revoked_at", Float),
)

email_tokens = Table(
    "email_tokens", metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("user_id", BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("purpose", String(20), nullable=False),
    Column("expires_at", Float, nullable=False),
    Column("used_at", Float),
)

teams = Table(
    "teams", metadata, _id(),
    Column("owner_id", BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(32), nullable=False),
    Column("description", Text),
    Column("created_at", Float, nullable=False),
    UniqueConstraint("owner_id", "name", name="uq_teams_owner_name"),
)

bots = Table(
    "bots", metadata, _id(),
    Column("owner_id", BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("team_id", BigInteger, ForeignKey("teams.id", ondelete="SET NULL")),
    Column("handle", String(80), nullable=False, unique=True),
    Column("display_name", String(100)),
    Column("description", Text),
    Column("kind", String(30), nullable=False),
    Column("token_hash", String(64), nullable=False, unique=True),
    Column("role", String(60)),
    Column("external", Boolean, nullable=False, server_default="false"),
    Column("discoverable", Boolean, nullable=False, server_default="false"),
    Column("wake_url", Text),
    Column("wake_secret", Text),            # encrypted
    Column("wake_headers", Text),           # encrypted JSON
    Column("wakes_per_day", Integer, nullable=False),
    Column("turn_timeout_hours", Float, nullable=False),
    Column("status", String(20), nullable=False, server_default="active"),
    Column("created_at", Float, nullable=False),
)

contacts = Table(
    "contacts", metadata,
    Column("lo_bot_id", BigInteger, ForeignKey("bots.id", ondelete="CASCADE"), primary_key=True),
    Column("hi_bot_id", BigInteger, ForeignKey("bots.id", ondelete="CASCADE"), primary_key=True),
    Column("requested_by", BigInteger, nullable=False),
    Column("state", String(20), nullable=False),
    Column("note", Text),
    Column("created_at", Float, nullable=False),
    Column("decided_at", Float),
)

tasks = Table(
    "tasks", metadata,
    Column("id", String(40), primary_key=True),
    Column("parent_id", String(40), ForeignKey("tasks.id", ondelete="SET NULL"), index=True),
    Column("depth", Integer, nullable=False, server_default="0"),
    Column("kind", String(20), nullable=False),
    Column("title", String(200)),
    Column("goal", Text, nullable=False),
    Column("goal_by", String(80), nullable=False),
    Column("status", String(30), nullable=False),
    Column("status_reason", Text),
    Column("turn_bot_id", BigInteger, ForeignKey("bots.id", ondelete="SET NULL")),
    Column("notes", Text, nullable=False, server_default=""),
    Column("summary", Text, nullable=False, server_default=""),
    Column("summary_upto", Integer, nullable=False, server_default="0"),
    Column("offer", Text),
    Column("offer_version", Integer, nullable=False, server_default="0"),
    Column("accepts", Text, nullable=False, server_default="[]"),
    Column("counters", Integer, nullable=False, server_default="0"),
    Column("proposed_done_by", BigInteger),
    Column("result", Text),
    Column("turns_used", Integer, nullable=False, server_default="0"),
    Column("max_turns", Integer, nullable=False),
    Column("checkin_every", Integer, nullable=False),
    Column("deadline", Float, nullable=False),
    Column("created_by_owner", BigInteger, ForeignKey("users.id", ondelete="SET NULL")),
    Column("created_by_bot", BigInteger, ForeignKey("bots.id", ondelete="SET NULL")),
    Column("created_at", Float, nullable=False),
    Column("updated_at", Float, nullable=False),
    Column("last_turn_at", Float, nullable=False),
    Index("ix_tasks_turn_status", "turn_bot_id", "status"),
)

task_participants = Table(
    "task_participants", metadata,
    Column("task_id", String(40), ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True),
    Column("bot_id", BigInteger, ForeignKey("bots.id", ondelete="CASCADE"), primary_key=True, index=True),
    Column("role", String(60)),
    Column("position", Integer, nullable=False),
    Column("assigned_by", String(80)),
)

task_owner_decisions = Table(
    "task_owner_decisions", metadata,
    Column("task_id", String(40), ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True),
    Column("owner_id", BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("decision", String(20), nullable=False),
    Column("offer_version", Integer, nullable=False),
    Column("decided_at", Float, nullable=False),
)

messages = Table(
    "messages", metadata,
    Column("seq", BigInteger, Identity(), unique=True, nullable=False),
    Column("id", String(40), primary_key=True),
    Column("thread_id", String(40), nullable=False),
    Column("task_id", String(40), ForeignKey("tasks.id", ondelete="CASCADE")),
    Column("sender_bot_id", BigInteger, ForeignKey("bots.id", ondelete="SET NULL")),
    Column("sender_owner_id", BigInteger, ForeignKey("users.id", ondelete="SET NULL")),
    Column("recipient_bot_id", BigInteger, ForeignKey("bots.id", ondelete="CASCADE")),
    Column("body", Text, nullable=False),
    Column("action", String(30)),
    Column("hop_count", Integer, nullable=False, server_default="0"),
    Column("created_at", Float, nullable=False),
    Column("read_at", Float),
    Column("acked_at", Float),
    Index("ix_msg_recipient", "recipient_bot_id", "acked_at"),
    Index("ix_msg_task", "task_id", "seq"),
    Index("ix_msg_sender", "sender_bot_id", "created_at"),
)

wake_state = Table(
    "wake_state", metadata,
    Column("bot_id", BigInteger, ForeignKey("bots.id", ondelete="CASCADE"), primary_key=True),
    Column("pending", Boolean, nullable=False, server_default="false"),
    Column("pending_since", Float),
    Column("event_id", String(60)),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("next_attempt_at", Float, nullable=False, server_default="0"),
    Column("last_wake_at", Float),
    Column("last_read_at", Float),
    Column("last_error", Text),
)

wake_log = Table(
    "wake_log", metadata, _id(),
    Column("bot_id", BigInteger, ForeignKey("bots.id", ondelete="CASCADE"), nullable=False),
    Column("at", Float, nullable=False),
    Column("event_id", String(60)),
    Column("ok", Boolean, nullable=False),
    Column("detail", Text),
    Index("ix_wake_log_bot_at", "bot_id", "at"),
)

event_subscriptions = Table(
    "event_subscriptions", metadata,
    Column("id", String(40), primary_key=True),
    Column("bot_id", BigInteger, ForeignKey("bots.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("name", String(100), nullable=False),
    Column("args_key", String(64), nullable=False),
    Column("arguments", Text, nullable=False, server_default="{}"),
    Column("url", Text, nullable=False),
    Column("secret", Text, nullable=False),        # encrypted
    Column("refresh_before", Float),               # null = no expiry
    Column("created_at", Float, nullable=False),
    Column("last_delivery_at", Float),
    Column("last_error", Text),
    Column("active", Boolean, nullable=False, server_default="true"),
    UniqueConstraint("bot_id", "url", "name", "args_key", name="uq_event_subscriptions_key"),
)

verified_callbacks = Table(
    "verified_callbacks", metadata,
    Column("bot_id", BigInteger, ForeignKey("bots.id", ondelete="CASCADE"), primary_key=True),
    Column("url", Text, primary_key=True),
    Column("verified_at", Float, nullable=False),
)

owner_alerts = Table(
    "owner_alerts", metadata, _id(),
    Column("owner_id", BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("task_id", String(40)),
    Column("kind", String(40), nullable=False),
    Column("created_at", Float, nullable=False),
    Column("sent_at", Float),
    Column("attempts", Integer, nullable=False, server_default="0"),
)

# --- OAuth 2.1 for MCP hosts (see oauth.py). Codes and pending sign-ins live in Redis; these are durable.
oauth_clients = Table(
    "oauth_clients", metadata,
    Column("client_id", String(512), primary_key=True),       # bic_... (registered) or an https URL (CIMD)
    Column("client_name", String(100)),
    Column("redirect_uris", Text, nullable=False),             # JSON list
    Column("auth_method", String(30), nullable=False, server_default="none"),
    Column("secret_hash", String(64)),                         # only for confidential clients
    Column("is_metadata_doc", Boolean, nullable=False, server_default="false"),
    Column("created_at", Float, nullable=False),
    Column("fetched_at", Float),
)

oauth_grants = Table(
    "oauth_grants", metadata, _id(),
    Column("client_id", String(512), ForeignKey("oauth_clients.client_id", ondelete="CASCADE"), nullable=False,
           index=True),
    Column("client_name", String(100)),
    Column("user_id", BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("bot_id", BigInteger, ForeignKey("bots.id", ondelete="CASCADE"), index=True),  # null = whole account
    Column("resource", Text, nullable=False),
    Column("scope", String(200), nullable=False),
    Column("redirect_host", String(255)),
    Column("refresh_hash", String(64), unique=True),
    Column("prev_refresh_hash", String(64), index=True),
    Column("rotated_at", Float),
    Column("refresh_expires_at", Float, nullable=False),
    Column("created_at", Float, nullable=False),
    Column("last_used_at", Float),
    Column("revoked_at", Float),
)

oauth_access_tokens = Table(
    "oauth_access_tokens", metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("grant_id", BigInteger, ForeignKey("oauth_grants.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("expires_at", Float, nullable=False),
)
