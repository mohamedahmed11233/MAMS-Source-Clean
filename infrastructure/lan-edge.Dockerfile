FROM node:24-bookworm-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM caddy:2.10-alpine
COPY --from=frontend /app/frontend/dist /srv
COPY infrastructure/lan.Caddyfile /etc/caddy/Caddyfile
