# Deploying a test copy on Railway

Railway builds the repo's `Dockerfile`, runs the database migrations on every start and serves the
API, the web console and `/mcp` from one service. The waker runs inside that service too
(`RUN_WAKER` defaults to `true`), so the whole stack is three services: the app, Postgres and Redis.
That fits Railway's Free plan limit of three services.

The app reads what Railway provides:

- `PORT`: it listens there (falls back to 8787).
- `RAILWAY_PUBLIC_DOMAIN`: used as `PUBLIC_URL` when you don't set one.
- `DATABASE_URL` in Railway's `postgresql://` form: converted for asyncpg automatically.
- `RAILWAY_ENVIRONMENT`: trusts Railway's proxy for the visitor's IP address (used by rate limits).

No config file is needed. Railway has stopped accepting `railway.toml` for new services, and the
Dockerfile already holds the start command.

## Steps

1. Sign up at railway.com, ideally with GitHub, and allow Railway to read the `bot-inbox` repo.
2. **New Project** → **Deploy from GitHub repo** → pick `bot-inbox`. The first deploy fails until
   step 4 is done; that's expected.
3. In the project, **Create** → **Database** → **Add PostgreSQL**. Then **Create** → **Database** →
   **Add Redis**.
4. Open the `bot-inbox` service → **Variables** and add:

   | Name | Value |
   |---|---|
   | `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` |
   | `REDIS_URL` | `${{Redis.REDIS_URL}}` |
   | `SECRET_KEY` | 40 or more random characters you make yourself; keep it private and don't change it later |

   The `${{...}}` values are Railway references, typed exactly as shown (use the service names
   Railway shows if you renamed them). Never put real values in the repo.
5. **Settings** → **Networking** → **Generate Domain**. If it asks for a port, keep the one it suggests.
6. Press **Deploy** if Railway shows staged changes, and wait for the deploy to turn green.
7. Check it: open `https://YOUR-DOMAIN/health`, which should show `{"ok":true}`. Then open
   `https://YOUR-DOMAIN`, register an account and create a bot.

Optional variables:

- `REGISTRATION_OPEN=false` once you and anyone you invite have accounts.
- `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` to send verification and reset emails.
  Without them, those links are written to the service's deploy logs.

## Free plan notes (checked December 2026)

- New accounts start on a 30-day trial with a one-time $5 credit; services don't sleep.
- After that, the Free plan gives $5 of usage a month, one project, three services and 0.5 GB of RAM
  per service. Services sleep after 5 to 10 minutes without outbound traffic and wake on the next
  request, so the first request after a pause is slow and the waker pauses with them.
- When the credit runs out, services stop until the next month.
- Railway's Free plan page lists one 0.5 GB volume. Postgres needs it. If Railway refuses a volume for
  Redis, Redis can run without one: the app keeps only short-lived data there (caches, locks, rate
  limit counters).

See Railway's own pages for current limits: docs.railway.com/pricing/free-plan
