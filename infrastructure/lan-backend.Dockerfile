FROM postgres:17-bookworm AS pgtools
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libpq5 liblz4-1 libzstd1 && rm -rf /var/lib/apt/lists/*
COPY --from=pgtools /usr/lib/postgresql/17/bin/pg_dump /usr/lib/postgresql/17/bin/pg_restore /usr/local/bin/
COPY --from=pgtools /usr/lib/x86_64-linux-gnu/libpq.so.5* /usr/lib/x86_64-linux-gnu/
WORKDIR /app/backend
COPY backend/requirements.txt backend/requirements-lock.txt ./
RUN pip install --no-cache-dir -r requirements.txt -c requirements-lock.txt
RUN useradd --uid 10001 --create-home mams && install -d -o mams -g mams /data/media /data/backups /data/scheduler /data/folder-import /app/backend/staticfiles
COPY --chown=mams:mams backend/ ./
COPY --chown=mams:mams infrastructure/lan_settings.py ./config/lan_settings.py
USER mams
