FROM postgres:17-bookworm AS pgtools
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg libpq5 liblz4-1 libzstd1 && rm -rf /var/lib/apt/lists/*
COPY --from=pgtools /usr/lib/postgresql/17/bin/pg_dump /usr/local/bin/pg_dump
COPY --from=pgtools /usr/lib/postgresql/17/bin/pg_restore /usr/local/bin/pg_restore
COPY --from=pgtools /usr/lib/x86_64-linux-gnu/libpq.so.5* /usr/lib/x86_64-linux-gnu/
WORKDIR /app/backend
COPY backend/requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt -c requirements-lock.txt
RUN useradd --create-home mams && mkdir -p /data/media /data/scheduler && chown -R mams:mams /data
COPY --chown=mams:mams backend/ ./
COPY --chown=mams:mams infrastructure/setup_env.py /app/infrastructure/setup_env.py
COPY --chown=mams:mams .env.example /app/.env.example
USER mams
EXPOSE 8000
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
