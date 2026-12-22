# Wandbild with the Chromium that draws its pictures. The guide: docs/how-to/docker.md
FROM python:3.13-slim-trixie@sha256:608ead88b4be5e5f73e861b3fc7cc07076c9565a907051140a252e4d7be36534

# tzdata: the plan follows the clock of the house (TZ). libatomic1: Playwright from 1.65 needs it before it can start.
RUN apt-get update && apt-get install -y --no-install-recommends tzdata libatomic1 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
ENV PLAYWRIGHT_BROWSERS_PATH=/browsers PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/*
COPY . .

# The code belongs to root and is only read; Wandbild writes to /data, and Chromium to its temporary home.
RUN chmod -R a+rX,go-w /app /browsers \
    && useradd --uid 1000 --user-group --no-create-home --shell /usr/sbin/nologin wandbild \
    && install -d -o wandbild -g wandbild -m 700 /data
ENV APP_STATE=/data APP_HOST=0.0.0.0 APP_PORT=9100 HOME=/tmp
VOLUME /data
EXPOSE 9100
USER 1000:1000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "import os, urllib.request as u; u.urlopen(f\"http://127.0.0.1:{os.environ['APP_PORT']}/api/v1/state\", timeout=4)"]
CMD ["python", "-m", "wandbild"]
