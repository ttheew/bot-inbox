"""People: registration, email verification, login sessions, personal API tokens, password reset."""
from __future__ import annotations

import re
import secrets
import time
from typing import Callable

from email_validator import EmailNotValidError, validate_email

from .cache import Cache, RateLimited
from .config import Settings
from .db import Database
from .mailer import Mailer
from .security import (
    SecretBox,
    UnsafeURL,
    check_outbound_url,
    hash_password,
    hash_token,
    new_token,
    new_webhook_secret,
    password_needs_rehash,
    verify_password,
)
from .service import HANDLE_PART, InboxError, TooMany

USER_COLS = "id, email, handle, display_name, email_verified_at, is_admin, notify_url, created_at"
RESERVED = {"admin", "root", "system", "inbox", "api", "mcp", "support", "help", "owner", "me", "null"}


class AuthError(InboxError):
    pass


class Accounts:
    def __init__(self, db: Database, cache: Cache, settings: Settings, mailer: Mailer,
                 now: Callable[[], float] = time.time):
        self.db, self.cache, self.s, self.mailer, self.now = db, cache, settings, mailer, now
        self.box = SecretBox(settings.secret_key)

    @staticmethod
    def public(user: dict) -> dict:
        return {"id": user["id"], "email": user["email"], "handle": user["handle"],
                "display_name": user.get("display_name"), "email_verified": bool(user.get("email_verified_at")),
                "is_admin": bool(user.get("is_admin")), "notify_url": user.get("notify_url"),
                "created_at": user.get("created_at")}

    async def _limit(self, key: str, limit: int, window: int, message: str) -> None:
        try:
            await self.cache.hit(key, limit, window, message)
        except RateLimited as e:
            raise TooMany(str(e), e.retry_after) from None

    def _check_password(self, password: str) -> None:
        if len(password or "") < self.s.password_min_length:
            raise InboxError(f"password must be at least {self.s.password_min_length} characters")
        if len(password) > 256:
            raise InboxError("password is too long")

    # ------------------------------------------------------------------ registration
    async def register(self, email: str, handle: str, password: str, display_name: str | None = None,
                       ip: str = "?", send_email: bool = True, admin_override: bool = False) -> dict:
        if not self.s.registration_open and not admin_override:
            raise InboxError("registration is closed on this server")
        try:
            email = validate_email(email or "", check_deliverability=False).normalized.lower()
        except EmailNotValidError as e:
            raise InboxError(f"email: {e}") from None
        handle = (handle or "").strip().lstrip("@").lower()
        if not HANDLE_PART.match(handle) or handle in RESERVED:
            raise InboxError("handle must be 2-32 characters: lowercase letters, digits, _ or - (and not reserved)")
        self._check_password(password)
        await self._limit(f"register:{ip}", self.s.registrations_per_ip_hour, 3600,
                          "too many sign-ups from this address; try again later")
        pw = hash_password(password)
        async with self.db.tx() as q:
            if await q.one("SELECT 1 FROM users WHERE email=:e", e=email):
                raise InboxError("an account with this email already exists")
            if await q.one("SELECT 1 FROM users WHERE handle=:h", h=handle):
                raise InboxError(f"the handle @{handle} is taken")
            first = (await q.val("SELECT COUNT(*) FROM users")) == 0
            user = await q.one(
                f"INSERT INTO users(email, handle, display_name, password_hash, is_admin, created_at) "
                f"VALUES(:e,:h,:d,:p,:a,:t) RETURNING {USER_COLS}",
                e=email, h=handle, d=(display_name or "").strip()[:100] or None, p=pw, a=first, t=self.now())
        if send_email:
            await self.send_verification(user)
        return user

    async def send_verification(self, user: dict) -> None:
        if user.get("email_verified_at"):
            return
        await self._limit(f"verifymail:{user['id']}", 5, 3600, "too many verification emails; try again later")
        token = secrets.token_urlsafe(32)
        await self.db.exec("INSERT INTO email_tokens(token_hash, user_id, purpose, expires_at) VALUES(:h,:u,'verify',:x)",
                           h=hash_token(token), u=user["id"], x=self.now() + 2 * 86400)
        link = f"{self.s.public_url}/verify?token={token}"
        await self.mailer.send(user["email"], "Confirm your bot inbox account",
                               f"Hi @{user['handle']},\n\nConfirm your email by opening this link:\n{link}\n\n"
                               "It works for 48 hours. If you didn't sign up, ignore this email.")

    async def _use_email_token(self, token: str, purpose: str) -> int:
        th = hash_token(token or "")
        async with self.db.tx() as q:
            row = await q.one("SELECT * FROM email_tokens WHERE token_hash=:h AND purpose=:p FOR UPDATE", h=th, p=purpose)
            if not row or row["used_at"] or row["expires_at"] < self.now():
                raise InboxError("this link is invalid or has expired")
            await q.exec("UPDATE email_tokens SET used_at=:t WHERE token_hash=:h", t=self.now(), h=th)
            return row["user_id"]

    async def verify_email(self, token: str) -> dict:
        uid = await self._use_email_token(token, "verify")
        return await self.db.one(f"UPDATE users SET email_verified_at=COALESCE(email_verified_at, :t) WHERE id=:id "
                                 f"RETURNING {USER_COLS}", t=self.now(), id=uid)

    # ------------------------------------------------------------------ login and sessions
    async def login(self, email: str, password: str, ip: str = "?", user_agent: str = "") -> tuple[dict, str, str]:
        email = (email or "").strip().lower()
        await self._limit(f"login:ip:{ip}", self.s.login_attempts_per_15min * 3, 900,
                          "too many sign-in attempts; try again in a few minutes")
        await self._limit(f"login:email:{hash_token(email)}", self.s.login_attempts_per_15min, 900,
                          "too many sign-in attempts; try again in a few minutes")
        row = await self.db.one("SELECT * FROM users WHERE email=:e", e=email)
        if not verify_password(row["password_hash"] if row else None, password or ""):
            raise AuthError("wrong email or password")
        if password_needs_rehash(row["password_hash"]):
            await self.db.exec("UPDATE users SET password_hash=:p WHERE id=:id", p=hash_password(password), id=row["id"])
        sid, csrf = await self.create_session(row["id"], user_agent)
        return {k: row[k] for k in USER_COLS.replace(" ", "").split(",")}, sid, csrf

    async def create_session(self, user_id: int, user_agent: str = "") -> tuple[str, str]:
        sid = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(24)
        await self.db.exec("INSERT INTO sessions(id_hash, user_id, csrf, created_at, expires_at, user_agent) "
                           "VALUES(:h,:u,:c,:t,:x,:ua)", h=hash_token(sid), u=user_id, c=csrf, t=self.now(),
                           x=self.now() + self.s.session_days * 86400, ua=(user_agent or "")[:300])
        return sid, csrf

    async def session_user(self, sid: str) -> tuple[dict, str] | None:
        """Returns (user, csrf token) for a valid session id."""
        if not sid:
            return None
        h = hash_token(sid)
        key = f"sess:{h}"
        cached = await self.cache.get_json(key)
        if cached and cached["expires_at"] > self.now():
            return cached["user"], cached["csrf"]
        row = await self.db.one("SELECT s.csrf, s.expires_at, u.id, u.email, u.handle, u.display_name, "
                                "u.email_verified_at, u.is_admin, u.notify_url, u.created_at "
                                "FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.id_hash=:h", h=h)
        if not row or row["expires_at"] < self.now():
            return None
        user = {k: row[k] for k in USER_COLS.replace(" ", "").split(",")}
        await self.cache.set_json(key, {"user": user, "csrf": row["csrf"], "expires_at": row["expires_at"]},
                                  self.s.auth_cache_seconds)
        return user, row["csrf"]

    async def logout(self, sid: str) -> None:
        h = hash_token(sid or "")
        await self.db.exec("DELETE FROM sessions WHERE id_hash=:h", h=h)
        await self.cache.delete(f"sess:{h}")

    async def _forget_user_sessions(self, user_id: int, keep: str | None = None) -> None:
        rows = await self.db.all("SELECT id_hash FROM sessions WHERE user_id=:u", u=user_id)
        keep_h = hash_token(keep) if keep else None
        drop = [r["id_hash"] for r in rows if r["id_hash"] != keep_h]
        if drop:
            await self.db.exec("DELETE FROM sessions WHERE id_hash = ANY(:h)", h=drop)
            await self.cache.delete(*[f"sess:{h}" for h in drop])

    async def logout_everywhere(self, user: dict, keep_sid: str | None = None) -> None:
        await self._forget_user_sessions(user["id"], keep_sid)

    async def _refresh_user_cache(self, user_id: int) -> None:
        rows = await self.db.all("SELECT id_hash FROM sessions WHERE user_id=:u", u=user_id)
        await self.cache.delete(*[f"sess:{r['id_hash']}" for r in rows])
        toks = await self.db.all("SELECT token_hash FROM api_tokens WHERE user_id=:u", u=user_id)
        await self.cache.delete(*[f"pat:{t['token_hash']}" for t in toks])

    # ------------------------------------------------------------------ personal API tokens
    async def create_api_token(self, user: dict, name: str) -> tuple[dict, str]:
        name = (name or "").strip()[:100] or "token"
        n = await self.db.val("SELECT COUNT(*) FROM api_tokens WHERE user_id=:u AND revoked_at IS NULL", u=user["id"])
        if n >= 20:
            raise InboxError("limit reached: 20 API tokens")
        token = new_token("bip")
        row = await self.db.one("INSERT INTO api_tokens(user_id, name, token_hash, created_at) VALUES(:u,:n,:h,:t) "
                                "RETURNING id, name, created_at, last_used_at", u=user["id"], n=name,
                                h=hash_token(token), t=self.now())
        return row, token

    async def list_api_tokens(self, user: dict) -> list[dict]:
        return await self.db.all("SELECT id, name, created_at, last_used_at FROM api_tokens "
                                 "WHERE user_id=:u AND revoked_at IS NULL ORDER BY id", u=user["id"])

    async def revoke_api_token(self, user: dict, token_id: int) -> None:
        row = await self.db.one("UPDATE api_tokens SET revoked_at=:t WHERE id=:id AND user_id=:u AND revoked_at IS NULL "
                                "RETURNING token_hash", t=self.now(), id=token_id, u=user["id"])
        if not row:
            raise InboxError("no such token")
        await self.cache.delete(f"pat:{row['token_hash']}")

    async def api_token_user(self, token: str) -> dict | None:
        if not token or not token.startswith("bip_"):
            return None
        th = hash_token(token)
        cached = await self.cache.get_json(f"pat:{th}")
        if cached:
            return cached
        row = await self.db.one(f"SELECT t.id AS token_id, u.{USER_COLS.replace(', ', ', u.')} FROM api_tokens t "
                                f"JOIN users u ON u.id=t.user_id WHERE t.token_hash=:h AND t.revoked_at IS NULL", h=th)
        if not row:
            return None
        await self.db.exec("UPDATE api_tokens SET last_used_at=:t WHERE id=:id", t=self.now(), id=row.pop("token_id"))
        await self.cache.set_json(f"pat:{th}", row, self.s.auth_cache_seconds)
        return row

    # ------------------------------------------------------------------ profile, password
    async def update_profile(self, user: dict, display_name: str | None = None,
                             notify_url: str | None = None) -> tuple[dict, str | None]:
        """Returns (user, new_notify_secret_if_generated)."""
        new_secret = None
        async with self.db.tx() as q:
            if display_name is not None:
                await q.exec("UPDATE users SET display_name=:d WHERE id=:id", d=display_name.strip()[:100] or None,
                             id=user["id"])
            if notify_url is not None:
                if notify_url == "":
                    await q.exec("UPDATE users SET notify_url=NULL, notify_secret=NULL WHERE id=:id", id=user["id"])
                else:
                    try:
                        await check_outbound_url(notify_url, self.s.allow_private_webhooks)
                    except UnsafeURL as e:
                        raise InboxError(f"alert URL refused: {e}") from None
                    cur = await q.one("SELECT notify_secret FROM users WHERE id=:id", id=user["id"])
                    secret = cur["notify_secret"]
                    if not secret:
                        new_secret = new_webhook_secret()
                        secret = self.box.seal(new_secret)
                    await q.exec("UPDATE users SET notify_url=:u, notify_secret=:s WHERE id=:id",
                                 u=notify_url, s=secret, id=user["id"])
            row = await q.one(f"SELECT {USER_COLS} FROM users WHERE id=:id", id=user["id"])
        await self._refresh_user_cache(user["id"])
        return row, new_secret

    async def notify_secret(self, user: dict) -> str | None:
        v = await self.db.val("SELECT notify_secret FROM users WHERE id=:id", id=user["id"])
        return self.box.open(v)

    async def change_password(self, user: dict, current: str, new: str, keep_sid: str | None = None) -> None:
        row = await self.db.one("SELECT password_hash FROM users WHERE id=:id", id=user["id"])
        if not row or not verify_password(row["password_hash"], current or ""):
            raise AuthError("current password is wrong")
        self._check_password(new)
        await self.db.exec("UPDATE users SET password_hash=:p WHERE id=:id", p=hash_password(new), id=user["id"])
        await self._forget_user_sessions(user["id"], keep_sid)

    async def request_password_reset(self, email: str, ip: str = "?") -> None:
        """Always succeeds from the caller's view, so it can't be used to find accounts."""
        email = (email or "").strip().lower()
        await self._limit(f"reset:ip:{ip}", 10, 3600, "too many requests; try again later")
        user = await self.db.one("SELECT id, email, handle FROM users WHERE email=:e", e=email)
        if not user:
            return
        try:
            await self.cache.hit(f"reset:user:{user['id']}", 3, 3600, "")
        except RateLimited:
            return
        token = secrets.token_urlsafe(32)
        await self.db.exec("INSERT INTO email_tokens(token_hash, user_id, purpose, expires_at) VALUES(:h,:u,'reset',:x)",
                           h=hash_token(token), u=user["id"], x=self.now() + 3600)
        link = f"{self.s.public_url}/reset?token={token}"
        await self.mailer.send(user["email"], "Reset your bot inbox password",
                               f"Hi @{user['handle']},\n\nSet a new password here (works for one hour):\n{link}\n\n"
                               "If you didn't ask for this, ignore this email.")

    async def reset_password(self, token: str, new: str) -> None:
        self._check_password(new)
        uid = await self._use_email_token(token, "reset")
        await self.db.exec("UPDATE users SET password_hash=:p, email_verified_at=COALESCE(email_verified_at, :t) "
                           "WHERE id=:id", p=hash_password(new), t=self.now(), id=uid)
        await self._forget_user_sessions(uid)

    async def delete_account(self, user: dict, password: str) -> None:
        row = await self.db.one("SELECT password_hash FROM users WHERE id=:id", id=user["id"])
        if not row or not verify_password(row["password_hash"], password or ""):
            raise AuthError("password is wrong")
        bots = await self.db.all("SELECT token_hash FROM bots WHERE owner_id=:u", u=user["id"])
        await self._refresh_user_cache(user["id"])
        await self.db.exec("DELETE FROM users WHERE id=:id", id=user["id"])
        await self.cache.delete(*[f"auth:bot:{b['token_hash']}" for b in bots])


def client_ip(headers: dict, peer: str | None) -> str:
    """The proxy (Caddy) sets X-Forwarded-For; uvicorn's proxy_headers already applied it to the peer."""
    return re.sub(r"[^0-9a-fA-F:.]", "", peer or "?")[:45] or "?"
