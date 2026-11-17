# Expériences : modèle d'embeddings et taille des passages

Code : `eval/run_embeddings.py`. Résultats : `eval/results/embeddings_20261117-0210_6062919.json` (détail par
question et par type) et `.csv`, affichés dans la page Benchmarks (`/benchmarks?resultat=embeddings_…`).

```bash
python -m eval.run_embeddings                                    # 2 modèles × 3 tailles (~35 min sur RTX 2050)
python -m eval.run_embeddings --modeles bge-m3 --modes section   # une combinaison
```

## Protocole

- **Questions** : les 100 questions répondables du jeu gold (50 « infos générales », 50 « effets
  indésirables », encore au statut brouillon), sans filtre de métadonnées, 10 passages par question.
- **Modèles** : `BAAI/bge-m3` (1024 dimensions, 1024 tokens, sans préfixe) et
  `intfloat/multilingual-e5-base` (768 dimensions, 512 tokens, préfixes `query: ` / `passage: `). fp16 sur GPU,
  vecteurs normalisés, même texte encodé (`texte_pour_embedding` : en-tête médicament · document · rubrique +
  texte).
- **Tailles** : `section` (une rubrique = un passage, 13 589 passages, 453 tokens en moyenne), `512`
  (21 285 passages, 305 tokens), `1024` (8 676 passages, 698 tokens ; un passage peut regrouper plusieurs
  rubriques).
- **Retrievers** : BM25 seul, dense seul, hybride (RRF dense + BM25, k = 60, poids égaux).
- **Pertinence** : bonne molécule et bonne rubrique, comme le benchmark de récupération. En mode `1024`, un
  passage est pertinent si l'une de ses rubriques est attendue.
- Tout se calcule en mémoire (pas de Qdrant) ; les vecteurs sont mis en cache dans
  `data/index/experiences/`.

## Résultats (100 questions)

| Passages | Retriever | hit@5 | recall@5 | MRR | nDCG@10 | tokens pour 5 passages |
|---|---|---|---|---|---|---|
| section | BM25 | 0,71 | 0,45 | 0,60 | 0,44 | 3 151 |
| section | bge-m3 dense | 0,87 | 0,60 | **0,79** | 0,57 | 3 439 |
| section | bge-m3 hybride | 0,87 | 0,57 | 0,77 | 0,55 | 3 286 |
| section | e5-base dense | 0,87 | 0,55 | 0,72 | 0,53 | 2 918 |
| section | e5-base hybride | 0,86 | 0,55 | 0,73 | 0,52 | 3 024 |
| 512 | BM25 | 0,74 | 0,47 | 0,61 | 0,44 | 1 723 |
| 512 | bge-m3 dense | **0,89** | **0,61** | 0,76 | **0,59** | 1 909 |
| 512 | bge-m3 hybride | 0,85 | 0,60 | 0,73 | 0,56 | 1 836 |
| 512 | e5-base dense | 0,88 | **0,61** | 0,77 | 0,57 | 1 765 |
| 512 | e5-base hybride | 0,87 | 0,59 | 0,72 | 0,55 | 1 776 |
| 1024 | BM25 | 0,71 | 0,47 | 0,61 | 0,44 | 3 707 |
| 1024 | bge-m3 dense | 0,86 | 0,60 | 0,78 | 0,57 | 3 933 |
| 1024 | bge-m3 hybride | **0,89** | 0,57 | 0,78 | 0,54 | 3 822 |
| 1024 | e5-base dense | 0,87 | 0,57 | 0,75 | 0,54 | 3 513 |
| 1024 | e5-base hybride | 0,88 | 0,56 | 0,76 | 0,54 | 3 621 |

MRR par type de question (le détail complet est dans le JSON, clé `par_type`) :

| Passages | Retriever | infos générales | effets indésirables |
|---|---|---|---|
| section | BM25 | 0,77 | 0,43 |
| section | bge-m3 dense | 0,79 | **0,78** |
| section | bge-m3 hybride | 0,87 | 0,66 |
| 512 | bge-m3 dense | 0,78 | 0,74 |
| 512 | bge-m3 hybride | 0,80 | 0,67 |
| 1024 | bge-m3 dense | 0,76 | **0,79** |
| 1024 | bge-m3 hybride | 0,88 | 0,67 |
| 1024 | e5-base hybride | **0,91** | 0,62 |

Coût de l'index (RTX 2050, 4 Go, fp16) :

| Modèle | Passages | Encodage | Débit | Taille des vecteurs |
|---|---|---|---|---|
| bge-m3 | 512 (21 285) | 636 s | 33 passages/s | 83 Mo |
| bge-m3 | 1024 (8 676) | 647 s | 13 passages/s | 34 Mo |
| e5-base | section (13 589) | 131 s | 104 passages/s | 40 Mo |
| e5-base | 512 (21 285) | 204 s | 105 passages/s | 62 Mo |
| e5-base | 1024 (8 676) | 117 s | 74 passages/s | 25 Mo |

(bge-m3 en mode section : 405 s pour les 8 439 passages qui n'étaient pas à jour dans le cache, soit
21 passages/s.) Une requête s'encode en 20 à 40 ms sur GPU avec les deux modèles.

## Lecture

- **Le dense bat nettement le BM25 seul** : hit@5 de 0,86 à 0,89 contre 0,71 à 0,74, quelle que soit la
  taille.
- **L'hybride à poids égaux n'aide que sur les infos générales.** Sur ces questions il gagne 0,02 à 0,15 de
  MRR sur le dense. Sur les effets indésirables il en perd 0,07 à 0,13 : le BM25 y est faible (MRR 0,43 en
  mode section, contre 0,77 sur les infos générales) et tire la fusion vers le bas. Sur les 100 questions,
  le dense seul de bge-m3 fait donc jeu égal ou mieux que son hybride (MRR 0,79 / 0,76 / 0,78 contre
  0,77 / 0,73 / 0,78). Pistes : donner moins de poids au BM25 pour ce
  type de question (`RetrieverHybride(poids_bm25=…)`), ou filtrer sur la rubrique, ce que fait l'agent
  quand le router la reconnaît.
- **bge-m3 et e5-base sont proches.** bge-m3 est devant en mode section (MRR 0,79 contre 0,72 en dense) ;
  en 512 et 1024 l'écart est de 0,01 à 0,03, du même ordre que le bruit. e5-base encode 3 à 5 fois plus
  vite et ses vecteurs prennent 25 % de place en moins, mais il tronque à 512 tokens : en modes section et
  1024, la fin des longs passages n'est pas encodée.
- **La taille des passages change peu le rang, beaucoup le contexte.** En 512, cinq passages font 1 700 à
  1 900 tokens, contre 2 900 à 3 400 en mode section et 3 500 à 3 900 en 1024, pour un hit@5 et un rappel équivalents ou
  légèrement meilleurs. C'est le levier le plus direct sur le coût et la latence de l'agent (nombre de tokens
  d'entrée). Le mode 1024 donne le meilleur MRR hybride sur les infos générales (0,88 à 0,91) avec le
  contexte le plus long.

## Reranker (`rag/reranker.py`)

`python -m eval.run_retrieval --configs hybride hybride+reranker` : un cross-encoder
(`BAAI/bge-reranker-v2-m3`, fp16, 512 tokens par paire) reclasse les 30 premiers candidats de l'hybride.
Résultat `eval/results/retrieval_20261117-0206_050fc91.json`, mode section, bge-m3, 100 questions :

| Configuration | hit@5 | recall@5 | MRR | nDCG@10 | MRR infos générales | MRR effets indésirables | s/question |
|---|---|---|---|---|---|---|---|
| dense | 0,87 | 0,60 | 0,79 | 0,57 | 0,79 | 0,78 | 0,03 |
| hybride | 0,87 | 0,57 | 0,77 | 0,55 | 0,87 | 0,66 | 0,05 |
| **hybride + reranker** | **0,91** | **0,68** | **0,85** | **0,65** | **0,88** | **0,82** | 1,24 |

Le reranker corrige la faiblesse de l'hybride sur les effets indésirables (MRR 0,66 → 0,82) sans rien perdre
sur les infos générales, et dépasse le dense seul partout. Son prix est la latence : 1,2 s par question sur
GPU (RTX 2050) pour 30 paires, contre 0,05 s ; sur CPU (image Docker actuelle) ce sera nettement plus lent,
à mesurer avant de l'activer par défaut. Activation : `creer_retriever("hybride+reranker")`, ou
`PHARMAVIGIL_RETRIEVER=hybride+reranker` pour le serveur MCP.

## Décision proposée

Garder `bge-m3` : il est déjà indexé, au moins aussi bon partout, et lit les passages entiers. Garder le mode
`section` pour l'instant et ajouter le reranker là où un GPU est disponible ; le mode `512` est le candidat à essayer dans le benchmark de génération et de
latence, puisqu'il divise le contexte par 1,8 sans perte mesurée à la récupération.

## Limites

- 100 questions : une question pèse 0,01 de hit@5. Les écarts inférieurs à 0,03 ne sont pas significatifs.
- La pertinence (bonne molécule + bonne rubrique) favorise les petits passages sur les métriques comptées en
  passages (rappel, nDCG) : un passage 512 d'une rubrique longue est compté pertinent même si la réponse est
  dans le passage voisin. Pour comparer deux tailles, regarder d'abord hit@5 et MRR.
- Jeu gold en brouillon, sans `gold_chunk_ids` ni réponses de référence.
- Les durées d'encodage viennent du premier lancement (01 h 47) ; le fichier versionné est un second
  lancement, sur les vecteurs en cache, après reconstruction de l'index BM25 du mode section (l'ancien
  fichier `bm25_section.pkl` datait d'avant la dernière ingestion et faussait trois lignes).
- Non mesuré ici : l'effet sur la qualité des réponses (benchmark de génération).
