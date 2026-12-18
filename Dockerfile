FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    COUNTERPLAY_DATA_DIR=/app/data/processed \
    COUNTERPLAY_MAPS_DIR=/app/data/maps \
    HF_HOME=/app/data/hf-cache \
    HF_HUB_CACHE=/app/data/hf-cache/hub \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system counterplay \
    && useradd --system --gid counterplay --home-dir /app --no-create-home counterplay \
    && install -d -o counterplay -g counterplay /app/data/processed /app/data/hf-cache

COPY backend/pyproject.toml backend/uv.lock backend/
COPY backend/counterplay/ backend/counterplay/
RUN pip install --no-cache-dir uv \
    && uv sync --project backend --frozen --no-dev

ENV PATH="/app/backend/.venv/bin:${PATH}"

COPY --chown=counterplay:counterplay data/maps/ /app/data/maps/
COPY scripts/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod 0755 /usr/local/bin/docker-entrypoint.sh

USER counterplay
EXPOSE 8000 7860

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; port = os.getenv('PORT') or '8000'; urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=2)"]

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]