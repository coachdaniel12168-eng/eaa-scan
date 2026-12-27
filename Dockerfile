FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Python dependencies first (Docker layer cache), then Chromium + its system libs
# so Playwright can render JavaScript pages on the server.
COPY requirements.txt .
RUN pip install -r requirements.txt && playwright install --with-deps chromium

COPY . .

ENV PORT=8000
EXPOSE 8000

# Render injects $PORT; 8000 is the local default.
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
