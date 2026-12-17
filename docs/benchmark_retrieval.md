# Benchmark de récupération

Code : `eval/run_retrieval.py` (runner), `eval/metriques.py` (métriques), jeu gold `eval/gold/questions.jsonl`.
Résultats versionnés : `eval/results/retrieval_<date>_<commit>.json` (détail par question) et `.csv`.

```bash
python -m eval.run_retrieval                     # 5 configurations, ~1 min sur CPU
python -m eval.run_retrieval --configs hybride hybride+reranker   # reranker : lent sans GPU
python -m eval.run_retrieval --configs bm25 hybride
```

## Jeu gold (100 questions répondables)

Format du plan : `{id, question, type, drug, gold_chunk_ids, reference_answer, answerable}`, plus
`rubrique`, `lang`, `auteur`, `statut` (brouillon → validée) et `valide_par` (double annotation : chaque
membre valide 25 questions d'un autre).

| | Infos générales (IG, Yosra) | Effets indésirables (EI, Anas) |
|---|---|---|
| Questions | 50 | 50 |
| Validées par un autre membre | 0 | 25 (EI-001 à EI-025, par Yosra) |
| En anglais | 2 | 5 |
| Rubriques | posologie 14, contre-indications 7, grossesse/allaitement 7, mises en garde 7, surdosage 5, conduite 5, indications 2, conservation 2, composition 1 | effets indésirables |

- Les questions citent des noms commerciaux (Doliprane, Xarelto, Glucophage…) ou des DCI ; 57 molécules sur 64
  sont couvertes.
- **Pertinence** : un passage est pertinent s'il concerne la molécule de la question et appartient à la
  rubrique attendue (posologie = RCP 4.2 ou notice 3…). Les génériques ont souvent la même rubrique mot pour
  mot : toute rubrique « posologie » d'un paracétamol répond à « posologie du paracétamol ». Une question
  peut aussi lister des `gold_chunk_ids` précis, qui priment alors (aucune ne le fait pour l'instant).

## Métriques (k = 10 passages)

hit@5, recall@5/@10 (plafonné : pertinents trouvés / min(k, R), car R — le nombre de passages pertinents —
dépasse souvent k), precision@5, MRR, nDCG@10, et `filtre_molecule@5` = part des 5 premiers passages qui
concernent la bonne molécule (« précision des filtres »). Détails : `eval/metriques.py`.

## Résultats (20/11/2026, commit 6df0300)

100 questions, corpus `section` (16 317 passages), bge-m3, RRF k = 60, reranker `bge-reranker-v2-m3` sur 30
candidats. Fichier : `eval/results/retrieval_20261120-1040_6df0300.json`.

| Configuration | hit@5 | recall@5 | recall@10 | MRR | nDCG@10 | bonne molécule@5 | s/question |
|---|---|---|---|---|---|---|---|
| BM25 | 0,68 | 0,42 | 0,39 | 0,56 | 0,40 | 0,85 | 0,02 |
| dense (bge-m3) | 0,87 | 0,59 | 0,53 | 0,79 | 0,57 | 0,92 | 0,02 |
| hybride (RRF) | 0,85 | 0,56 | 0,50 | 0,72 | 0,53 | 0,95 | 0,04 |
| **hybride + reranker** | **0,91** | **0,68** | **0,60** | **0,84** | **0,64** | **0,95** | 1,01 |
| hybride + filtre molécule | 0,86 | 0,57 | 0,52 | 0,73 | 0,54 | 1,00 | 0,05 |
| hybride + molécule + rubrique (oracle) | 1,00 | 1,00 | 1,00 | 1,00 | 1,00 | 0,98* | 0,10 |

\* < 1 seulement parce que certaines rubriques ont moins de 5 passages (precision@5 compte les places vides).

Par type de question :

| Configuration | hit@5 IG | MRR IG | hit@5 EI | MRR EI |
|---|---|---|---|---|
| BM25 | 0,78 | 0,69 | 0,58 | 0,43 |
| dense | 0,92 | 0,80 | 0,82 | 0,78 |
| hybride | 0,92 | 0,81 | 0,78 | 0,64 |
| hybride + reranker | 0,96 | 0,87 | 0,86 | 0,82 |

Le premier benchmark (13/11, `retrieval_20261113-1633_bb9ba10`) portait sur les seules 50 questions IG et sur un
corpus antérieur au découpage des interactions : ses chiffres ne sont pas comparables à ceux-ci.

## Analyse

- **Le reranker donne le meilleur classement sans filtre** : MRR 0,84 contre 0,79 (dense) et 0,72 (hybride). Son
  prix est le temps de calcul : 1 s par question sur GPU.
- **L'hybride à poids égaux ne dépasse pas le dense.** Il fait jeu égal sur les infos générales (MRR 0,81 contre
  0,80) et recule sur les effets indésirables (0,64 contre 0,78), où le BM25 est faible (0,43).
- **Questions en anglais (7)** : le BM25 n'en réussit aucune au top 5 (corpus en français) ; le dense,
  multilingue, en réussit 6, l'hybride 5.
- **Le filtre molécule** change peu le rang (les questions nomment déjà le médicament) mais garantit des
  passages sur la bonne molécule.
- **Le filtre de rubrique est le levier décisif**, mais ce chiffre est un **plafond** : la rubrique est donnée
  par le jeu gold (« oracle ») et le critère de pertinence est justement la rubrique. Le vrai score de l'agent
  dépend de la justesse du router, à mesurer.

Échecs au top 5 : l'hybride en a 15 (4 IG, 11 EI), l'hybride + reranker 9 (IG-024, IG-041, EI-005, EI-006, EI-020,
EI-029, EI-040, EI-044, EI-050). Parmi ces 9, 6 demandent si un médicament provoque un effet précis (EI-005 : « La
metformine peut-elle provoquer une acidose lactique ? »). Hypothèse à vérifier dans les passages : la réponse
figure aussi en 4.4 « Mises en garde », que le critère compte comme non pertinente. Les `termes_preuve` ajoutés aux
questions EI permettront une mesure plus juste.

## Limites et suite

- 75 questions sur 100 sont encore en **brouillon** ; les 50 IG sont à relire par Yosra, puis 25 à valider par un
  autre membre. Leurs `reference_answer` sont des propositions de l'assistant IA Claude, à relire avec
  [`relecture_IG.md`](../eval/gold/relecture_IG.md) ; celles des 50 EI restent à remplir.
- Les 50 autres questions du plan (30 interactions, 20 non répondables) sont dans
  `eval/gold/questions_interactions_abstention.jsonl`, à l'état de brouillon. Elles servent au benchmark de génération
  et ne changent pas celui-ci : une question sur deux médicaments n'a pas une seule « bonne molécule ».
- Une question pèse 0,01 de hit@5 (0,02 par type) : les petits écarts ne sont pas significatifs.
- Modèles d'embeddings et tailles de passage : voir [`experiences_embeddings.md`](experiences_embeddings.md).
- À ajouter : **justesse du router** (rubrique choisie par le LLM).
