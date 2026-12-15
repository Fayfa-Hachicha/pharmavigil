# Image de l'API PharmaVigil (FastAPI + agent + outils). torch en version CPU : l'image reste raisonnable et
# tourne partout ; les embeddings des passages sont précalculés (data/index), seul l'encodage des requêtes
# se fait ici.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HF_HOME=/cache/huggingface
WORKDIR /app

# torch dans sa propre couche, avant requirements.txt : ajouter une dépendance ne retélécharge pas torch
# (sur une connexion lente, une reconstruction complète a pris 50 minutes le 17/11/2026).
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt .
# Cache pip monté pendant la construction seulement (rien dans l'image) : les autres paquets ne sont pas
# retéléchargés non plus quand requirements.txt change.
RUN --mount=type=cache,target=/root/.cache/pip env -u PIP_NO_CACHE_DIR pip install -r requirements.txt

COPY agent/ agent/
COPY api/ api/
COPY classifier/ classifier/
COPY eval/ eval/
COPY ingestion/ ingestion/
COPY interactions/ interactions/
COPY mcp_server/ mcp_server/
COPY rag/ rag/
COPY pyproject.toml .

EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
