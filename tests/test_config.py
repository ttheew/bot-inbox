"""Settings read from the environment, including what hosts such as Railway provide."""
from bot_inbox import config
from bot_inbox.config import Settings, normalize_database_url


def test_plain_postgres_urls_become_asyncpg():
    assert normalize_database_url("postgresql://u:p@db.internal:5432/app") == "postgresql+asyncpg://u:p@db.internal:5432/app"
    assert normalize_database_url("postgres://u:p@h/app") == "postgresql+asyncpg://u:p@h/app"
    assert normalize_database_url("postgresql+asyncpg://u@h/app") == "postgresql+asyncpg://u@h/app"


def test_sslmode_becomes_ssl():
    assert normalize_database_url("postgresql://u:p@h/app?sslmode=require") == "postgresql+asyncpg://u:p@h/app?ssl=require"
    assert normalize_database_url("postgres://h/app?x=1&sslmode=disable") == "postgresql+asyncpg://h/app?x=1&ssl=disable"


def test_railway_style_environment(monkeypatch):
    for k in ("INBOX_PORT", "PUBLIC_URL", "FORWARDED_ALLOW_IPS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@postgres.railway.internal:5432/railway")
    monkeypatch.setenv("PORT", "8080")
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "bot-inbox-production.up.railway.app")
    monkeypatch.setenv("RAILWAY_ENVIRONMENT", "production")
    s = Settings()
    assert s.database_url.startswith("postgresql+asyncpg://")
    assert s.port == 8080
    assert s.public_url == "https://bot-inbox-production.up.railway.app"
    assert config.forwarded_allow_ips() == "*"


def test_explicit_settings_win(monkeypatch):
    monkeypatch.setenv("PORT", "8080")
    monkeypatch.setenv("INBOX_PORT", "9000")
    monkeypatch.setenv("PUBLIC_URL", "https://inbox.example.com/")
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "other.up.railway.app")
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "10.0.0.1")
    s = Settings()
    assert s.port == 9000
    assert s.public_url == "https://inbox.example.com"
    assert config.forwarded_allow_ips() == "10.0.0.1"


def test_defaults_without_a_host(monkeypatch):
    for k in ("INBOX_PORT", "PORT", "PUBLIC_URL", "RAILWAY_PUBLIC_DOMAIN", "RAILWAY_ENVIRONMENT", "FORWARDED_ALLOW_IPS"):
        monkeypatch.delenv(k, raising=False)
    s = Settings()
    assert s.port == 8787
    assert s.public_url == "http://localhost:8787"
    assert config.forwarded_allow_ips() == "127.0.0.1"
