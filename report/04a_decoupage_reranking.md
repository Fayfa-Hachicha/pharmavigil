# 4.a Pipeline RAG : découpage des interactions, reranking et seuil d'abstention

*Section rédigée par Fayfa. Brouillon du 15/12/2026. Le retriever hybride (dense + BM25 + RRF) est décrit par
Yosra (section 4.b) ; les tailles de chunk et les modèles d'embeddings par Anas (section 8.b).*

## 4.a.1 Problème : retrouver une interaction

Une question d'interaction nomme deux molécules (« ibuprofène et warfarine ») ; le RCP de l'une nomme souvent
l'autre par sa classe (« + AINS », « + anticoagulants oraux »), au milieu d'une rubrique 4.5 de plusieurs
milliers de tokens. Sur l'index de départ, le passage utile arrivait loin dans le classement. Trois
changements ont été mesurés l'un après l'autre (détails : [`docs/interaction_chunks.md`](../docs/interaction_chunks.md)).

| Étape | Changement | Passages (mode section) |
|---|---|---:|
| référence | index de la PR d'ingestion | 13 114 |
| 1 | molécules dans l'en-tête d'embedding (« COUMADINE 2 mg, comprimé sécable (warfarine) · RCP · 4.5 … ») | 13 153 |
| 2 | rubriques 4.5 ANSM au format du thésaurus découpées par entrée « + … », champs `niveau` et `interaction_avec` | 16 317 |
| 2b | BM25 construit sur le même texte que les embeddings | 16 317 |

## 4.a.2 Protocole

34 paires de molécules cibles tirées du thésaurus ANSM (graine 20261112) et **vérifiées une à une dans le
PDF** : 10 paires de réglage (seules regardées pendant les ajustements), 20 de test, 4 sans interaction.
Requête « interaction {a} {b} » sans filtre. Un passage est pertinent côté A s'il appartient à une spécialité
contenant A, se trouve en rubrique 4.3, 4.4 ou 4.5 et nomme B (nom, classe présente dans le thésaurus pour
cette paire, sigle usuel ou terme de RCP). La pertinence est définie par des règles, pas par des identifiants,
pour comparer des découpages différents. Trois côtés sans aucun passage pertinent dans le corpus sont exclus
des mesures par côté (P09 et P22 côté A, P23 côté B).

## 4.a.3 Résultats (paires de test, R@5 / R@10 / MRR)

| Méthode | Mesure | Référence | Étape 1 | Étape 2 | Étape 2b |
|---|---|---|---|---|---|
| dense | sans filtre | 0.55 / 0.70 / 0.30 | 0.60 / 0.75 / 0.31 | 0.60 / 0.80 / **0.49** | 0.60 / 0.80 / **0.49** |
| dense | côté B (n=19) | 0.42 / 0.58 / 0.22 | 0.42 / 0.58 / 0.23 | 0.42 / 0.58 / 0.34 | 0.42 / 0.58 / 0.34 |
| BM25 | sans filtre | 0.55 / 0.60 / 0.41 | 0.50 / 0.60 / 0.40 | 0.45 / 0.50 / 0.34 | 0.60 / 0.65 / **0.46** |
| BM25 | côté A (n=18) | 0.39 / 0.44 / 0.26 | 0.39 / 0.44 / 0.26 | 0.39 / 0.39 / 0.33 | 0.61 / 0.61 / **0.42** |
| BM25 | côté B (n=19) | 0.32 / 0.42 / 0.24 | 0.26 / 0.42 / 0.23 | 0.21 / 0.32 / 0.10 | 0.37 / 0.53 / 0.18 |

Lecture :
- **le gain vient du découpage par entrée** (MRR dense sans filtre 0,31 -> 0,49) : une entrée « + AINS » de 150
  tokens n'est plus noyée dans la rubrique, et son en-tête porte le niveau et le partenaire ;
- **l'en-tête seul apporte peu** sur les moyennes, mais c'est lui qui nomme la molécule dans chaque entrée
  courte ;
- **le BM25 reculait après le découpage** (il indexait le nom de spécialité et le texte, et une entrée d'un RCP
  de la warfarine ne contient presque jamais « warfarine ») ; l'étape 2b le répare, sauf le MRR côté B, qui
  reste sous la référence (0,24 -> 0,18). Cette régression est gardée telle quelle.

Un écart de 0,05 correspond à une seule paire de test : seuls les écarts nets et cohérents entre réglage et
test sont interprétés.

## 4.a.4 Reranker et seuil d'abstention

Le cross-encoder `BAAI/bge-reranker-v2-m3` (`rag/reranker.py`, fp16, 30 candidats de l'hybride) lit la
question et le passage ensemble ; son score est une probabilité de pertinence entre 0 et 1, d'échelle stable
d'une question à l'autre, contrairement au score RRF. C'est ce qui permet un seuil d'abstention dans
`grade_evidence` : les passages sous le seuil sont écartés avant le jugement du LLM, et l'agent s'abstient
s'il n'en reste aucun.

Calibration (`python -m eval.calibrer_seuil`, [`docs/seuil_abstention.md`](../docs/seuil_abstention.md)) : meilleur
score du reranker pour chaque question du jeu gold, partage stratifié moitié calibration / moitié test, seuil
le plus haut qui garde moins de 5 % de fausses abstentions sur la calibration, mesures sur le test.

[À COMPLÉTER : seuil retenu, rappel d'abstention sur les questions hors corpus et taux de fausses abstentions
sur le test, d'après eval/results/seuil_abstention_*.json]

Effet du reranker sur le benchmark de récupération (100 questions IG et EI, mode section, k = 10 ;
`eval/results/retrieval_20261117-0206_050fc91.json`, mesure d'Anas) :

| Retriever | hit@5 | recall@5 | MRR | nDCG@10 |
|---|---|---|---|---|
| hybride | 0,87 | 0,57 | 0,77 | 0,55 |
| hybride + reranker | 0,91 | 0,68 | 0,85 | 0,65 |

Le reranker est le gain le plus net mesuré sans filtre ; avec les filtres par molécule et rubrique, l'hybride
atteint déjà un MRR de 1,00 sur ce jeu (section 4.b), si bien que le reranker sert surtout quand le routeur ne
trouve pas de filtre, et pour le seuil d'abstention.

## 4.a.5 Limites

- **Vocabulaire de classe** : quand le RCP de A nomme B par sa classe, la requête qui nomme B le manque (P01
  côté warfarine : rang dense 9 -> 147 après découpage ; P12 côté sertraline 23 -> 169). Ce n'est pas corrigé
  dans l'index : l'outil `check_interaction` passe par le thésaurus (section 6.b).
- **35 rubriques 4.5 ANSM** ont des sous-titres de niveau sans entrées « + » (IEC et ARA II surtout : COVERSYL,
  COTAREG, TAREG…) et ne sont pas découpées.
- **Découpage par règles** (expressions régulières) : un intertitre non reconnu reste à la fin de l'entrée
  précédente.
- **Petit jeu** : 10 paires de réglage, 20 de test.
