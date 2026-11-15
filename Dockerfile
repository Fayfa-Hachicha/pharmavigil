# Image de l'API PharmaVigil (FastAPI + agent + outils). torch en version CPU : l'image reste raisonnable et
# tourne partout ; les embeddings des passages sont précalculés (data/index), seul l'encodage des requêtes
# se fait ici.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HF_HOME=/cache/huggingface
WORKDIR /app

COPY requirements.txt .
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements.txt

COPY agent/ agent/
COPY api/ api/
COPY classifier/ classifier/
COPY eval/ eval/
COPY ingestion/ ingestion/
COPY mcp_server/ mcp_server/
COPY rag/ rag/
COPY pyproject.toml .

EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
