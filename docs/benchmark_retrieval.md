# Benchmark de récupération

Code : `eval/run_retrieval.py` (runner), `eval/metriques.py` (métriques), jeu gold `eval/gold/questions.jsonl`.
Résultats versionnés : `eval/results/retrieval_<date>_<commit>.json` (détail par question) et `.csv`.

```bash
python -m eval.run_retrieval                     # 5 configurations, ~1 min sur CPU
python -m eval.run_retrieval --configs bm25 hybride
```

## Jeu gold (part de Yosra : 50 questions « infos générales »)

Format du plan : `{id, question, type, drug, gold_chunk_ids, reference_answer, answerable}`, plus
`rubrique`, `lang`, `auteur`, `statut` (brouillon → validée) et `valide_par` (double annotation : chaque
membre valide 25 questions d'un autre).

- 50 questions, 39 molécules, 9 rubriques (posologie 14, contre-indications 7, grossesse/allaitement 7,
  mises en garde 7, surdosage 5, conduite 5, indications 2, conservation 2, composition 1) ;
- noms commerciaux (Doliprane, Xarelto, Glucophage…) et DCI ; 2 questions en anglais ;
- **pertinence** : un passage est pertinent s'il concerne la molécule de la question et appartient à la
  rubrique attendue (posologie = RCP 4.2 ou notice 3…). Les génériques ont souvent la même rubrique mot pour
  mot : toute rubrique « posologie » d'un paracétamol répond à « posologie du paracétamol ». Une question
  peut aussi lister des `gold_chunk_ids` précis, qui priment alors.

## Métriques (k = 10 passages)

hit@5, recall@5/@10 (plafonné : pertinents trouvés / min(k, R), car R — le nombre de passages pertinents —
dépasse souvent k), precision@5, MRR, nDCG@10, et `filtre_molecule@5` = part des 5 premiers passages qui
concernent la bonne molécule (« précision des filtres »). Détails : `eval/metriques.py`.

## Résultats (corpus `section`, bge-m3, RRF k = 60, commit bb9ba10)

| Configuration | hit@5 | recall@5 | recall@10 | MRR | nDCG@10 | bonne molécule@5 | s/question |
|---|---|---|---|---|---|---|---|
| BM25 | 0,84 | 0,60 | 0,51 | 0,77 | 0,56 | 0,90 | 0,03 |
| dense (bge-m3) | 0,88 | 0,53 | 0,48 | 0,71 | 0,51 | 0,92 | 0,57 |
| **hybride (RRF)** | 0,88 | **0,62** | **0,52** | **0,81** | **0,57** | **0,96** | 0,37 |
| hybride + filtre molécule | 0,88 | 0,63 | 0,53 | 0,80 | 0,58 | 1,00 | 0,50 |
| hybride + molécule + rubrique (oracle) | 1,00 | 1,00 | 0,99 | 1,00 | 1,00 | 0,98* | 0,53 |

\* < 1 seulement parce que certaines rubriques ont moins de 5 passages (precision@5 compte les places vides).

## Analyse

- **L'hybride est le meilleur sans filtre** : MRR 0,81 contre 0,77 (BM25) et 0,71 (dense). BM25 et dense
  échouent sur des questions différentes (BM25 : 8 échecs au top 5, dense : 6, dont 2 seulement en commun),
  la fusion RRF récupère le meilleur des deux.
- **Les deux questions en anglais** : BM25 échoue sur les deux (corpus en français, aucun mot en commun) ; le
  dense, multilingue, retrouve la posologie d'Eliquis (IG-049).
- **Le dense confond les rubriques voisines** : « contre-indications de l'ibuprofène / de l'apixaban / du
  bisoprolol » ramène surtout des « mises en garde » (4.4) au lieu des « contre-indications » (4.3).
- **Le filtre molécule** n'ajoute presque rien au rang (les questions nomment déjà le médicament) mais
  garantit 100 % de passages sur la bonne molécule.
- **Le filtre de rubrique est le levier décisif** : avec la bonne rubrique, presque tout le top 10 est
  pertinent. Attention, ce chiffre est un **plafond** : la rubrique est donnée par le jeu gold (« oracle »)
  et le critère de pertinence est justement la rubrique, donc la mesure est en partie acquise d'avance.
  Le vrai score de l'agent dépend de la justesse du router (rubrique choisie par le LLM), à mesurer.

Échecs de l'hybride au top 5 (analyse d'erreurs) : IG-011 et IG-012 (tramadol : les nombreux génériques
associés tramadol + paracétamol prennent la place), IG-024 (contre-indications/mises en garde de
l'apixaban), IG-028 (« à quoi sert » le clopidogrel), IG-036 (metformine et insuffisance rénale : la réponse
est aussi en 4.2 et 4.4), IG-050 (anglais, desloratadine).

## Limites et suite

- Jeu gold en **brouillon** : à relire par Yosra, puis double annotation (25 questions validées par un
  autre membre) ; `reference_answer` à remplir pour le benchmark de génération (Fayfa).
- Données d'ingestion d'avant le découpage des interactions et l'ajout des molécules dans l'en-tête
  d'embedding : à relancer avec les données à jour de Fayfa.
- Modèles d'embeddings et tailles de passage : voir [`experiences_embeddings.md`](experiences_embeddings.md).
- À ajouter : **justesse du router** (rubrique choisie par le LLM sur ces 50 questions), comparaison de
  modèles d'embeddings et de tailles de chunk (expériences d'Anas, modes `512` / `1024`), reranker (Fayfa).
