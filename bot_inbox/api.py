"""JSON API for the web console (and scripts, with a personal API token).

Browsers sign in with a session cookie (HttpOnly, SameSite=Lax) and send the CSRF token in X-CSRF-Token on
every change. Scripts send `Authorization: Bearer bip_...` instead and need no CSRF token.
"""
from __future__ import annotations

import secrets
from typing import Callable

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .accounts import Accounts, client_ip
from .config import Settings
from .oauth import OAuth, OAuthError
from .service import Inbox

SESSION_COOKIE = "bi_session"
CSRF_COOKIE = "bi_csrf"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


# ------------------------------------------------------------------ request bodies
class RegisterIn(BaseModel):
    email: str
    handle: str
    password: str
    display_name: str | None = None


class LoginIn(BaseModel):
    email: str
    password: str


class TokenIn(BaseModel):
    token: str


class EmailIn(BaseModel):
    email: str


class ResetIn(BaseModel):
    token: str
    password: str


class PasswordIn(BaseModel):
    current: str
    new: str


class PasswordOnly(BaseModel):
    password: str


class ProfileIn(BaseModel):
    display_name: str | None = None
    notify_url: str | None = None


class NameIn(BaseModel):
    name: str


class BotIn(BaseModel):
    name: str
    kind: str = "poll"
    display_name: str | None = None
    description: str | None = None
    team: str | None = None
    role: str | None = None
    external: bool = False
    discoverable: bool = False
    wake_url: str | None = None
    wake_secret: str | None = None
    wake_headers: dict[str, str] | None = None
    wakes_per_day: int | None = Field(default=None, ge=0, le=1000)
    turn_timeout_hours: float | None = Field(default=None, gt=0, le=72)


class BotPatch(BaseModel):
    kind: str | None = None
    display_name: str | None = None
    description: str | None = None
    team: str | None = None
    role: str | None = None
    external: bool | None = None
    discoverable: bool | None = None
    wake_url: str | None = None
    wake_secret: str | None = None
    wake_headers: dict[str, str] | None = None
    wakes_per_day: int | None = Field(default=None, ge=0, le=1000)
    turn_timeout_hours: float | None = Field(default=None, gt=0, le=72)
    status: str | None = None


class TeamIn(BaseModel):
    name: str
    description: str | None = None


class TeamPatch(BaseModel):
    description: str | None = None


class ContactIn(BaseModel):
    your_bot: str
    other_bot: str
    note: str | None = None


class Participant(BaseModel):
    handle: str
    role: str | None = None


class TaskIn(BaseModel):
    goal: str
    participants: list[Participant]
    title: str | None = None
    kind: str = "work"
    max_turns: int | None = Field(default=None, ge=1, le=200)
    checkin_every: int | None = Field(default=None, ge=1, le=200)
    deadline_days: float | None = Field(default=None, gt=0, le=30)
    first_turn: str | None = None
    parent_task_id: str | None = None


class ContinueIn(BaseModel):
    extra_turns: int = Field(default=0, ge=0, le=200)
    extra_days: float = Field(default=0, ge=0, le=30)
    note: str | None = None


class NoteIn(BaseModel):
    text: str


class TurnIn(BaseModel):
    to: str


class HandleIn(BaseModel):
    handle: str
    role: str | None = None


class ConsentIn(BaseModel):
    request: str
    approve: bool
    bot_id: int | None = None
    new_bot_name: str | None = None


def build_api(get_inbox: Callable[[], Inbox], get_accounts: Callable[[], Accounts], settings: Settings,
              get_oauth: Callable[[], OAuth] | None = None) -> APIRouter:
    r = APIRouter(prefix="/api")

    def set_session_cookies(resp: Response, sid: str, csrf: str) -> None:
        age = int(settings.session_days * 86400)
        resp.set_cookie(SESSION_COOKIE, sid, max_age=age, httponly=True, secure=settings.cookie_secure,
                        samesite="lax", path="/")
        resp.set_cookie(CSRF_COOKIE, csrf, max_age=age, httponly=False, secure=settings.cookie_secure,
                        samesite="lax", path="/")

    def clear_cookies(resp: Response) -> None:
        resp.delete_cookie(SESSION_COOKIE, path="/")
        resp.delete_cookie(CSRF_COOKIE, path="/")

    async def current_user(request: Request) -> dict:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            user = await get_accounts().api_token_user(auth[7:].strip())
            if not user:
                raise HTTPException(401, "invalid API token")
            return user
        found = await get_accounts().session_user(request.cookies.get(SESSION_COOKIE, ""))
        if not found:
            raise HTTPException(401, "not signed in")
        user, csrf = found
        if request.method in UNSAFE:
            sent = request.headers.get("x-csrf-token", "")
            if not sent or not secrets.compare_digest(sent, csrf):
                raise HTTPException(403, "missing or wrong CSRF token; reload the page")
        return user

    async def verified_user(user: dict = Depends(current_user)) -> dict:
        if settings.require_email_verification and not user.get("email_verified_at"):
            raise HTTPException(403, "confirm your email address first (check your inbox)")
        return user

    def ip(request: Request) -> str:
        return client_ip(dict(request.headers), request.client.host if request.client else None)

    # ------------------------------------------------------------------ public
    @r.get("/config")
    async def config() -> dict:
        return {"registration_open": settings.registration_open,
                "require_email_verification": settings.require_email_verification,
                "public_url": settings.public_url, "mcp_url": settings.bot_resource,
                "owner_mcp_url": settings.owner_resource,
                "password_min_length": settings.password_min_length}

    @r.post("/auth/register")
    async def register(body: RegisterIn, request: Request, response: Response) -> dict:
        acc = get_accounts()
        user = await acc.register(body.email, body.handle, body.password, body.display_name, ip=ip(request))
        sid, csrf = await acc.create_session(user["id"], request.headers.get("user-agent", ""))
        set_session_cookies(response, sid, csrf)
        return {"user": acc.public(user), "csrf": csrf}

    @r.post("/auth/login")
    async def login(body: LoginIn, request: Request, response: Response) -> dict:
        acc = get_accounts()
        user, sid, csrf = await acc.login(body.email, body.password, ip=ip(request),
                                          user_agent=request.headers.get("user-agent", ""))
        set_session_cookies(response, sid, csrf)
        return {"user": acc.public(user), "csrf": csrf}

    @r.post("/auth/logout")
    async def logout(request: Request, response: Response) -> dict:
        await get_accounts().logout(request.cookies.get(SESSION_COOKIE, ""))
        clear_cookies(response)
        return {"ok": True}

    @r.get("/auth/me")
    async def me(request: Request) -> dict:
        found = await get_accounts().session_user(request.cookies.get(SESSION_COOKIE, ""))
        if not found:
            auth = request.headers.get("authorization", "")
            user = await get_accounts().api_token_user(auth[7:].strip()) if auth.lower().startswith("bearer ") else None
            if not user:
                raise HTTPException(401, "not signed in")
            return {"user": Accounts.public(user), "csrf": None}
        return {"user": Accounts.public(found[0]), "csrf": found[1]}

    @r.post("/auth/verify")
    async def verify(body: TokenIn) -> dict:
        return {"user": Accounts.public(await get_accounts().verify_email(body.token))}

    @r.post("/auth/resend-verification")
    async def resend(user: dict = Depends(current_user)) -> dict:
        await get_accounts().send_verification(user)
        return {"ok": True}

    @r.post("/auth/forgot")
    async def forgot(body: EmailIn, request: Request) -> dict:
        await get_accounts().request_password_reset(body.email, ip=ip(request))
        return {"ok": True, "detail": "If that email has an account, a reset link is on its way."}

    @r.post("/auth/reset")
    async def reset(body: ResetIn) -> dict:
        await get_accounts().reset_password(body.token, body.password)
        return {"ok": True}

    # ------------------------------------------------------------------ account
    @r.post("/auth/password")
    async def change_password(body: PasswordIn, request: Request, user: dict = Depends(current_user)) -> dict:
        await get_accounts().change_password(user, body.current, body.new, request.cookies.get(SESSION_COOKIE))
        return {"ok": True}

    @r.post("/auth/logout-all")
    async def logout_all(request: Request, user: dict = Depends(current_user)) -> dict:
        await get_accounts().logout_everywhere(user, request.cookies.get(SESSION_COOKIE))
        return {"ok": True}

    @r.patch("/me")
    async def update_me(body: ProfileIn, user: dict = Depends(current_user)) -> dict:
        row, secret = await get_accounts().update_profile(user, body.display_name, body.notify_url)
        return {"user": Accounts.public(row), "notify_secret": secret}

    @r.get("/me/notify-secret")
    async def notify_secret(user: dict = Depends(current_user)) -> dict:
        return {"notify_secret": await get_accounts().notify_secret(user)}

    @r.delete("/me")
    async def delete_me(body: PasswordOnly, response: Response, user: dict = Depends(current_user)) -> dict:
        await get_accounts().delete_account(user, body.password)
        clear_cookies(response)
        return {"ok": True}

    @r.get("/tokens")
    async def tokens(user: dict = Depends(current_user)) -> list[dict]:
        return await get_accounts().list_api_tokens(user)

    @r.post("/tokens")
    async def new_token(body: NameIn, user: dict = Depends(verified_user)) -> dict:
        row, token = await get_accounts().create_api_token(user, body.name)
        return {**row, "token": token}

    @r.delete("/tokens/{token_id}")
    async def revoke_token(token_id: int, user: dict = Depends(current_user)) -> dict:
        await get_accounts().revoke_api_token(user, token_id)
        return {"ok": True}

    # ------------------------------------------------------------------ dashboard
    # ------------------------------------------------------------------ for bots (bot token)
    @r.get("/bot/wait")
    async def bot_wait(request: Request, timeout: float = 45) -> dict:
        """Long-poll for scripts: the same as the wait_for_messages tool, with the bot token as Bearer."""
        auth = request.headers.get("authorization", "")
        bot = await get_inbox().auth_bot(auth[7:].strip()) if auth.lower().startswith("bearer ") else None
        if not bot:
            raise HTTPException(401, "send the bot token as Authorization: Bearer bib_...")
        return await get_inbox().wait_for_messages(bot, timeout)

    @r.get("/overview")
    async def overview(user: dict = Depends(current_user)) -> dict:
        return await get_inbox().owner_overview(user)

    # ------------------------------------------------------------------ bots
    @r.get("/bots")
    async def bots(user: dict = Depends(current_user)) -> list[dict]:
        return await get_inbox().owner_bots(user)

    @r.post("/bots")
    async def create_bot(body: BotIn, user: dict = Depends(verified_user)) -> dict:
        bot, token, secret = await get_inbox().create_bot(user, **body.model_dump(exclude={"kind", "name"}),
                                                          name=body.name, kind=body.kind)
        return {"bot": bot, "token": token, "wake_secret": secret,
                "note": "Copy the token now: it is shown only once."}

    @r.get("/bots/{bot_id}")
    async def get_bot(bot_id: int, user: dict = Depends(current_user)) -> dict:
        return await get_inbox().owner_get_bot(user, bot_id)

    @r.patch("/bots/{bot_id}")
    async def patch_bot(bot_id: int, body: BotPatch, user: dict = Depends(verified_user)) -> dict:
        return await get_inbox().update_bot(user, bot_id, **body.model_dump(exclude_unset=True))

    @r.delete("/bots/{bot_id}")
    async def delete_bot(bot_id: int, user: dict = Depends(current_user)) -> dict:
        return await get_inbox().delete_bot(user, bot_id)

    @r.post("/bots/{bot_id}/rotate-token")
    async def rotate(bot_id: int, user: dict = Depends(verified_user)) -> dict:
        return {"token": await get_inbox().rotate_bot_token(user, bot_id),
                "note": "Copy the token now: it is shown only once. The old token stopped working."}

    @r.get("/bots/{bot_id}/wake-secret")
    async def wake_secret(bot_id: int, user: dict = Depends(current_user)) -> dict:
        return {"wake_secret": await get_inbox().reveal_wake_secret(user, bot_id)}

    @r.get("/bots/{bot_id}/messages")
    async def bot_messages(bot_id: int, limit: int = 50, user: dict = Depends(current_user)) -> list[dict]:
        return await get_inbox().owner_bot_messages(user, bot_id, limit)

    @r.get("/directory")
    async def directory(q: str = "", user: dict = Depends(current_user)) -> list[dict]:
        return await get_inbox().directory(user, q)

    # ------------------------------------------------------------------ teams
    @r.get("/teams")
    async def teams(user: dict = Depends(current_user)) -> list[dict]:
        return await get_inbox().owner_teams(user)

    @r.post("/teams")
    async def create_team(body: TeamIn, user: dict = Depends(verified_user)) -> dict:
        return await get_inbox().create_team(user, body.name, body.description)

    @r.patch("/teams/{team_id}")
    async def patch_team(team_id: int, body: TeamPatch, user: dict = Depends(current_user)) -> dict:
        return await get_inbox().update_team(user, team_id, body.description)

    @r.delete("/teams/{team_id}")
    async def delete_team(team_id: int, user: dict = Depends(current_user)) -> dict:
        return await get_inbox().delete_team(user, team_id)

    # ------------------------------------------------------------------ contacts
    @r.get("/contacts")
    async def contacts(user: dict = Depends(current_user)) -> list[dict]:
        return await get_inbox().owner_contacts(user)

    @r.post("/contacts/request")
    async def request_contact(body: ContactIn, user: dict = Depends(verified_user)) -> dict:
        return await get_inbox().owner_request_contact(user, body.your_bot, body.other_bot, body.note)

    @r.post("/contacts/approve")
    async def approve_contact(body: ContactIn, user: dict = Depends(verified_user)) -> dict:
        return await get_inbox().owner_decide_contact(user, body.your_bot, body.other_bot, True)

    @r.post("/contacts/block")
    async def block_contact(body: ContactIn, user: dict = Depends(current_user)) -> dict:
        return await get_inbox().owner_decide_contact(user, body.your_bot, body.other_bot, False)

    # ------------------------------------------------------------------ tasks and assignment
    @r.get("/tasks")
    async def tasks(status: str | None = None, user: dict = Depends(current_user)) -> list[dict]:
        return await get_inbox().owner_tasks(user, status)

    @r.post("/tasks")
    async def create_task(body: TaskIn, user: dict = Depends(verified_user)) -> dict:
        return await get_inbox().create_task(
            goal=body.goal, participants=[(p.handle, p.role) for p in body.participants], kind=body.kind,
            title=body.title, by_owner=user, max_turns=body.max_turns, checkin_every=body.checkin_every,
            deadline_days=body.deadline_days, first_turn=body.first_turn, parent_task_id=body.parent_task_id)

    @r.get("/tasks/{task_id}")
    async def get_task(task_id: str, user: dict = Depends(current_user)) -> dict:
        return await get_inbox().owner_get_task(user, task_id)

    @r.post("/tasks/{task_id}/continue")
    async def cont(task_id: str, body: ContinueIn, user: dict = Depends(verified_user)) -> dict:
        return await get_inbox().owner_continue(user, task_id, body.extra_turns, body.extra_days, body.note)

    @r.post("/tasks/{task_id}/note")
    async def note(task_id: str, body: NoteIn, user: dict = Depends(verified_user)) -> dict:
        return await get_inbox().owner_note(user, task_id, body.text)

    @r.post("/tasks/{task_id}/stop")
    async def stop(task_id: str, user: dict = Depends(current_user)) -> dict:
        return await get_inbox().owner_stop(user, task_id)

    @r.post("/tasks/{task_id}/approve")
    async def approve(task_id: str, user: dict = Depends(verified_user)) -> dict:
        return await get_inbox().owner_decide_agreement(user, task_id, True)

    @r.post("/tasks/{task_id}/reject")
    async def reject(task_id: str, user: dict = Depends(current_user)) -> dict:
        return await get_inbox().owner_decide_agreement(user, task_id, False)

    @r.post("/tasks/{task_id}/turn")
    async def pass_turn(task_id: str, body: TurnIn, user: dict = Depends(verified_user)) -> dict:
        return await get_inbox().owner_pass_turn(user, task_id, body.to)

    @r.post("/tasks/{task_id}/participants")
    async def add_participant(task_id: str, body: HandleIn, user: dict = Depends(verified_user)) -> dict:
        return await get_inbox().owner_add_participant(user, task_id, body.handle, body.role)

    @r.post("/tasks/{task_id}/participants/remove")
    async def remove_participant(task_id: str, body: HandleIn, user: dict = Depends(current_user)) -> dict:
        return await get_inbox().owner_remove_participant(user, task_id, body.handle)

    # ------------------------------------------------------------------ OAuth sign-in from MCP hosts
    def oauth() -> OAuth:
        if get_oauth is None:
            raise HTTPException(404, "OAuth is not enabled")
        return get_oauth()

    @r.get("/oauth/request/{request_id}")
    async def oauth_request(request_id: str) -> dict:
        """What the consent page shows: which app, where it sends you back, and what it asks for."""
        try:
            return await oauth().describe(request_id)
        except OAuthError as e:
            raise HTTPException(e.status, e.description) from None

    @r.post("/oauth/decision")
    async def oauth_decision(body: ConsentIn, user: dict = Depends(current_user)) -> dict:
        if body.approve and settings.require_email_verification and not user.get("email_verified_at"):
            raise HTTPException(403, "confirm your email address first (check your inbox)")
        bot_id = body.bot_id
        try:
            if body.approve and not bot_id and body.new_bot_name:
                info = await oauth().describe(body.request)
                if info["target"] == "bot":
                    bot, _token, _secret = await get_inbox().create_bot(
                        user, body.new_bot_name, "poll", description=f"Signed in from {info['client_name']}"[:200])
                    bot_id = bot["id"]
            return {"redirect_to": await oauth().decide(body.request, user, body.approve, bot_id)}
        except OAuthError as e:
            raise HTTPException(e.status, e.description) from None

    @r.get("/oauth/apps")
    async def connected_apps(user: dict = Depends(current_user)) -> list[dict]:
        return await oauth().list_grants(user)

    @r.delete("/oauth/apps/{grant_id}")
    async def disconnect_app(grant_id: int, user: dict = Depends(current_user)) -> dict:
        try:
            await oauth().revoke_for_user(user, grant_id)
        except OAuthError as e:
            raise HTTPException(e.status, e.description) from None
        return {"ok": True}

    return r
