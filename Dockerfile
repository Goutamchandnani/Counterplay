FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    COUNTERPLAY_DATA_DIR=/app/data/processed

WORKDIR /app

RUN groupadd --system counterplay \
    && useradd --system --gid counterplay --home-dir /app --no-create-home counterplay

COPY backend/pyproject.toml backend/pyproject.toml
COPY backend/counterplay/ backend/counterplay/
RUN pip install --no-cache-dir ./backend

COPY --chown=counterplay:counterplay data/maps/ /app/data/maps/

USER counterplay
EXPOSE 8000

CMD ["sh", "-c", "exec uvicorn counterplay.api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]