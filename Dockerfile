FROM node:22.18-alpine AS frontend
WORKDIR /app
COPY package*.json ./
RUN npm ci --no-audit
COPY src src
COPY public public
COPY index.html tsconfig.json vite.config.ts ./
RUN npm run build
FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 TRACKER_DATA=/data
COPY requirements.txt .
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils ca-certificates && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --uid 10001 tracker && mkdir /data && chown tracker /data
COPY backend backend
COPY --from=frontend /app/dist dist
USER tracker
CMD ["uvicorn","backend.main:app","--host","0.0.0.0","--port","8080"]
