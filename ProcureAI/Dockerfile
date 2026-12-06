FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
ENV PYTHONPATH=/app
ENV OFFLINE_MODE=true
ENV LLM_PROVIDER=ollama
ENV LLM_BASE_URL=http://ollama:11434
ENV DATABASE_URL=sqlite+aiosqlite:///./storage/procureai.db

EXPOSE 8000 8501

CMD ["uvicorn", "procureai.backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
