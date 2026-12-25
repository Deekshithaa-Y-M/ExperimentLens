FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    EXPERIMENTLENS_ALLOWED_HOSTS="localhost,127.0.0.1" \
    EXPERIMENTLENS_DB_PATH="/tmp/experimentlens.db"

RUN addgroup --system experimentlens && adduser --system --ingroup experimentlens experimentlens

WORKDIR /app
COPY backend/pyproject.toml backend/README.md /app/backend/
COPY backend/constraints.txt /app/backend/constraints.txt
COPY backend/src /app/backend/src
RUN pip install --no-cache-dir --upgrade pip setuptools && \
    pip install --no-cache-dir --constraint /app/backend/constraints.txt -e "/app/backend[api]"

USER experimentlens
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).read()" || exit 1

CMD ["python", "-m", "uvicorn", "experimentlens.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--timeout-graceful-shutdown", "30", "--timeout-keep-alive", "5"]
