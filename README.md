# PharmaVigil

Assistant de pharmacovigilance qui répond aux questions sur les médicaments (posologie, contre-indications, effets indésirables, interactions) uniquement à partir des notices officielles publiques (ANSM, EMA, DPM Tunisie), avec citations des passages sources.

> **Avertissement.** Projet pédagogique : PharmaVigil n'est pas un dispositif médical. Ses réponses sont des
> informations tirées des notices et RCP publics, qui peuvent être incomplètes ou dépassées ; elles ne
> remplacent pas l'avis d'un médecin ou d'un pharmacien. Ne modifiez pas un traitement sans avis médical.

## Installation

Prérequis : Python 3.11, et pour les embeddings une carte NVIDIA compatible CUDA 12.6.

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate    |    Linux / macOS : source .venv/bin/activate

# 1. torch avec CUDA, à installer à part AVANT le reste
pip install torch --index-url https://download.pytorch.org/whl/cu126

# 2. les autres dépendances
pip install -r requirements.txt
```

Vérifier que le GPU est bien vu : `python -c "import torch; print(torch.cuda.is_available())"`.

Les données ne sont pas versionnées : voir [`SOURCES.md`](SOURCES.md) et [`data/README.md`](data/README.md).

## Démarrage rapide avec Docker

Prérequis : Docker (Compose v2) et les données préparées dans `data/` (les données ne sont pas versionnées).

```bash
cp .env.example .env            # puis remplir GROQ_API_KEY (sans clé, tout fonctionne sauf le chat)

# 1. Données (une seule fois, environnement Python ci-dessus) : voir data/README.md
python -m ingestion.ingest_ansm
python -m ingestion.ingest_ema
python -m ingestion.rechunk                    # -> data/processed/chunks_{section,512,1024}.jsonl

# 2. Index : Qdrant d'abord, puis embeddings bge-m3 (GPU conseillé) et BM25
docker compose up -d qdrant
python -m ingestion.build_index --mode section --recreate

# 3. Tout le reste
docker compose up --build                      # API http://localhost:8000 · interface http://localhost:8080
docker compose --profile mcp up --build        # idem + serveur MCP HTTP http://localhost:8001/mcp
```

L'API monte `./data` en lecture seule et télécharge le modèle d'embeddings au premier démarrage (volume
`modeles`) ; elle est prête quand `http://localhost:8000/api/health` répond (jusqu'à 2 minutes sur CPU).
Les variables d'environnement facultatives sont décrites dans [`.env.example`](.env.example).

## Lancer l'application sans Docker

```bash
docker compose up -d qdrant                    # optionnel : seulement pour la recherche dense via Qdrant
uvicorn api.main:app --port 8000               # API (docs : http://localhost:8000/docs)
cd frontend && npm install && npm run dev      # interface : http://localhost:5173
python -m mcp_server.server                    # serveur MCP (stdio) pour Claude Desktop / MCP Inspector
```

Détails : [`docs/api.md`](docs/api.md) (API, effets indésirables, frontend), [`docs/mcp.md`](docs/mcp.md),
[`docs/agent.md`](docs/agent.md), [`docs/demo_anas.md`](docs/demo_anas.md) (démo : effets indésirables, MCP, benchmarks). Tests et lint : `pytest` et `ruff check .`.
