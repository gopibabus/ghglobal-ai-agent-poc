FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_NO_CACHE=1 \
    TIKTOKEN_CACHE_DIR=/app/.tiktoken-cache
WORKDIR /app
RUN pip install --no-cache-dir uv==0.13.9
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
RUN .venv/bin/python -c "from tiktoken import get_encoding; get_encoding('o200k_base')"
COPY app ./app
CMD [".venv/bin/uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

FROM runtime AS test
RUN uv sync --locked
COPY tests ./tests
CMD [".venv/bin/python", "-m", "pytest", "-q"]
