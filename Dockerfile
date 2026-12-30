# syntax=docker/dockerfile:1
# Atlas Search image: builds the React frontend, then serves it (and the API) from FastAPI.

# ---------- stage 1: frontend build ----------
FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/bun.lock* ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- stage 2: backend runtime ----------
FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/atlas-venv
WORKDIR /app/backend

RUN pip install --no-cache-dir "uv>=0.6,<1.0"

# Install locked runtime dependencies only (no dev group, no optional semantic extra:
# the image therefore uses the labelled lexical fallback for semantic/hybrid ranking).
COPY backend/pyproject.toml backend/uv.lock backend/README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/app ./app
COPY --from=frontend /app/frontend/dist /app/frontend/dist

ENV PATH="/opt/atlas-venv/bin:$PATH" \
    ATLAS_FRONTEND_DIST=/app/frontend/dist \
    ATLAS_DATABASE_URL=sqlite:////data/atlas.db \
    ATLAS_ENV=production

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
