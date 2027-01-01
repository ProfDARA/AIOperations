FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
# Runtime runbook Markdown files are part of the offline retrieval index.
COPY docs/runbooks ./docs/runbooks
COPY docs/benchmark-v04.json ./docs/benchmark-v04.json
COPY docs/benchmark-v06.json ./docs/benchmark-v06.json
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
