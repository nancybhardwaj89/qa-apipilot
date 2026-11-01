# Backend: FastAPI + LangGraph agent, with Node and Newman for test runs
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends nodejs npm \
 && npm install -g newman@6 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api ./api
COPY graph ./graph
COPY dashboard ./dashboard
COPY integrations ./integrations
COPY tools ./tools

# Everything the app writes (database, rules, backups) lives in /app/data, which is a persistent volume
WORKDIR /app/data
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--app-dir", "/app", "--host", "0.0.0.0", "--port", "8000"]
