# Stage 1: build the React app
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI serves the API under /api and the built app from / (one URL, no CORS)
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 \
    LOTLENS_RUNTIME_DB=/tmp/lotlens_runtime.db
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/app backend/app
COPY backend/prompts backend/prompts
# the diagnoser reads the feature vocabulary and simulator settings from ml/config
COPY ml/config ml/config
COPY data/lotlens_app.db data/llm_cache_seed.json data/
COPY data/hero_photos data/hero_photos
COPY docs/evaluation_results.json docs/evaluation_results.json
COPY --from=web /web/dist frontend/dist
RUN useradd --create-home lotlens && chown -R lotlens /app
USER lotlens
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8080\")}/api/health')"
CMD ["sh", "-c", "uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port ${PORT}"]
