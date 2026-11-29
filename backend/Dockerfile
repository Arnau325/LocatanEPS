FROM ghcr.io/astral-sh/uv:0.13.10 AS uv
FROM python:3.12-slim
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock backend/
RUN uv sync --project backend --locked --no-dev
COPY backend/app backend/app
COPY config config
COPY contracts contracts
COPY scripts/data.py scripts/data.py
ENV PATH="/app/backend/.venv/bin:$PATH"
CMD ["uvicorn", "app.main:app", "--app-dir", "backend", "--host", "0.0.0.0", "--port", "8000"]
