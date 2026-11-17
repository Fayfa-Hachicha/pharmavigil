# Déploiement, intégration continue et reproductibilité

*Section rédigée par Anas. Brouillon du 17/11/2026.*

## Lancer l'application

Une commande démarre les trois services :

```bash
docker compose up --build     # Qdrant (6333), API (8000), interface (8080)
```

| Service | Image | Rôle |
|---|---|---|
| `qdrant` | `qdrant/qdrant:v1.20.0` | base vectorielle, stockage persistant dans `./qdrant_storage` |
| `api` | `python:3.11-slim` + dépendances, torch CPU (2,9 Go) | FastAPI : chat, effets indésirables, benchmarks |
| `frontend` | construction Node 22, puis `nginx:1.27-alpine` | fichiers statiques ; nginx relaie `/api` vers l'API |

Choix de déploiement :

- **Les données ne sont pas dans l'image.** `./data` (passages, index, pages brutes) est monté en lecture
  seule, comme `./eval/results` (page Benchmarks) et `./classifier/model` (classifieur, s'il existe). Les
  notices ne sont pas redistribuées dans le dépôt : chacun les reconstruit avec les scripts d'ingestion.
- **torch en version CPU** dans l'image : les embeddings des passages sont précalculés, seul l'encodage de la
  question se fait au moment de la requête. L'image reste utilisable sur une machine sans GPU. Le reranker
  n'y est pas activé : sur CPU, il prend 26,6 s par recherche (0,88 s sur la RTX 2050), voir section 8.
- **La clé du LLM vient d'un fichier `.env`** jamais versionné (`.env.example` sert de modèle). Sans clé,
  tout fonctionne sauf le chat.
- **nginx sans tampon sur `/api`** : sinon les événements SSE du chat arrivent d'un seul bloc à la fin.
- Le modèle d'embeddings est téléchargé une fois dans un volume nommé, pas à chaque démarrage.

Vérification du 17/11/2026 (Docker 29) : les trois conteneurs démarrent ; `/api/health`, `/api/benchmarks` et
`/api/side-effects?drug=amoxicilline` (39 effets lus dans `./data`) répondent à travers nginx sur le port
8080. Le chat n'a pas encore été essayé dans le conteneur.

## Développement local

```bash
pip install torch --index-url https://download.pytorch.org/whl/cu126 && pip install -r requirements.txt
docker compose up -d qdrant
uvicorn api.main:app --port 8000          # API
cd frontend && npm install && npm run dev # interface sur le port 5173
python -m mcp_server.server               # serveur MCP en stdio
```

Les retrievers savent travailler sans Qdrant, sur un cache numpy des embeddings : les benchmarks et les tests
ne demandent aucun service.

## Intégration continue

GitHub Actions lance trois tâches à chaque Pull Request et à chaque poussée sur `main` :

| Tâche | Étapes |
|---|---|
| Backend | Python 3.11, torch CPU, `ruff check .`, `pytest` |
| Frontend | Node 22, `npm ci`, `eslint`, vérification des types et construction Vite |
| Docker | validation de `docker-compose.yml` (tous les profils), construction des images de l'API et du frontend, avec cache |

Les tests n'ont besoin ni des données, ni de Qdrant, ni d'une clé de LLM : les dépendances lourdes sont
injectées et remplacées par des faux (LLM, retriever, modèle d'embeddings, classifieur) ; ceux qui demandent
un service réel sont sautés quand il ne répond pas. État : 320 tests passent ; deux tests de cohérence des
fichiers d'ingestion échouent sur les données locales actuelles (passages vides) et sont à corriger côté
ingestion.

## Workflow Git

Branche `main` protégée, travail sur des branches `feat/…`, `eval/…`, fusion par Pull Request relue par un
autre membre, messages au format Conventional Commits. Les résultats de benchmark sont versionnés avec la
date et le hash du commit qui les a produits.

## Reproductibilité

| Élément | Comment il est fixé |
|---|---|
| Passages | identifiants déterministes (hash de la source, du document, de la rubrique et du rang) |
| Embeddings | cache indexé par identifiant et empreinte du texte : un texte modifié est recalculé, pas réutilisé |
| Tirages (jeu d'annotation, découpage du classifieur) | graines fixes |
| Résultats | JSON + CSV avec configuration, date et commit |
| Dépendances | `requirements.txt`, image Qdrant et images de base épinglées |

Un point relevé pendant les expériences : un index BM25 construit avant la dernière ingestion gardait les
mêmes identifiants avec d'anciens textes, et faussait trois lignes d'un benchmark. Le runner reconstruit
maintenant l'index lexical à partir des passages courants, et l'index principal a été reconstruit.

## Limites et suite

- Pas de déploiement public : la démonstration se fait en local avec Docker Compose.
- Le chat dans le conteneur reste à vérifier.
- Pas de surveillance ni de traces (Langfuse ou LangSmith étaient envisagés).
