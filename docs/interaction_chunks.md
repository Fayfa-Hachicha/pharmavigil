# Découpage des interactions : méthode et résultats

Objectif : mieux retrouver les passages qui décrivent une interaction entre deux molécules, base de l'outil
`check_interaction`. Trois changements ont été mesurés l'un après l'autre sur l'index `section` :

| Étape | Changement | Passages |
|---|---|---:|
| référence | index de la PR d'ingestion | 13 114 |
| 1 | molécules dans l'en-tête d'embedding : « COUMADINE 2 mg, comprimé sécable (warfarine) · RCP · 4.5 … » | 13 153 |
| 2 | rubriques 4.5 ANSM au format du thésaurus découpées par entrée « + … », champs `niveau` et `interaction_avec` | 16 317 |
| 2b | BM25 construit sur le même texte que les embeddings (`texte_pour_embedding`) | 16 317 |

Les vecteurs et le BM25 de l'étape 2b sont ceux de l'index actuel.

## Méthode

**Paires.** 34 paires de molécules cibles, tirées du thésaurus ANSM des interactions (graine 20261112,
`eval/construire_paires.py`) puis **vérifiées une à une dans le PDF du thésaurus** (`eval/interaction_pairs.json`,
`eval/interaction_pairs_a_valider.csv`) :

- 10 paires de **réglage** (les 6 paires de départ et 4 tirées), seules regardées pendant les ajustements ;
- 20 paires de **test**, mesurées mais non utilisées pour décider ;
- 4 paires **sans interaction** dans le thésaurus (non notées ici, gardées pour l'abstention).

Les niveaux attendus couvrent les quatre niveaux du thésaurus. Le niveau d'une paire est le plus grave parmi
toutes les entrées qui la relient (`eval.thesaurus.interaction_retenue`) ; une seule surcharge manuelle, justifiée
(P06 ramipril + spironolactone : entrée spécifique IEC + spironolactone, « précaution d'emploi »).

**Requête.** « interaction {a} {b} », sans filtre.

**Pertinence (option A).** Un passage est pertinent côté A s'il appartient à une spécialité qui contient A
(champ `molecules`), s'il est dans une rubrique 4.3, 4.4 ou 4.5, et s'il nomme B : par son nom, par une classe
de B qui figure dans les entrées du thésaurus pour cette paire (« anticoagulants oraux », « AINS »), par un
sigle usuel (AINS, AVK, IEC, ISRS, ARA II) ou par un terme de RCP relevé à la revue (antagonistes de
l'aldostérone, digitaliques, azolés). Côté B : l'inverse. La pertinence est définie par des règles et non par
des identifiants de passages, pour pouvoir comparer des découpages différents.

**Métriques.** Rang du meilleur passage pertinent, puis Recall@5, Recall@10 et MRR par groupe :

- *sans filtre* : passages pertinents des deux côtés ;
- *côté A* / *côté B* : un seul côté. Un côté qui n'a **aucun** passage pertinent dans le corpus est exclu de
  ces métriques (n = côtés évalués / paires) et listé dans `couverture_manquante` : P09 côté A (aucun RCP du
  fluconazole ne cite la dompéridone), P22 côté A (rivaroxaban / prednisolone), P23 côté B (paroxétine /
  clopidogrel). Le « sans filtre » porte sur toutes les paires.

Dense : cosinus exact sur les vecteurs bge-m3 du cache (comme Qdrant). BM25 : index enregistré.

    python -m eval.interactions --index section --out eval/interactions_step2b.json --avec-test

## Résultats

R@5 / R@10 / MRR. Fichiers : `eval/interactions_baseline.json`, `interactions_step1.json`,
`interactions_after.json` (étape 2), `interactions_step2b.json`.

### Réglage (10 paires)

| Méthode | Mesure | Référence | Étape 1 | Étape 2 | Étape 2b |
|---|---|---|---|---|---|
| dense | sans filtre | 1.00 / 1.00 / 0.85 | 1.00 / 1.00 / 0.79 | 1.00 / 1.00 / 0.88 | 1.00 / 1.00 / 0.88 |
| dense | côté A (n=10/10) | 0.60 / 0.80 / 0.50 | 0.60 / 0.70 / 0.47 | 0.70 / 0.70 / 0.59 | 0.70 / 0.70 / 0.59 |
| dense | côté B (n=10/10) | 0.60 / 0.70 / 0.46 | 0.70 / 0.90 / 0.45 | 0.70 / 0.90 / 0.44 | 0.70 / 0.90 / 0.44 |
| BM25 | sans filtre | 0.90 / 0.90 / 0.83 | 0.90 / 0.90 / 0.83 | 0.90 / 0.90 / 0.83 | 0.80 / 0.90 / 0.82 |
| BM25 | côté A (n=10/10) | 0.70 / 0.70 / 0.56 | 0.70 / 0.70 / 0.56 | 0.60 / 0.70 / 0.51 | 0.60 / 0.70 / 0.51 |
| BM25 | côté B (n=10/10) | 0.40 / 0.50 / 0.35 | 0.30 / 0.50 / 0.35 | 0.40 / 0.60 / 0.44 | 0.50 / 0.60 / 0.45 |

### Test (20 paires)

| Méthode | Mesure | Référence | Étape 1 | Étape 2 | Étape 2b |
|---|---|---|---|---|---|
| dense | sans filtre | 0.55 / 0.70 / 0.30 | 0.60 / 0.75 / 0.31 | 0.60 / 0.80 / **0.49** | 0.60 / 0.80 / **0.49** |
| dense | côté A (n=18/20) | 0.22 / 0.56 / 0.17 | 0.22 / 0.61 / 0.16 | 0.28 / 0.50 / 0.24 | 0.28 / 0.50 / 0.24 |
| dense | côté B (n=19/20) | 0.42 / 0.58 / 0.22 | 0.42 / 0.58 / 0.23 | 0.42 / 0.58 / 0.34 | 0.42 / 0.58 / 0.34 |
| BM25 | sans filtre | 0.55 / 0.60 / 0.41 | 0.50 / 0.60 / 0.40 | 0.45 / 0.50 / 0.34 | 0.60 / 0.65 / **0.46** |
| BM25 | côté A (n=18/20) | 0.39 / 0.44 / 0.26 | 0.39 / 0.44 / 0.26 | 0.39 / 0.39 / 0.33 | 0.61 / 0.61 / **0.42** |
| BM25 | côté B (n=19/20) | 0.32 / 0.42 / 0.24 | 0.26 / 0.42 / 0.23 | 0.21 / 0.32 / 0.10 | 0.37 / 0.53 / 0.18 |

Un écart de 0,05 en recall correspond à une seule paire de test (0,10 en réglage) : seuls les écarts nets et
cohérents entre réglage et test sont interprétés.

## Lecture

- **Le gain vient du découpage par entrée (étape 2).** En test, le MRR dense sans filtre passe de 0,31 à 0,49
  et le MRR dense côté B de 0,23 à 0,34. Un passage « + AINS » de 150 tokens n'est plus noyé dans une rubrique
  4.5 de plusieurs milliers de tokens, et son en-tête porte le niveau et le partenaire.
- **L'en-tête seul (étape 1) apporte peu sur les métriques agrégées.** Il améliore surtout les côtés où le RCP
  parle en classe, quand le nom de spécialité ne cite pas la molécule (P27 côté acénocoumarol : rang dense
  1 023 -> 38 ; P26 212 -> 28 ; P21 607 -> 131), avec un recul isolé (P12 côté sertraline 8 -> 23). Il reste
  utile pour l'étape 2 : c'est lui qui nomme la molécule dans chaque entrée courte.
- **Le BM25 est réparé par l'étape 2b, sauf le MRR côté B.** Après l'étape 2, le BM25 reculait (test côté B :
  MRR 0,23 -> 0,10) : il indexait `drug_name + section + text`, et une entrée courte d'un RCP de la warfarine
  ne contient presque jamais le mot « warfarine » (2 passages 4.5 sur 72). En indexant `texte_pour_embedding`,
  le BM25 dépasse la référence en test sans filtre (MRR 0,41 -> 0,46) et côté A (0,26 -> 0,42) ; côté B, le
  recall progresse (R@10 0,42 -> 0,53) mais le MRR reste sous la référence (0,24 -> 0,18). En réglage, une
  paire sort du top 5 BM25 sans filtre (R@5 0,90 -> 0,80).
- **Les vecteurs ne changent pas entre 2 et 2b** : les lignes dense sont identiques.
- Requêtes de contrôle (`smoke_search`) : pas de régression sur « posologie du paracétamol chez l'adulte »,
  « effets indésirables de l'apixaban » (EMA) et « effets indésirables de l'amoxicilline » ; sur « interaction
  warfarine ibuprofène », un passage « + Anticoagulants oraux » d'un RCP de l'ibuprofène arrive au rang 4 en
  dense.

## Limites

- **Vocabulaire de classe.** Quand le RCP de A nomme B par sa classe, l'entrée courte ne contient plus B, et la
  requête nomme B. Exemples en réglage, côté dense : P01 côté warfarine (entrée « + AINS » ; rang 9 à l'étape 1,
  147 après découpage), P12 côté sertraline (23 -> 169) ; en test, P18 côté lévothyroxine (rang 335). Ce n'est
  pas corrigé dans l'index : l'expansion molécule -> classe (ibuprofène -> AINS, warfarine -> antivitamines K)
  ira dans `check_interaction` et dans le retriever, à partir de l'index des substances du thésaurus
  (`eval/thesaurus.py`).
- **35 rubriques 4.5 ANSM ont des sous-titres de niveau mais pas d'entrées « + »** (beaucoup d'IEC et d'ARA II :
  COVERSYL, COTAREG, TAREG, PREMINOR…) : elles ne sont pas découpées et gardent un seul long passage (ou ses
  sous-passages). Les 4.5 sans aucun format thésaurus et toutes les rubriques EMA sont aussi inchangées.
- **Découpage par règles.** Les sous-titres de niveau sont reconnus par une expression régulière ; une entrée se
  termine à la ligne « + » suivante, au sous-titre suivant ou à un intertitre de fin connu. Un intertitre de
  groupe non reconnu reste à la fin de l'entrée précédente. Le partenaire est coupé à 150 caractères (le texte
  de l'entrée, lui, est complet).
- **Couverture.** Trois côtés n'ont aucun passage pertinent (P09, P22, P23) ; cinq molécules cibles sont
  absentes du thésaurus (voir la data card).
- **Petit jeu.** 10 paires de réglage et 20 de test : les conclusions portent sur les écarts nets, pas sur les
  variations d'une paire.

## Ce qui change dans l'index

- Modes `section` et `512` : 170 rubriques 4.5 ANSM sur 274 (hors « Sans objet ») sont découpées par entrée,
  soit 3 716 passages en mode section (552 avant). Le mode `1024` (regroupement de rubriques) n'est pas
  concerné. Toutes les autres rubriques donnent exactement les mêmes passages qu'avant le découpage.
- Nouveaux champs (`ingestion/schema.py`) : `niveau` (« contre-indiquée », « déconseillée », « précaution
  d'emploi », « à prendre en compte »), `interaction_avec` (partenaire tel qu'écrit) et
  `interaction_avec_norm` (majuscules sans accents, recalculé) ; index keyword Qdrant sur `niveau` et
  `interaction_avec_norm`. Voir [`index.md`](index.md).

## Reproduire

```bash
python -m ingestion.rechunk
python -m ingestion.build_index --mode section --recreate
python -m eval.interactions --index section --out eval/interactions_step2b.json --avec-test
```
