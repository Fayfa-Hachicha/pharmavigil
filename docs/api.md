# API FastAPI, outil `extract_side_effects` et frontend

Code : `api/main.py`, `mcp_server/tools/extract_side_effects.py`, `classifier/regles.py`, `frontend/`.

## Lancer

```bash
uvicorn api.main:app --reload --port 8000     # docs OpenAPI : http://localhost:8000/docs
cd frontend && npm install && npm run dev     # http://localhost:5173 (relaie /api vers le port 8000)
python -m mcp_server.server --transport streamable-http   # serveur MCP en HTTP : http://127.0.0.1:8001/mcp
```

## Routes

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/api/health` | état du service et de ce qui est chargé |
| GET | `/api/drugs` | les 64 molécules du corpus (listes déroulantes) |
| POST | `/api/chat` | `{question}` → réponse citée de l'agent (JSON) |
| POST | `/api/chat/stream` | idem en SSE : `event: etape` à chaque nœud du graphe, puis `event: reponse` (ou `erreur`) |
| GET | `/api/side-effects?drug=…&tri=gravite\|frequence` | effets indésirables structurés |
| GET | `/api/interactions` | 501 tant que `check_interaction` n'existe pas |
| GET | `/api/benchmarks`, `/api/benchmarks/{nom}` | résultats versionnés de `eval/results/` |

Le chat demande une clé de LLM dans `.env` (voir `docs/agent.md`) ; les autres routes n'utilisent ni LLM ni
modèle d'embeddings. Le retriever et les payloads sont partagés avec le serveur MCP (`mcp_server.server.etat`).
Le flux SSE envoie les étapes du graphe, pas encore les tokens de la réponse (le client LLM ne streame pas).

## `extract_side_effects`

Entrée : `drug` (substance ou nom commercial), `source`, `doc_type`, `tri`. Sortie (`ResultatEffets`) : le
document lu, la méthode, et pour chaque effet : `effet`, `frequence`, `classe_organe`, `gravite`,
`gravite_methode`, et le passage source (`chunk_id`, `reference`, `url`, `page`).

1. **Document** : toute la rubrique « effets indésirables » d'un seul document de la molécule (pas de recherche
   par similarité). Préférence : substance seule, puis RCP ANSM > notice > RCP EMA, puis texte le plus long.
2. **Extraction** :
   - `tableaux_html` : pour un RCP ANSM, lecture des tableaux de la page brute en cache
     (`data/raw/ansm_html/<CIS>.html`). Le texte indexé a perdu les colonnes des tableaux, donc la fréquence ;
     le HTML la garde. Trois dispositions gérées : une colonne par fréquence, une ligne par fréquence, et
     « effet | fréquence par indication » (on garde la plus haute).
   - `texte` : sinon (ou si les tableaux donnent moins de 5 effets), lecture ligne à ligne du texte des passages
     (« Fréquent : … », classes d'organes, puces des notices). Heuristique : dans un tableau linéarisé la
     fréquence est « non précisée » plutôt que devinée.
3. **Gravité** : règles de mots-clés (`classifier/regles.py`), baseline du futur classifieur fine-tuné.

### Mesures sur le corpus (mode section, novembre 2026)

| | |
|---|---|
| Molécules avec au moins 10 effets extraits | 64 / 64 |
| Méthode | 36 par tableaux HTML, 28 par texte |
| Effets extraits | 3 902 |
| Fréquence « non précisée » | 329 (8 %), uniquement en méthode texte |
| Gravité « non classé » par les règles | 1 788 (46 %) : c'est ce que le classifieur doit améliorer |

### Limites connues

- La méthode `texte` est approximative sur les notices EMA (PDF) : libellés parfois tronqués ou trop longs,
  fréquence parfois héritée du mauvais en-tête. Pas encore évaluée contre une vérité terrain (SIDER est prévu).
- Sans `data/raw/ansm_html/`, tout passe par la méthode `texte` (moins précise).
- Un seul document par molécule : deux spécialités d'une même substance peuvent lister des effets différents.
- La gravité est une estimation, pas une information de la notice : l'interface le dit.

## Tests

`pytest tests/test_extract_side_effects.py tests/test_mcp_server.py tests/test_api.py` (faux graphe, payloads
factices : ni index, ni modèle, ni LLM).

## Docker Compose

```bash
docker compose up --build        # Qdrant + API (http://localhost:8000) + interface (http://localhost:8080)
```

L'API monte `./data` en lecture seule et lit la clé du LLM dans `.env` (facultatif : sans clé, seul le chat
échoue). L'image utilise torch CPU. État : fichiers écrits et `docker compose config` valide, mais les images
n'ont pas encore été construites ni lancées.

## Latence et coût (`eval/run_latency.py`)

```bash
python -m eval.run_latency --configs bm25 hybride --n 10 --prix-entree <$/M> --prix-sortie <$/M>
```

Mesure, par question et par configuration de retriever : durée totale et par nœud du graphe, appels au LLM,
tokens (champ `usage` de l'API), coût estimé, abstention ; puis moyennes, p50 et p95. Résultat dans
`eval/results/latency_<date>_<commit>.json`, au format lu par la page Benchmarks. Demande une clé de LLM ;
pas encore exécuté sur le vrai LLM.

## Jeu d'annotation de gravité (`classifier/dataset.py`)

`python -m classifier.dataset` écrit `classifier/data/effets_a_annoter.csv` : 1 500 libellés d'effets distincts
(sur 1 838 extraits), 500 par annotateur, avec la pré-annotation des règles (975 « non classé », 248 « modéré »,
208 « grave », 69 « bénin »). Remplir la colonne `gravite` : grave / modéré / bénin, ou « écarter » si la ligne
n'est pas un effet (l'extraction est heuristique : environ une ligne sur dix est un fragment).

## Agent branché sur le serveur MCP (`agent/mcp_client.py`)

```bash
python -m agent.graph "Posologie du paracétamol chez l'adulte ?" --retriever mcp      # lance le serveur en stdio
python -m agent.graph "…" --retriever mcp --mcp-url http://127.0.0.1:8001/mcp         # serveur HTTP déjà lancé
PHARMAVIGIL_AGENT_RETRIEVER=mcp uvicorn api.main:app                                  # idem pour l'API
```

`RetrieverMCP` respecte le protocole `Retriever` : le graphe ne change pas, il reçoit ce retriever à la place
du retriever direct. L'outil `search_leaflets` est chargé avec `langchain-mcp-adapters` sur une session MCP
gardée ouverte (fil d'arrière-plan), et les filtres de l'agent sont traduits en paramètres de l'outil
(molécule → `drug`, numéros de rubrique → `section`). Vérifié de bout en bout avec le vrai LLM et le serveur
en stdio (retriever BM25). Différence connue : l'outil place toujours les spécialités à une seule substance
devant les associations, y compris pour les questions d'interaction.
