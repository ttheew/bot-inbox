# 1. Build the web console.
FROM node:22-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build -- --outDir /static

# 2. The Python app.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt
COPY alembic.ini pyproject.toml ./
COPY migrations ./migrations
COPY bot_inbox ./bot_inbox
COPY --from=web /static ./bot_inbox/static
RUN useradd --system --uid 10001 --no-create-home app && chown -R app /app
USER app
# Listens on $PORT when the host sets it (Railway does), otherwise on 8787.
ENV INBOX_HOST=0.0.0.0
EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import os,urllib.request,sys; p=os.environ.get('INBOX_PORT') or os.environ.get('PORT') or '8787'; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:'+p+'/health').status==200 else 1)"
CMD ["sh", "-c", "python -m bot_inbox.cli migrate && python -m bot_inbox.cli serve"]
