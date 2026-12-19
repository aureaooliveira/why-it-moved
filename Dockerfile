# syntax=docker/dockerfile:1

# Stage 1: build the frontend.
FROM node:22-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Python app with the built frontend.
FROM python:3.12-slim AS app
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock README.md alembic.ini ./
COPY src/ src/
RUN uv sync --frozen --no-dev
COPY --from=frontend /build/dist frontend/dist
EXPOSE 8000
# Run migrations, then the pipeline and API in one process.
# Bind 0.0.0.0 so the port is reachable from outside the container.
ENTRYPOINT ["sh", "-c", "alembic upgrade head && exec whyitmoved serve --host 0.0.0.0 --port 8000"]
