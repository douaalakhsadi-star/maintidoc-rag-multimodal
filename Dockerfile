# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv
FROM python:3.12-slim-bookworm

COPY --from=uv /uv /uvx /usr/local/bin/
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    HOME=/home/maintidoc \
    HF_HOME=/home/maintidoc/.cache/huggingface
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 maintidoc \
    && useradd --uid 1000 --gid maintidoc --create-home maintidoc
COPY pyproject.toml uv.lock ./
# La resolution Linux provient du verrou existant, sans mettre les versions a jour.
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_CACHE_DIR=/root/.cache/uv uv sync --locked --no-dev --no-install-project \
    && .venv/bin/python -c "import torch; assert torch.version.cuda is None, 'PyTorch CPU attendu'"
COPY maintidoc/ ./maintidoc/
COPY scripts/__init__.py scripts/run_container.py scripts/check_docker.py scripts/corpus.py ./scripts/
COPY app_maintidoc.py bot_discord_etape4.py ./
RUN mkdir -p /app/data /home/maintidoc/.cache/huggingface \
    && chown -R maintidoc:maintidoc /app/data /home/maintidoc
USER maintidoc
ENTRYPOINT ["python", "-m", "scripts.run_container"]
CMD ["api"]
