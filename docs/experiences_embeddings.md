# Expériences : modèle d'embeddings et taille des passages

Code : `eval/run_embeddings.py`. Résultats : `eval/results/embeddings_20261120-1042_6df0300.json` (détail par
question et par type) et `.csv`, affichés dans la page Benchmarks (`/benchmarks?resultat=embeddings_…`).

```bash
python -m eval.run_embeddings                                    # 2 modèles × 3 tailles (~35 min sur RTX 2050 sans cache)
python -m eval.run_embeddings --modeles bge-m3 --modes section   # une combinaison
```

> **Correction du 20/11/2026.** La première version de ces résultats (`embeddings_20261117-0210_6062919`,
> toujours dans `eval/results/`) avait été mesurée sur une copie locale des passages antérieure au découpage
> des rubriques 4.5 par entrée du thésaurus (13 589 passages en mode section au lieu de 16 317) et qui
> contenait encore 475 passages vides « [à compléter ultérieurement par le titulaire] ». Les passages ont
> été régénérés (`python -m ingestion.rechunk`), les index reconstruits, et l'expérience relancée. Les
> chiffres ci-dessous sont les nouveaux ; les conclusions ne changent pas, sauf le gain de l'hybride sur
> les infos générales en mode section, qui disparaît presque (voir « Lecture »).

## Protocole

- **Questions** : les 100 questions répondables du jeu gold (50 « infos générales », 50 « effets
  indésirables », encore au statut brouillon), sans filtre de métadonnées, 10 passages par question.
- **Modèles** : `BAAI/bge-m3` (1024 dimensions, 1024 tokens, sans préfixe) et
  `intfloat/multilingual-e5-base` (768 dimensions, 512 tokens, préfixes `query: ` / `passage: `). fp16 sur GPU,
  vecteurs normalisés, même texte encodé (`texte_pour_embedding` : en-tête médicament · document · rubrique +
  texte).
- **Tailles** : `section` (une rubrique = un passage, 16 317 passages), `512` (23 643 passages), `1024`
  (8 728 passages ; un passage peut regrouper plusieurs rubriques).
- **Retrievers** : BM25 seul, dense seul, hybride (RRF dense + BM25, k = 60, poids égaux).
- **Pertinence** : bonne molécule et bonne rubrique, comme le benchmark de récupération. En mode `1024`, un
  passage est pertinent si l'une de ses rubriques est attendue.
- Tout se calcule en mémoire (pas de Qdrant) ; les vecteurs sont mis en cache dans
  `data/index/experiences/`.

## Résultats (100 questions, 20/11/2026)

| Passages | Retriever | hit@5 | recall@5 | MRR | nDCG@10 | tokens pour 5 passages |
|---|---|---|---|---|---|---|
| section | BM25 | 0,68 | 0,42 | 0,56 | 0,40 | 2 888 |
| section | bge-m3 dense | 0,87 | 0,59 | **0,79** | 0,57 | 3 359 |
| section | bge-m3 hybride | 0,85 | 0,56 | 0,72 | 0,53 | 3 122 |
| section | e5-base dense | 0,86 | 0,55 | 0,71 | 0,52 | 2 835 |
| section | e5-base hybride | 0,84 | 0,53 | 0,70 | 0,50 | 2 859 |
| 512 | BM25 | 0,72 | 0,46 | 0,56 | 0,42 | 1 673 |
| 512 | bge-m3 dense | **0,89** | **0,61** | 0,76 | **0,59** | 1 895 |
| 512 | bge-m3 hybride | 0,85 | 0,58 | 0,73 | 0,54 | 1 775 |
| 512 | e5-base dense | 0,86 | 0,60 | 0,76 | 0,56 | 1 754 |
| 512 | e5-base hybride | 0,86 | 0,58 | 0,71 | 0,54 | 1 747 |
| 1024 | BM25 | 0,70 | 0,47 | 0,61 | 0,44 | 3 700 |
| 1024 | bge-m3 dense | 0,86 | 0,60 | 0,78 | 0,57 | 3 934 |
| 1024 | bge-m3 hybride | **0,89** | 0,57 | 0,77 | 0,53 | 3 818 |
| 1024 | e5-base dense | 0,86 | 0,57 | 0,75 | 0,54 | 3 518 |
| 1024 | e5-base hybride | 0,88 | 0,56 | 0,76 | 0,53 | 3 633 |

MRR par type de question (le détail complet est dans le JSON, clé `par_type`) :

| Passages | Retriever | infos générales | effets indésirables |
|---|---|---|---|
| section | BM25 | 0,69 | 0,43 |
| section | bge-m3 dense | 0,80 | **0,78** |
| section | bge-m3 hybride | 0,81 | 0,64 |
| 512 | bge-m3 dense | 0,78 | 0,74 |
| 512 | bge-m3 hybride | 0,78 | 0,67 |
| 1024 | bge-m3 dense | 0,76 | **0,79** |
| 1024 | bge-m3 hybride | 0,87 | 0,67 |
| 1024 | e5-base hybride | **0,90** | 0,61 |

Coût de l'index (RTX 2050, 4 Go, fp16 ; mesures du 17/11/2026, premier encodage complet) :

| Modèle | Passages | Encodage | Débit | Taille des vecteurs |
|---|---|---|---|---|
| bge-m3 | 512 (21 285) | 636 s | 33 passages/s | 83 Mo |
| bge-m3 | 1024 (8 676) | 647 s | 13 passages/s | 34 Mo |
| e5-base | section (13 589) | 131 s | 104 passages/s | 40 Mo |
| e5-base | 512 (21 285) | 204 s | 105 passages/s | 62 Mo |
| e5-base | 1024 (8 676) | 117 s | 74 passages/s | 25 Mo |

Le 20/11, seuls les passages nouveaux ou modifiés ont été encodés (cache par identifiant et empreinte du
texte) : bge-m3 62 passages/s sur 4 101 passages courts du mode section, e5-base 160 à 204 passages/s. Une
requête s'encode en 20 à 40 ms sur GPU avec les deux modèles.

## Lecture

- **Le dense bat nettement le BM25 seul** : hit@5 de 0,86 à 0,89 contre 0,68 à 0,72, quelle que soit la
  taille.
- **L'hybride à poids égaux n'est pas un gain sur l'ensemble.** Sur les infos générales il fait jeu égal ou
  mieux que le dense (de +0,00 en 512 à +0,11 en 1024 ; en mode section +0,01, contre +0,08 sur l'ancienne
  copie du corpus). Sur les effets indésirables il perd 0,07 à 0,14 : le BM25 y est faible (MRR 0,43 en
  mode section) et tire la fusion vers le bas. Sur les 100 questions, le dense seul de bge-m3 fait jeu égal
  ou mieux que son hybride (MRR 0,79 / 0,76 / 0,78 contre 0,72 / 0,73 / 0,77). Pistes : donner moins de
  poids au BM25 pour ce type de question (`RetrieverHybride(poids_bm25=…)`), filtrer sur la rubrique, ce que
  fait l'agent quand le router la reconnaît, ou ajouter le reranker (ci-dessous).
- **bge-m3 et e5-base sont proches.** bge-m3 est devant en mode section (MRR 0,79 contre 0,71 en dense) ;
  en 512 et 1024 l'écart est de 0,00 à 0,03, du même ordre que le bruit. e5-base encode 3 à 5 fois plus
  vite et ses vecteurs prennent 25 % de place en moins, mais il tronque à 512 tokens : en modes section et
  1024, la fin des longs passages n'est pas encodée.
- **La taille des passages change peu le rang, beaucoup le contexte.** En 512, cinq passages font 1 700 à
  1 900 tokens, contre 2 800 à 3 400 en mode section et 3 500 à 3 900 en 1024, pour un hit@5 et un rappel
  équivalents ou légèrement meilleurs. C'est le levier le plus direct sur le coût et la latence de l'agent
  (nombre de tokens d'entrée). Le mode 1024 donne le meilleur MRR hybride sur les infos générales (0,87 à
  0,90) avec le contexte le plus long.

## Reranker (`rag/reranker.py`)

`python -m eval.run_retrieval --configs hybride hybride+reranker` : un cross-encoder
(`BAAI/bge-reranker-v2-m3`, fp16, 512 tokens par paire) reclasse les 30 premiers candidats de l'hybride.
Résultat `eval/results/retrieval_20261120-1040_6df0300.json`, mode section, bge-m3, 100 questions :

| Configuration | hit@5 | recall@5 | MRR | nDCG@10 | MRR infos générales | MRR effets indésirables | s/question |
|---|---|---|---|---|---|---|---|
| BM25 | 0,68 | 0,42 | 0,56 | 0,40 | 0,69 | 0,43 | 0,02 |
| dense | 0,87 | 0,59 | 0,79 | 0,57 | 0,80 | 0,78 | 0,02 |
| hybride | 0,85 | 0,56 | 0,72 | 0,53 | 0,81 | 0,64 | 0,04 |
| **hybride + reranker** | **0,91** | **0,68** | **0,84** | **0,64** | **0,87** | **0,82** | 1,01 |

Le reranker corrige la faiblesse de l'hybride sur les effets indésirables (MRR 0,64 → 0,82), gagne aussi sur
les infos générales (0,81 → 0,87), et dépasse le dense seul partout. Son prix est la latence : 1,0 s par
question sur GPU (RTX 2050) pour 30 paires, contre 0,04 s ; sur CPU (image Docker) 26,6 s par recherche
(mesure du 17/11, rapport section 8), d'où son absence par défaut dans l'image. Activation :
`creer_retriever("hybride+reranker")`, ou `PHARMAVIGIL_RETRIEVER=hybride+reranker` pour le serveur MCP.

## Décision proposée

Garder `bge-m3` : il est déjà indexé, au moins aussi bon partout, et lit les passages entiers. Garder le mode
`section` et ajouter le reranker là où un GPU est disponible ; le mode `512` est retenu pour les mesures de
latence et proposé pour le benchmark de génération, puisqu'il divise le contexte par 1,8 sans perte mesurée
à la récupération.

## Limites

- 100 questions : une question pèse 0,01 de hit@5. Les écarts inférieurs à 0,03 ne sont pas significatifs.
- La pertinence (bonne molécule + bonne rubrique) favorise les petits passages sur les métriques comptées en
  passages (rappel, nDCG) : un passage 512 d'une rubrique longue est compté pertinent même si la réponse est
  dans le passage voisin. Pour comparer deux tailles, regarder d'abord hit@5 et MRR.
- Jeu gold en brouillon, sans `gold_chunk_ids` ni réponses de référence.
- Non mesuré ici : l'effet sur la qualité des réponses (benchmark de génération).
