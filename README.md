# PharmaVigil

Assistant de pharmacovigilance qui répond aux questions sur les médicaments (posologie, contre-indications, effets indésirables, interactions) uniquement à partir des notices officielles publiques (ANSM, EMA, DPM Tunisie), avec citations des passages sources.

> Projet pédagogique : ce n'est pas un dispositif médical et il ne remplace pas l'avis d'un professionnel de santé.

## Démarrage rapide (Docker)

```bash
cp .env.example .env              # puis y mettre la clé du LLM ; sans clé, tout marche sauf le chat
docker compose up --build         # interface : http://localhost:8080 ; API : http://localhost:8000/docs
```

Les notices ne sont pas versionnées : le dossier `data/` doit être rempli avant ([`data/README.md`](data/README.md)).

## Installation pour le développement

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

## Lancer l'application

```bash
docker compose up -d qdrant                    # optionnel : seulement pour la recherche dense via Qdrant
uvicorn api.main:app --port 8000               # API (docs : http://localhost:8000/docs)
cd frontend && npm install && npm run dev      # interface : http://localhost:5173
python -m mcp_server.server                    # serveur MCP (stdio) pour Claude Desktop / MCP Inspector
```

## Benchmarks

```bash
python -m eval.run_retrieval                   # récupération : hit@k, recall@k, MRR, nDCG
python -m eval.run_generation --n 16           # génération : RAG naïf contre agent, LLM-juge ; reprend après un arrêt
python -m eval.run_latency --n 10              # latence et coût de l'agent
```

Les résultats vont dans `eval/results/` (JSON et CSV, avec la date et le commit) et s'affichent sur la page Benchmarks.
Les deux derniers appellent le LLM et consomment son quota.

## Documentation

Rapport : sections dans [`report/`](report/), assemblées en PDF par `./report/construire_pdf.sh` (pandoc et Chrome).

Détails : [`docs/api.md`](docs/api.md) (API, effets indésirables, frontend), [`docs/mcp.md`](docs/mcp.md),
[`docs/agent.md`](docs/agent.md), [`docs/demo_anas.md`](docs/demo_anas.md) (démo : effets indésirables, MCP, benchmarks). Tests et lint : `pytest` et `ruff check .`.
