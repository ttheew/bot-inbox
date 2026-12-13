"""OAuth 2.1 sign-in for MCP hosts (Claude, ChatGPT and other apps that add a server by its URL).

What it implements, following the MCP authorization spec (2025-11-25):

* Protected resource metadata (RFC 9728) for the two MCP endpoints: /mcp/owner (your whole account) and /mcp (one
  bot). Each answers 401 with a WWW-Authenticate pointer to its metadata.
* Authorization server metadata (RFC 8414), with the issuer returned as `iss` on every redirect (RFC 9207).
* Dynamic client registration (RFC 7591), and Client ID Metadata Documents for hosts whose client_id is an https URL.
* Authorization code with PKCE (S256 only), resource indicators (RFC 8707), refresh tokens that rotate on every use
  (reuse of an old one revokes the grant), and token revocation (RFC 7009).

Access and refresh tokens are random strings stored only as SHA-256 hashes. The person signs in and approves on the
console's /authorize page; the code then goes back to the host's registered redirect URI and nowhere else.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
from typing import Any, Callable
from urllib.parse import unquote, urlencode, urlsplit

import httpx

from .cache import Cache, RateLimited
from .config import Settings
from .db import Database
from .security import UnsafeURL, check_outbound_url, hash_token, new_token

LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
AUTH_METHODS = {"none", "client_secret_post", "client_secret_basic"}
_VERIFIER_RE = re.compile(r"^[A-Za-z0-9\-._~]{43,128}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
USER_COLS = "id, email, handle, display_name, email_verified_at, is_admin, notify_url, created_at"


class OAuthError(Exception):
    """An OAuth error answered as {"error": ..., "error_description": ...}."""

    def __init__(self, error: str, description: str, status: int = 400):
        super().__init__(description)
        self.error, self.description, self.status = error, description, status

    def body(self) -> dict:
        return {"error": self.error, "error_description": self.description}


class PageError(Exception):
    """A problem with the client or redirect URI: shown to the person, never redirected (no open redirects)."""


def _clean(text: Any, limit: int) -> str | None:
    if not isinstance(text, str):
        return None
    text = _CONTROL_RE.sub("", text).strip()
    return text[:limit] or None


def normalize_resource(url: str | None) -> str | None:
    """The canonical form of a resource URI: lowercase scheme and host, no trailing slash, no fragment."""
    if not url:
        return None
    try:
        u = urlsplit(url.strip())
    except ValueError:
        return None
    if not u.scheme or not u.netloc or u.fragment:
        return None
    path = u.path.rstrip("/")
    return f"{u.scheme.lower()}://{u.netloc.lower()}{path}" + (f"?{u.query}" if u.query else "")


def valid_redirect_uri(uri: Any) -> bool:
    """https anywhere, or http on a loopback address (native apps such as Claude Code). No fragments."""
    if not isinstance(uri, str) or len(uri) > 2000:
        return False
    try:
        u = urlsplit(uri)
    except ValueError:
        return False
    if u.fragment or not u.hostname or u.username or u.password:
        return False
    if u.scheme == "https":
        return True
    return u.scheme == "http" and u.hostname in LOOPBACK_HOSTS


def redirect_matches(registered: list[str], given: str) -> bool:
    """Exact match, except that a loopback redirect may use any port (RFC 8252 section 7.3)."""
    if given in registered:
        return True
    try:
        g = urlsplit(given)
    except ValueError:
        return False
    if g.scheme != "http" or g.hostname not in LOOPBACK_HOSTS:
        return False
    for r in registered:
        ru = urlsplit(r)
        if ru.scheme == "http" and ru.hostname == g.hostname and ru.path == g.path and ru.query == g.query:
            return True
    return False


def pkce_ok(verifier: str, challenge: str) -> bool:
    if not verifier or not _VERIFIER_RE.match(verifier):
        return False
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return hmac.compare_digest(digest, challenge or "")


def add_query(uri: str, params: dict[str, str | None]) -> str:
    params = {k: v for k, v in params.items() if v is not None}
    return uri + ("&" if "?" in uri else "?") + urlencode(params)


class OAuth:
    def __init__(self, db: Database, cache: Cache, settings: Settings,
                 get_http: Callable[[], httpx.AsyncClient] | None = None, now: Callable[[], float] = time.time):
        self.db, self.cache, self.s, self.get_http, self.now = db, cache, settings, get_http, now

    # ================================================================== metadata
    def server_metadata(self) -> dict:
        base = self.s.issuer
        return {
            "issuer": base,
            "authorization_endpoint": base + "/oauth/authorize",
            "token_endpoint": base + "/oauth/token",
            "registration_endpoint": base + "/oauth/register",
            "revocation_endpoint": base + "/oauth/revoke",
            "response_types_supported": ["code"],
            "response_modes_supported": ["query"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": sorted(AUTH_METHODS),
            "revocation_endpoint_auth_methods_supported": sorted(AUTH_METHODS),
            "scopes_supported": ["inbox", "bot", "offline_access"],
            "authorization_response_iss_parameter_supported": True,
            "client_id_metadata_document_supported": bool(self.s.oauth_advertise_cimd),
            "service_documentation": "https://github.com/ttheew/bot-inbox/blob/main/docs/adding-bots.md",
        }

    def resource_metadata(self, which: str) -> dict:
        owner = which == "owner"
        return {
            "resource": self.s.owner_resource if owner else self.s.bot_resource,
            "authorization_servers": [self.s.issuer],
            "scopes_supported": ["inbox"] if owner else ["bot"],
            "bearer_methods_supported": ["header"],
            "resource_name": "Bot Inbox (your account)" if owner else "Bot Inbox (one bot)",
            "resource_documentation": "https://github.com/ttheew/bot-inbox/blob/main/docs/adding-bots.md",
        }

    def metadata_url(self, which: str) -> str:
        return self.s.public_url + ("/.well-known/oauth-protected-resource/mcp/owner" if which == "owner"
                                    else "/.well-known/oauth-protected-resource/mcp")

    def challenge(self, which: str, error: str | None = None, description: str | None = None) -> str:
        parts = [f'resource_metadata="{self.metadata_url(which)}"', f'scope="{"inbox" if which == "owner" else "bot"}"']
        if error:
            parts.insert(0, f'error="{error}"')
        if description:
            parts.append('error_description="' + description.replace('"', "'") + '"')
        return "Bearer " + ", ".join(parts)

    def which_resource(self, resource: str | None) -> str | None:
        r = normalize_resource(resource)
        if r == normalize_resource(self.s.owner_resource):
            return "owner"
        if r == normalize_resource(self.s.bot_resource):
            return "bot"
        return None

    async def _limit(self, key: str, limit: int, window: int, message: str) -> None:
        try:
            await self.cache.hit(key, limit, window, message)
        except RateLimited as e:
            raise OAuthError("slow_down", str(e), 429) from None

    # ================================================================== clients
    async def register(self, body: Any, ip: str = "?") -> dict:
        if not isinstance(body, dict):
            raise OAuthError("invalid_client_metadata", "send the client metadata as a JSON object")
        await self._limit(f"oauth:register:{ip}", self.s.oauth_registrations_per_ip_hour, 3600,
                          "too many client registrations from this address; try again later")
        uris = body.get("redirect_uris")
        if not isinstance(uris, list) or not 1 <= len(uris) <= 10:
            raise OAuthError("invalid_redirect_uri", "redirect_uris must list 1 to 10 URIs")
        for u in uris:
            if not valid_redirect_uri(u):
                raise OAuthError("invalid_redirect_uri",
                                 "each redirect URI must be https, or http on localhost or 127.0.0.1, with no fragment")
        method = body.get("token_endpoint_auth_method") or "none"
        if method not in AUTH_METHODS:
            raise OAuthError("invalid_client_metadata", f"token_endpoint_auth_method must be one of {sorted(AUTH_METHODS)}")
        grants = body.get("grant_types") or ["authorization_code", "refresh_token"]
        if not isinstance(grants, list) or "authorization_code" not in grants or \
                not set(grants) <= {"authorization_code", "refresh_token"}:
            raise OAuthError("invalid_client_metadata", "grant_types must include authorization_code "
                             "(and may include refresh_token)")
        rtypes = body.get("response_types") or ["code"]
        if rtypes != ["code"]:
            raise OAuthError("invalid_client_metadata", "response_types must be [\"code\"]")
        name = _clean(body.get("client_name"), 100)
        client_id = new_token("bic")
        secret = new_token("bcs") if method != "none" else None
        now = self.now()
        await self.db.exec(
            "INSERT INTO oauth_clients(client_id, client_name, redirect_uris, auth_method, secret_hash, created_at) "
            "VALUES(:c,:n,:r,:m,:s,:t)", c=client_id, n=name, r=json.dumps(uris), m=method,
            s=hash_token(secret) if secret else None, t=now)
        out = {"client_id": client_id, "client_id_issued_at": int(now), "client_name": name, "redirect_uris": uris,
               "grant_types": grants, "response_types": ["code"], "token_endpoint_auth_method": method}
        if secret:
            out.update(client_secret=secret, client_secret_expires_at=0)
        return {k: v for k, v in out.items() if v is not None}

    async def get_client(self, client_id: str) -> dict:
        if not client_id or len(client_id) > 512:
            raise OAuthError("invalid_client", "unknown client", 401)
        row = await self.db.one("SELECT * FROM oauth_clients WHERE client_id=:c", c=client_id)
        if client_id.startswith(("https://", "http://")):
            if not row or not row["fetched_at"] or self.now() - row["fetched_at"] > 86400:
                try:
                    row = await self._fetch_metadata_doc(client_id)
                except OAuthError:
                    # A recently fetched copy still works if the host is briefly unreachable.
                    if not row or self.now() - (row["fetched_at"] or 0) > 7 * 86400:
                        raise
        if not row:
            raise OAuthError("invalid_client", "unknown client; register it first", 401)
        row = dict(row)
        row["redirect_uris"] = json.loads(row["redirect_uris"])
        return row

    async def _fetch_metadata_doc(self, client_id: str) -> dict:
        """Fetch a Client ID Metadata Document: https only, public addresses only, small, no redirects."""
        bad = OAuthError("invalid_client", "could not use the client's metadata document", 401)
        u = urlsplit(client_id)
        if u.fragment or u.path in ("", "/") or (u.scheme != "https" and not self.s.allow_private_webhooks):
            raise bad
        if self.get_http is None:
            raise bad
        try:
            await check_outbound_url(client_id, allow_private=self.s.allow_private_webhooks)
            resp = await self.get_http().get(client_id, headers={"Accept": "application/json"}, timeout=5.0)
        except (UnsafeURL, httpx.HTTPError):
            raise bad from None
        if resp.status_code != 200 or len(resp.content) > 10_240:
            raise bad
        try:
            doc = resp.json()
        except ValueError:
            raise bad from None
        if not isinstance(doc, dict) or doc.get("client_id") != client_id:
            raise bad
        uris = doc.get("redirect_uris")
        if not isinstance(uris, list) or not uris or len(uris) > 20 or not all(valid_redirect_uri(x) for x in uris):
            raise bad
        method = doc.get("token_endpoint_auth_method") or "none"
        if method not in ("none", "private_key_jwt"):
            raise bad
        name = _clean(doc.get("client_name"), 100)
        now = self.now()
        await self.db.exec(
            "INSERT INTO oauth_clients(client_id, client_name, redirect_uris, auth_method, is_metadata_doc, created_at, "
            "fetched_at) VALUES(:c,:n,:r,'none',true,:t,:t) ON CONFLICT (client_id) DO UPDATE SET "
            "client_name=EXCLUDED.client_name, redirect_uris=EXCLUDED.redirect_uris, fetched_at=EXCLUDED.fetched_at",
            c=client_id, n=name, r=json.dumps(uris), t=now)
        return {"client_id": client_id, "client_name": name, "redirect_uris": json.dumps(uris), "auth_method": "none",
                "secret_hash": None, "is_metadata_doc": True, "created_at": now, "fetched_at": now}

    async def _authenticate_client(self, form: dict, auth_header: str) -> dict:
        client_id, secret = form.get("client_id"), form.get("client_secret")
        if auth_header.lower().startswith("basic "):
            try:
                raw = base64.b64decode(auth_header[6:].strip()).decode()
                cid, _, sec = raw.partition(":")
                client_id, secret = unquote(cid), unquote(sec)
            except (ValueError, UnicodeDecodeError):
                raise OAuthError("invalid_client", "bad Basic authorization header", 401) from None
        client = await self.get_client(client_id or "")
        if client["auth_method"] in ("client_secret_post", "client_secret_basic"):
            if not secret or not client["secret_hash"] or \
                    not hmac.compare_digest(hash_token(secret), client["secret_hash"]):
                raise OAuthError("invalid_client", "client authentication failed", 401)
        return client

    # ================================================================== authorization request
    async def start(self, params: dict, ip: str = "?") -> str:
        """Check an authorization request. Returns the console URL where the person signs in and approves.

        Raises PageError for a bad client or redirect URI (shown, never redirected), and returns an error redirect
        to the client for anything else that is wrong.
        """
        try:
            await self.cache.hit(f"oauth:authorize:{ip}", 120, 3600, "too many sign-in attempts")
        except RateLimited:
            raise PageError("Too many sign-in attempts from this address. Try again later.") from None
        try:
            client = await self.get_client(params.get("client_id") or "")
        except OAuthError:
            raise PageError("This app is not registered with Bot Inbox, or its details could not be read. "
                            "Remove the connector and add it again.") from None
        redirect_uri = params.get("redirect_uri")
        if not redirect_uri and len(client["redirect_uris"]) == 1:
            redirect_uri = client["redirect_uris"][0]
        if not redirect_uri or not redirect_matches(client["redirect_uris"], redirect_uri):
            raise PageError("The app asked to send you back to an address it did not register, so Bot Inbox "
                            "stopped here.")
        state = params.get("state")

        def fail(error: str, description: str) -> str:
            return add_query(redirect_uri, {"error": error, "error_description": description, "state": state,
                                            "iss": self.s.issuer})

        if params.get("response_type") != "code":
            return fail("unsupported_response_type", "only response_type=code is supported")
        challenge = params.get("code_challenge") or ""
        if not challenge or params.get("code_challenge_method") != "S256":
            return fail("invalid_request", "PKCE with code_challenge_method=S256 is required")
        if not re.match(r"^[A-Za-z0-9\-_]{43,128}$", challenge):
            return fail("invalid_request", "code_challenge is not a valid S256 challenge")
        scopes = set((params.get("scope") or "").split())
        if params.get("resource"):
            which = self.which_resource(params["resource"])
            if not which:
                return fail("invalid_target", f"resource must be {self.s.owner_resource} or {self.s.bot_resource}")
        else:
            which = "bot" if "bot" in scopes and "inbox" not in scopes else "owner"
        rid = secrets.token_urlsafe(24)
        await self.cache.set_json(f"oauthreq:{rid}", {
            "client_id": client["client_id"], "client_name": client["client_name"], "redirect_uri": redirect_uri,
            "state": state, "code_challenge": challenge, "which": which,
            "metadata_doc": bool(client["is_metadata_doc"]), "created_at": self.now(),
        }, self.s.oauth_request_ttl_seconds)
        return f"{self.s.public_url}/authorize?request={rid}"

    async def describe(self, rid: str) -> dict:
        req = await self.cache.get_json(f"oauthreq:{rid}") if rid else None
        if not req:
            raise OAuthError("invalid_request", "this sign-in request has expired; start again from the app", 404)
        u = urlsplit(req["redirect_uri"])
        loopback = u.hostname in LOOPBACK_HOSTS
        client_host = urlsplit(req["client_id"]).hostname if req["metadata_doc"] else None
        return {"client_name": req["client_name"] or "An unnamed app", "redirect_host": u.hostname,
                "loopback": loopback, "client_host": client_host, "target": req["which"],
                "resource": self.s.owner_resource if req["which"] == "owner" else self.s.bot_resource}

    async def decide(self, rid: str, user: dict, approve: bool, bot_id: int | None = None) -> str:
        """The person's answer on the consent page. Returns where to send the browser next."""
        req = await self.cache.get_json(f"oauthreq:{rid}") if rid else None
        if not req:
            raise OAuthError("invalid_request", "this sign-in request has expired; start again from the app", 404)
        base = {"state": req["state"], "iss": self.s.issuer}
        if not approve:
            await self.cache.delete(f"oauthreq:{rid}")
            return add_query(req["redirect_uri"], {"error": "access_denied",
                                                   "error_description": "the person declined", **base})
        if req["which"] == "bot":
            if not bot_id:
                raise OAuthError("invalid_request", "pick which bot this app acts as")
            row = await self.db.one("SELECT id FROM bots WHERE id=:b AND owner_id=:o", b=bot_id, o=user["id"])
            if not row:
                raise OAuthError("invalid_request", "no such bot")
        else:
            bot_id = None
        if await self.cache.pop_json(f"oauthreq:{rid}") is None:  # answered twice at once
            raise OAuthError("invalid_request", "this sign-in request has expired; start again from the app", 404)
        code = secrets.token_urlsafe(32)
        await self.cache.set_json(f"oauthcode:{hash_token(code)}", {
            "client_id": req["client_id"], "client_name": req["client_name"], "user_id": user["id"], "bot_id": bot_id,
            "redirect_uri": req["redirect_uri"], "code_challenge": req["code_challenge"], "which": req["which"],
            "expires_at": self.now() + self.s.oauth_code_ttl_seconds,
        }, self.s.oauth_code_ttl_seconds)
        return add_query(req["redirect_uri"], {"code": code, **base})

    # ================================================================== token endpoint
    async def token(self, form: dict, auth_header: str = "") -> dict:
        grant_type = form.get("grant_type")
        if grant_type == "authorization_code":
            return await self._exchange_code(form, auth_header)
        if grant_type == "refresh_token":
            return await self._refresh(form, auth_header)
        raise OAuthError("unsupported_grant_type", "grant_type must be authorization_code or refresh_token")

    async def _exchange_code(self, form: dict, auth_header: str) -> dict:
        client = await self._authenticate_client(form, auth_header)
        code = form.get("code") or ""
        ch = hash_token(code)
        data = await self.cache.pop_json(f"oauthcode:{ch}")
        if not data:
            used = await self.cache.get_json(f"oauthcodeused:{ch}")
            if used:  # a code used twice: revoke what it gave out, as OAuth 2.1 asks
                await self._revoke_grant_id(int(used))
            raise OAuthError("invalid_grant", "the authorization code is invalid, expired or already used")
        if data["client_id"] != client["client_id"] or data["expires_at"] < self.now():
            raise OAuthError("invalid_grant", "the authorization code is invalid, expired or already used")
        if form.get("redirect_uri") and form["redirect_uri"] != data["redirect_uri"]:
            raise OAuthError("invalid_grant", "redirect_uri does not match the authorization request")
        if not pkce_ok(form.get("code_verifier") or "", data["code_challenge"]):
            raise OAuthError("invalid_grant", "PKCE check failed (code_verifier)")
        if form.get("resource") and self.which_resource(form["resource"]) != data["which"]:
            raise OAuthError("invalid_target", "resource does not match the authorization request")
        resource = self.s.owner_resource if data["which"] == "owner" else self.s.bot_resource
        scope = "inbox" if data["which"] == "owner" else "bot"
        refresh = new_token("brt")
        now = self.now()
        gid = await self.db.val(
            "INSERT INTO oauth_grants(client_id, client_name, user_id, bot_id, resource, scope, redirect_host, "
            "refresh_hash, refresh_expires_at, created_at, last_used_at) VALUES(:c,:n,:u,:b,:r,:s,:h,:rh,:rx,:t,:t) "
            "RETURNING id", c=client["client_id"], n=data["client_name"], u=data["user_id"], b=data["bot_id"],
            r=resource, s=scope, h=urlsplit(data["redirect_uri"]).hostname, rh=hash_token(refresh),
            rx=now + self.s.oauth_refresh_days * 86400, t=now)
        await self.cache.set_json(f"oauthcodeused:{ch}", gid, self.s.oauth_code_ttl_seconds)
        access = await self._issue_access(gid)
        return self._token_response(access, refresh, scope)

    async def _refresh(self, form: dict, auth_header: str) -> dict:
        client = await self._authenticate_client(form, auth_header)
        token = form.get("refresh_token") or ""
        th = hash_token(token)
        now = self.now()
        grant = await self.db.one("SELECT * FROM oauth_grants WHERE refresh_hash=:h AND revoked_at IS NULL", h=th)
        if not grant:
            old = await self.db.one("SELECT id, rotated_at FROM oauth_grants WHERE prev_refresh_hash=:h "
                                    "AND revoked_at IS NULL", h=th)
            # An old refresh token used again means it leaked: end the grant. A quick retry (a lost response) is
            # refused without ending it.
            if old and now - (old["rotated_at"] or 0) > 120:
                await self._revoke_grant_id(old["id"])
            raise OAuthError("invalid_grant", "the refresh token is invalid, expired or revoked")
        if grant["client_id"] != client["client_id"]:
            raise OAuthError("invalid_grant", "the refresh token was issued to another client")
        if grant["refresh_expires_at"] < now:
            raise OAuthError("invalid_grant", "the refresh token has expired; sign in again")
        if form.get("resource") and normalize_resource(form["resource"]) != normalize_resource(grant["resource"]):
            raise OAuthError("invalid_target", "resource does not match this grant")
        new_refresh = new_token("brt")
        n = await self.db.exec(
            "UPDATE oauth_grants SET refresh_hash=:n, prev_refresh_hash=:o, rotated_at=:t, refresh_expires_at=:x, "
            "last_used_at=:t WHERE id=:id AND refresh_hash=:o AND revoked_at IS NULL",
            n=hash_token(new_refresh), o=th, t=now, x=now + self.s.oauth_refresh_days * 86400, id=grant["id"])
        if n != 1:
            raise OAuthError("invalid_grant", "the refresh token is invalid, expired or revoked")
        access = await self._issue_access(grant["id"])
        return self._token_response(access, new_refresh, grant["scope"])

    def _token_response(self, access: str, refresh: str, scope: str) -> dict:
        return {"access_token": access, "token_type": "Bearer", "expires_in": int(self.s.oauth_access_ttl_seconds),
                "refresh_token": refresh, "scope": scope}

    async def _issue_access(self, grant_id: int) -> str:
        token = new_token("bat")
        await self.db.exec("INSERT INTO oauth_access_tokens(token_hash, grant_id, expires_at) VALUES(:h,:g,:x)",
                           h=hash_token(token), g=grant_id, x=self.now() + self.s.oauth_access_ttl_seconds)
        return token

    # ================================================================== revocation
    async def revoke(self, form: dict, auth_header: str = "") -> None:
        """RFC 7009: always succeeds for a valid client, whether or not the token was known."""
        client = await self._authenticate_client(form, auth_header)
        th = hash_token(form.get("token") or "")
        row = await self.db.one("SELECT a.token_hash, g.client_id FROM oauth_access_tokens a "
                                "JOIN oauth_grants g ON g.id=a.grant_id WHERE a.token_hash=:h", h=th)
        if row and row["client_id"] == client["client_id"]:
            await self.db.exec("DELETE FROM oauth_access_tokens WHERE token_hash=:h", h=th)
            await self.cache.delete(f"oauth:at:{th}", f"auth:oat:{th}")
            return
        grant = await self.db.one("SELECT id, client_id FROM oauth_grants WHERE refresh_hash=:h", h=th)
        if grant and grant["client_id"] == client["client_id"]:
            await self._revoke_grant_id(grant["id"])

    async def _revoke_grant_id(self, grant_id: int) -> None:
        async with self.db.tx() as q:
            await q.exec("UPDATE oauth_grants SET revoked_at=COALESCE(revoked_at, :t), refresh_hash=NULL WHERE id=:id",
                         t=self.now(), id=grant_id)
            rows = await q.all("DELETE FROM oauth_access_tokens WHERE grant_id=:g RETURNING token_hash", g=grant_id)
        keys = [k for r in rows for k in (f"oauth:at:{r['token_hash']}", f"auth:oat:{r['token_hash']}")]
        await self.cache.delete(*keys)

    # ================================================================== checking access tokens
    async def lookup(self, token: str) -> dict | None:
        """The grant behind a live access token: {grant_id, user_id, bot_id, resource, expires_at}."""
        if not token or not token.startswith("bat_"):
            return None
        th = hash_token(token)
        cached = await self.cache.get_json(f"oauth:at:{th}")
        if cached is None:
            row = await self.db.one(
                "SELECT a.grant_id, a.expires_at, g.user_id, g.bot_id, g.resource FROM oauth_access_tokens a "
                "JOIN oauth_grants g ON g.id=a.grant_id WHERE a.token_hash=:h AND g.revoked_at IS NULL", h=th)
            if not row:
                return None
            cached = row
            ttl = int(min(self.s.auth_cache_seconds, row["expires_at"] - self.now()))
            if ttl > 0:
                await self.cache.set_json(f"oauth:at:{th}", row, ttl)
        if cached["expires_at"] <= self.now():
            return None
        return cached

    async def owner_for_token(self, token: str) -> dict | None:
        """The account behind an access token issued for /mcp/owner (an audience check, RFC 8707)."""
        g = await self.lookup(token)
        if not g or g["bot_id"] is not None or \
                normalize_resource(g["resource"]) != normalize_resource(self.s.owner_resource):
            return None
        return await self.db.one(f"SELECT {USER_COLS} FROM users WHERE id=:u", u=g["user_id"])

    # ================================================================== connected apps (console)
    async def list_grants(self, user: dict) -> list[dict]:
        rows = await self.db.all(
            "SELECT g.id, g.client_id, g.client_name, g.resource, g.scope, g.redirect_host, g.created_at, "
            "g.last_used_at, b.handle AS bot FROM oauth_grants g LEFT JOIN bots b ON b.id=g.bot_id "
            "WHERE g.user_id=:u AND g.revoked_at IS NULL ORDER BY g.created_at DESC", u=user["id"])
        for r in rows:
            r["target"] = "bot" if r["bot"] else "account"
            if r["client_id"].startswith("https://"):
                r["client_host"] = urlsplit(r["client_id"]).hostname
            r.pop("client_id")
        return rows

    async def revoke_for_user(self, user: dict, grant_id: int) -> None:
        row = await self.db.one("SELECT id FROM oauth_grants WHERE id=:id AND user_id=:u AND revoked_at IS NULL",
                                id=grant_id, u=user["id"])
        if not row:
            raise OAuthError("invalid_request", "no such connected app", 404)
        await self._revoke_grant_id(grant_id)
