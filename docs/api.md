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
| GET | `/api/interactions?drug_a=…&drug_b=…` | niveau d'interaction (thésaurus ANSM) et passages des notices : voir [`check_interaction.md`](check_interaction.md) |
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
échoue). L'image utilise torch CPU (2,9 Go). Vérifié le 17/11/2026 avec Docker 29 : les trois services
démarrent, `/api/health`, `/api/benchmarks` et `/api/side-effects?drug=amoxicilline` (39 effets, lus dans
`./data`) répondent à travers nginx sur le port 8080. Le chat n'a pas été essayé dans le conteneur (pas de
`.env` sur la machine de test).

## Latence et coût (`eval/run_latency.py`)

```bash
python -m eval.run_latency --configs bm25 hybride --n 10 --prix-entree <$/M> --prix-sortie <$/M>
```

Mesure, par question et par configuration de retriever : durée totale et par nœud du graphe, appels au LLM,
tokens (champ `usage` de l'API), coût estimé, abstention ; puis moyennes, p50 et p95. Résultat dans
`eval/results/latency_<date>_<commit>.json`, au format lu par la page Benchmarks (chiffres clés par
configuration + temps par nœud). Configurations : `bm25`, `dense`, `hybride`, `hybride+reranker`.

### Résultats (17/11/2026)

`eval/results/latency_20261117-0516_0ffbc3a.json` : 8 questions (4 infos générales, 4 effets indésirables),
passages de 512 tokens, Groq `openai/gpt-oss-20b` (offre gratuite, 3 clés en rotation, 10 s de pause entre
deux questions), retrievers sur GPU (RTX 2050).

| Retriever | p50 | p95 | moyenne | appels LLM | tokens entrée / sortie | recherche | erreurs LLM | abstentions |
|---|---|---|---|---|---|---|---|---|
| BM25 | 16,4 s | 62,8 s | 28,4 s | 5,0 | 11 059 / 3 744 | 0,10 s | 0 / 8 | 4 / 8 |
| hybride | 28,4 s | 63,6 s | 29,4 s | 5,1 | 11 965 / 4 029 | 0,19 s | 1 / 8 | 1 / 8 |
| hybride + reranker | 23,8 s | 56,4 s | 27,4 s | 4,8 | 12 167 / 3 454 | 5,30 s | 1 / 8 | 2 / 8 |

- **Le LLM fait presque toute la latence** : `grade_evidence`, `generate` et `verify_citations` prennent 3 à
  12 s chacun en moyenne, la recherche 0,1 à 0,2 s. Une question demande 4 à 7 appels (une correction des
  citations ajoute un `generate` et un `verify_citations`) et environ 15 000 tokens.
- **Le reranker coûte 5 s par question dans l'agent**, pas 1,2 s : `retrieve` lance une recherche par type
  de document, chacune reclasse 30 candidats, et le GPU de 4 Go est partagé avec bge-m3. Sur 8 questions, cela
  ne se voit pas dans la latence totale, dominée par le LLM.
- **Le choix du retriever change peu le nombre de tokens** (les passages font la même taille), mais il change
  les abstentions : 4 sur 8 en BM25 (3 « citations invalides », 1 « preuves insuffisantes »), 1 avec
  l'hybride (l'erreur du fournisseur) et 2 avec le reranker (l'erreur et 1 « citations invalides »). Sur 8 questions, c'est une indication, pas une mesure.
- **Coût** : non chiffré (offre gratuite, prix laissés à 0). Avec un tarif `p_e` / `p_s` en dollars par
  million de tokens, une question coûte environ `(12 000 × p_e + 3 700 × p_s) / 10^6` ; `--prix-entree` et
  `--prix-sortie` le calculent.

Avec `openai/gpt-oss-120b` et le BM25 (même protocole, fichier non versionné car les deux autres
configurations ont épuisé le quota journalier) : p50 17,0 s, p95 53,8 s, 4,9 appels, 11 783 / 4 120 tokens,
1 abstention sur 8, aucune erreur.

### Ce que le quota de Groq impose

Les trois modèles disponibles sur le compte ont la même limite de 8 000 tokens par minute et par clé. Avec
les passages « section » (3 400 tokens pour cinq passages), une seule requête dépasse cette limite : 17
questions sur 24 finissaient en HTTP 413. Les passages de 512 tokens (1 900 tokens pour cinq) passent ; c'est
pourquoi ce benchmark utilise `--mode 512`. Les latences incluent les attentes après une erreur 429 : elles
mesurent le système **sous ce quota**, pas la vitesse du modèle. Pour une mesure sans cet effet, il faut une
clé payante ou un LLM local (ci-dessous). 8 questions par configuration : le p95 est en pratique le maximum.

### LLM local (Ollama)

```bash
ollama pull qwen2.5:3b
ollama create pharmavigil-qwen2.5-3b -f eval/Modelfile.qwen2.5-3b     # contexte 8 192 (défaut Ollama : 4 096)
python -m eval.run_latency --llm ollama --mode 512 --n 8 --configs bm25
```

`eval/llm_local.py` (`LLMOllama`) réutilise `agent.llm.LLMCompatibleOpenAI` (mêmes prompts, schémas et
contrôles) avec le serveur Ollama comme API : pas de clé, délai de 600 s. Variables : `OLLAMA_BASE_URL`
(défaut `http://localhost:11434/v1`), `OLLAMA_MODELE` (défaut `pharmavigil-qwen2.5-3b`).

Résultat du 17/11/2026 (`eval/results/latency_20261117-1730_113a18b.json`, même protocole, BM25,
`qwen2.5:3b` 4 bits, 100 % sur le GPU de 4 Go) :

| LLM | p50 | p95 | appels LLM | tokens entrée / sortie | réponses citées |
|---|---|---|---|---|---|
| `gpt-oss-120b` (Groq) | 17,0 s | 53,8 s | 4,9 | 11 783 / 4 120 | 7 / 8 |
| `gpt-oss-20b` (Groq) | 16,4 s | 62,8 s | 5,0 | 11 059 / 3 744 | 4 / 8 |
| `qwen2.5:3b` (local) | 6,6 s | 17,0 s | 4,6 | 9 755 / 384 | 0 / 8 |

Deux fois plus rapide (pas de quota, réponses courtes), mais 8 abstentions sur 8 : le modèle n'écrit pas les
marqueurs `[n]` malgré les retours du vérificateur (7 « citations invalides ») et le routeur classe une
question sur le surdosage hors sujet. Le contrôle structurel des citations a empêché d'afficher une réponse
fausse (« 6 comprimés » de Doliprane 1000 mg par jour). Routage et tri des preuves fonctionnent (1 à 2 s).
L'hybride n'a pas été mesuré : bge-m3 et le LLM ne tiennent pas ensemble dans 4 Go.

## Classifieur de gravité

Jeu d'annotation, pré-annotation par LLM, entraînement et métriques : voir [`classifier.md`](classifier.md).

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
