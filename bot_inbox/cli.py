"""Command line: run the server or the waker, apply migrations, and a few admin commands.

    bot-inbox migrate              apply database migrations
    bot-inbox serve                run the web app (API, console, MCP; plus the waker if RUN_WAKER=true)
    bot-inbox worker               run only the waker (use with RUN_WAKER=false on the web app)
    bot-inbox create-user EMAIL HANDLE [--admin]   create an account (asks for a password)
    bot-inbox set-password EMAIL   set a new password (asks for it)
    bot-inbox list                 users and bots
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import os
import sys

from .accounts import Accounts
from .cache import Cache
from .config import Settings
from .db import Database
from .mailer import Mailer
from .security import hash_password
from .service import Inbox, InboxError
from .waker import Waker


def _alembic_config():
    from alembic.config import Config

    here = os.path.dirname(os.path.abspath(__file__))
    for root in (os.getcwd(), os.path.dirname(here)):
        ini = os.path.join(root, "alembic.ini")
        if os.path.exists(ini):
            return Config(ini)
    raise SystemExit("alembic.ini not found; run from the project folder")


def migrate() -> None:
    from alembic import command

    command.upgrade(_alembic_config(), "head")


async def _worker(s: Settings) -> None:
    db, cache = Database(s.database_url), Cache(s.redis_url)
    inbox = Inbox(db, cache, s)
    waker = Waker(inbox, s)
    stop = asyncio.Event()
    try:
        await waker.run_forever(stop)
    finally:
        await waker.http.aclose()
        await cache.close()
        await db.close()


async def _admin(args: argparse.Namespace, s: Settings) -> None:
    db, cache = Database(s.database_url), Cache(s.redis_url)
    acc = Accounts(db, cache, s, Mailer(s))
    try:
        if args.cmd == "create-user":
            pw = os.environ.get("NEW_PASSWORD") or getpass.getpass("Password: ")
            s.registration_open = True
            user = await acc.register(args.email, args.handle, pw, send_email=False, admin_override=True)
            await db.exec("UPDATE users SET email_verified_at=COALESCE(email_verified_at, extract(epoch from now())),"
                          " is_admin=is_admin OR :a WHERE id=:id", a=bool(args.admin), id=user["id"])
            print(f"created @{user['handle']} ({user['email']})")
        elif args.cmd == "set-password":
            pw = os.environ.get("NEW_PASSWORD") or getpass.getpass("New password: ")
            if len(pw) < s.password_min_length:
                raise InboxError(f"password must be at least {s.password_min_length} characters")
            n = await db.exec("UPDATE users SET password_hash=:p WHERE email=:e", p=hash_password(pw),
                              e=args.email.lower())
            print("password set" if n else "no such user")
        elif args.cmd == "list":
            for u in await db.all("SELECT id, handle, email, is_admin, email_verified_at FROM users ORDER BY id"):
                print(f"@{u['handle']:<20} {u['email']:<30} admin={u['is_admin']} verified={bool(u['email_verified_at'])}")
            for b in await db.all("SELECT b.handle, b.kind, b.status, t.name AS team FROM bots b "
                                  "LEFT JOIN teams t ON t.id=b.team_id ORDER BY b.id"):
                print(f"  {b['handle']:<36} {b['kind']:<16} {b['status']:<12} team={b['team'] or '-'}")
    finally:
        await cache.close()
        await db.close()


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="bot-inbox", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("serve")
    sub.add_parser("worker")
    c = sub.add_parser("create-user")
    c.add_argument("email")
    c.add_argument("handle")
    c.add_argument("--admin", action="store_true")
    sp = sub.add_parser("set-password")
    sp.add_argument("email")
    sub.add_parser("list")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = Settings()
    if args.cmd == "migrate":
        migrate()
        return
    s.check()
    if args.cmd == "serve":
        from .app import main as serve
        serve()
    elif args.cmd == "worker":
        asyncio.run(_worker(s))
    else:
        try:
            asyncio.run(_admin(args, s))
        except InboxError as e:
            print(f"error: {e}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
