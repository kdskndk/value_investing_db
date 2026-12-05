FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # yfinance keeps a small timezone cache under $HOME; keep it writable
    # whatever user the container runs as.
    HOME=/tmp

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY metrics.py data.py universe.py screen.py upload.py ./
COPY tests ./tests

# Downloads are cached in /app/cache; CSV and ticker files go to /app/results.
# Mount both as volumes to keep them between runs (see docker-compose.yml).
RUN mkdir -p /app/cache /app/results && chmod 777 /app/cache /app/results
VOLUME ["/app/cache", "/app/results"]

ENTRYPOINT ["python", "screen.py"]
CMD ["--help"]
