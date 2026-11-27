# --- build the CPIC database (pinned PharmCAT commit) ---
FROM python:3.12-slim AS data
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY scripts/fetch_data.sh scripts/build_db.py scripts/
RUN ./scripts/fetch_data.sh && python scripts/build_db.py

# --- app ---
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=data /app/data/pgx.db data/pgx.db

ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
