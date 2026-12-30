# Build from the repository root: docker build -f backend/Dockerfile --target api .
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv
RUN useradd --system --uid 10001 --create-home app \
 && mkdir -p /srv/backend/var && chown app /srv/backend/var
COPY ai_engine ./ai_engine

FROM base AS worker
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
 && rm -rf /var/lib/apt/lists/*
COPY backend ./backend
RUN pip install "./ai_engine[vision]" && pip install -e ./backend
USER app
WORKDIR /srv/backend
CMD ["python", "-m", "app.worker"]

# The API does not need OpenCV or any model, which keeps its image small.
FROM base AS api
COPY backend ./backend
RUN pip install ./ai_engine && pip install -e ./backend
USER app
WORKDIR /srv/backend
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s CMD ["python", "-c", \
  "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8000/api/health', headers={'Host': 'localhost'}))"]
# Only nginx can reach this port, so its forwarded client address is trusted.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-server-header"]
