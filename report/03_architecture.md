# 3. Architecture globale et choix techniques

*Section rédigée par Anas. Brouillon du 17/11/2026 : les chiffres renvoient aux résultats versionnés dans
`eval/results/` et aux documents de `docs/`.*

## 3.1 Vue d'ensemble

PharmaVigil répond à une question sur un médicament à partir des seules notices officielles (RCP et notices
de l'ANSM, informations produit de l'EMA), en citant les passages utilisés et en s'abstenant quand le corpus
ne contient pas la réponse. L'application est découpée en cinq couches, chacune remplaçable sans toucher aux
autres :

```
┌──────────────────────── Interface React (Vite, Tailwind) ─────────────────────────┐
│   Chat + citations   │   Interactions   │   Effets indésirables   │   Benchmarks   │
└──────────────────────────────────┬─────────────────────────────────────────────────┘
                                   │ REST + SSE (/api/…)
                          ┌────────▼────────┐
                          │   API FastAPI   │
                          └───┬─────────┬───┘
            question          │         │  effets indésirables, benchmarks (sans LLM)
                  ┌───────────▼───┐     │
                  │ Agent LangGraph│     │
                  │ router → retrieve → grade_evidence → generate → verify_citations
                  │            ↘ abstain (hors sujet, preuves faibles, citations invalides)
                  └───┬───────────┘     │
        appel direct  │  ou protocole MCP (stdio / HTTP)
                  ┌───▼─────────────────▼───┐
                  │  Serveur MCP (FastMCP)  │
                  │  search_leaflets        │──► retriever hybride (bge-m3 + BM25, RRF) [+ reranker]
                  │  extract_side_effects   │──► tableaux HTML / texte + gravité (règles ou classifieur)
                  │  check_interaction      │──► thésaurus ANSM + rubriques 4.3 / 4.4 / 4.5
                  └───────────▲─────────────┘
                              │
   Ingestion : pages ANSM / PDF EMA → rubriques → passages + métadonnées → embeddings (Qdrant, cache numpy) + BM25
   Évaluation : jeu gold → runners (récupération, embeddings, latence, classifieur) → eval/results/ → page Benchmarks
```

| Couche | Rôle | Code |
|---|---|---|
| Ingestion | télécharger, découper par rubrique, attacher les métadonnées, indexer | `ingestion/` |
| Recherche | retrievers BM25, dense, hybride (RRF), reranker ; même protocole `Retriever` | `rag/` |
| Agent | graphe d'états : routage, recherche, tri des preuves, rédaction, vérification des citations, abstention | `agent/` |
| Outils MCP | exposer la recherche, l'extraction d'effets et la vérification d'interactions à tout client MCP | `mcp_server/` |
| API et interface | chat en flux, pages spécialisées, tableau de bord des benchmarks | `api/`, `frontend/` |

## 3.2 Trajet d'une question

1. L'interface envoie la question à `POST /api/chat/stream`. L'API ouvre un flux SSE et émet un événement
   `etape` à chaque nœud du graphe : l'utilisateur voit « Recherche dans les notices », « Vérification des
   citations »… pendant l'attente.
2. `router` classe la question (information générale, interaction, effets indésirables, hors sujet), repère
   les molécules et la rubrique visée ; une demande de diagnostic ou de dosage personnalisé part directement
   vers l'abstention.
3. `retrieve` lance une recherche par molécule et par type de document, filtrée sur la rubrique (posologie =
   RCP 4.2 et notice 3), puis fusionne et déduplique les passages (les génériques ont souvent des rubriques
   identiques mot pour mot).
4. `grade_evidence` garde les passages utiles ; s'ils ne suffisent pas, l'agent s'abstient.
5. `generate` rédige la réponse avec des citations `[n]` ; `verify_citations` vérifie que chaque citation
   existe et soutient la phrase, et renvoie en correction au plus deux fois avant de s'abstenir.
6. L'API renvoie la réponse et la liste des sources (extrait, rubrique, page, lien vers la notice).

Les pages « Effets indésirables » et « Benchmarks » ne passent pas par le LLM : elles appellent directement
la logique de l'outil `extract_side_effects` et lisent les fichiers de résultats.

## 3.3 Choix techniques

| Choix | Raison | Ce qui a été mesuré |
|---|---|---|
| **Un passage = une rubrique**, avec en-tête « médicament · document · rubrique » dans le texte encodé | les notices sont déjà structurées ; la rubrique sert de filtre et de critère de pertinence | avec la bonne molécule et la bonne rubrique en filtres, hit@5 = 1,00 (plafond « oracle ») |
| **bge-m3** pour les embeddings | multilingue (FR/EN), 1024 tokens : lit une rubrique entière | MRR 0,79 en dense contre 0,72 pour multilingual-e5-base (mode section) ; écart faible en 512 et 1024 |
| **Hybride dense + BM25 (RRF)** | le BM25 retrouve les noms exacts, le dense les reformulations | gain sur les infos générales (MRR 0,79 → 0,87), perte sur les effets indésirables (0,78 → 0,66) |
| **Reranker bge-reranker-v2-m3** (optionnel) | départager des rubriques voisines d'un même médicament | MRR 0,77 → 0,85, hit@5 0,87 → 0,91, pour 1,2 s de plus par question sur GPU |
| **Qdrant** + cache numpy | filtres par métadonnées natifs en production ; le cache permet de tout faire tourner sans serveur (tests, CI, benchmarks) | 13 589 passages, 53 Mo de vecteurs |
| **LangGraph** | graphe explicite : chaque nœud se teste seul et l'abstention est une arête, pas un cas particulier dans un prompt | durée par nœud mesurée par le runner de latence |
| **MCP** entre l'agent et les outils | les mêmes outils servent à l'agent, à l'API et à un client externe (Claude Desktop, MCP Inspector) | appel d'outil en 0,1 à 0,4 s une fois le serveur chargé |
| **FastAPI + SSE** | flux d'étapes simple à relayer derrière nginx, documentation OpenAPI automatique | — |
| **API de LLM compatible OpenAI** | changer de fournisseur sans toucher au graphe (Groq, Meta, xAI) | voir la section coûts et latence |

Détails et tableaux complets : `docs/benchmark_retrieval.md`, `docs/experiences_embeddings.md`.

## 3.4 Principes transverses

- **Injection des dépendances** : le graphe reçoit son LLM et son retriever, l'API reçoit son graphe et ses
  passages. Les 337 tests unitaires tournent sans données, sans modèle, sans Qdrant et sans clé de LLM, ce qui
  permet à l'intégration continue de les lancer à chaque Pull Request.
- **Un seul chemin de recherche** : l'agent, l'outil MCP et les benchmarks utilisent le même protocole
  `Retriever` et les mêmes fonctions de filtrage par rubrique ; ce qui est mesuré est ce qui est servi.
- **Résultats versionnés** : chaque benchmark écrit un JSON et un CSV nommés par date et hash de commit, lus
  tels quels par la page Benchmarks.
- **Rien n'est deviné** : fréquence « non précisée » quand la notice ne la donne pas, gravité « non classé »
  quand aucune règle ne s'applique, abstention quand les preuves manquent.

## 3.5 Limites de l'architecture actuelle

- `check_interaction` n'est pas appelé par l'agent : il sert l'outil MCP, la route `/api/interactions` et la
  page Interactions, mais une question d'interaction posée au chat passe par la recherche dans les notices.
- Le flux SSE transmet les étapes du graphe, pas les tokens de la réponse.
- Le serveur MCP et l'API chargent chacun leur copie du retriever s'ils tournent dans deux processus.
- Le reranker n'est pas activé par défaut : son coût sur CPU (image Docker) n'a pas été mesuré.
