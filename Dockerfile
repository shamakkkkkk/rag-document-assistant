# One image for everything: the API also serves the built React app. The same image runs on your
# computer (docker-compose.yml) and on a host such as Render (render.yaml).

FROM node:24-alpine AS frontend
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt
COPY backend/ ./

# docker compose run --rm tests
FROM backend AS tests
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements-dev.txt
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]

FROM backend
COPY --from=frontend /app/dist ./static
USER nobody
EXPOSE 8000
# The host's proxy tells the real address of the visitor and that the page was opened over https.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --forwarded-allow-ips '*'"]
