# Classifieur de gravité des effets indésirables

Code : `classifier/` (`regles.py`, `dataset.py`, `preannoter.py`, `train.py`, `metriques.py`).
Plan : section 9 (fine-tuning optionnel). **État : jeu pré-annoté, annotation manuelle à faire, modèle final
pas encore entraîné.**

## Tâche

Classer le libellé d'un effet indésirable (« Choc anaphylactique », « Bouche sèche ») en trois classes de
gravité clinique, indépendamment de sa fréquence et du médicament :

| Classe | Définition | Exemples |
|---|---|---|
| grave | peut engager le pronostic vital, laisser des séquelles, ou impose l'arrêt du traitement, une prise en charge urgente ou une hospitalisation | anaphylaxie, syndrome de Stevens-Johnson, agranulocytose, hémorragie, convulsions |
| modéré | demande en général un avis médical ou une surveillance, sans urgence vitale | éruption cutanée, hypotension, anomalies biologiques, confusion |
| bénin | gênant mais sans danger, le plus souvent transitoire | nausées, céphalées, somnolence, bouche sèche |

La gravité affichée par `extract_side_effects` est une **estimation** ajoutée par le projet, pas une
information de la notice : l'interface le dit.

## Jeu d'annotation (`classifier/data/effets_a_annoter.csv`)

1 500 libellés distincts tirés des 1 838 effets extraits par `extract_side_effects` sur tout le corpus
(`python -m classifier.dataset`), répartis en trois lots de 500 (colonne `annotateur` : yosra, fayfa, anas).

| Colonne | Contenu |
|---|---|
| `id`, `effet`, `classe_organe`, `frequence`, `molecule` | le libellé et son contexte dans la notice |
| `gravite_regles` | règles de mots-clés (`classifier/regles.py`) ; « non classé » quand aucune règle ne s'applique |
| `gravite_llm` | suggestion du LLM (`classifier/preannoter.py`) : grave / modéré / bénin / écarter |
| `gravite` | **à remplir à la main** : grave / modéré / bénin, ou « écarter » |
| `annotateur` | qui relit la ligne |

### Comment annoter

1. Ouvrir le CSV (UTF-8 avec BOM : Excel et LibreOffice affichent les accents) et filtrer sur son prénom.
2. Pour chaque ligne, écrire la classe dans `gravite`. `gravite_llm` est une suggestion à vérifier, pas une
   réponse : en cas de désaccord avec les règles, c'est justement une ligne à regarder de près.
3. Écrire « écarter » si la ligne n'est pas un effet indésirable. L'extraction est heuristique : le LLM
   propose d'écarter 204 lignes (14 %), surtout des fragments (« Et du genou », « Parfois mortels »,
   « O Rares », « Hépatobiliaires »).
4. En cas d'hésitation entre deux classes, choisir la plus grave (une erreur vers « bénin » sur un effet
   grave est la plus coûteuse).

Ne pas relancer `classifier.dataset` après le début de l'annotation : il réécrit le fichier.
`classifier.preannoter` peut être relancé sans risque (il ne remplit que les `gravite_llm` vides et ne
touche jamais à `gravite`).

### Pré-annotation : règles et LLM

`python -m classifier.preannoter` envoie les libellés au LLM par lots de 25 (id, effet, classe d'organe) avec
la définition des classes, en sortie structurée. Lancement du 17/11/2026 : Groq `openai/gpt-oss-120b`,
1 500 lignes en 6 minutes (3 clés en rotation).

| | grave | modéré | bénin | non classé / écarter |
|---|---|---|---|---|
| Règles de mots-clés | 208 | 248 | 69 | 975 (65 %) |
| LLM | 465 | 593 | 238 | 204 (14 %) |

- Sur les 517 lignes classées par les deux, règles et LLM sont d'accord dans 75 % des cas. Les désaccords
  vont surtout dans un sens : 74 lignes « modéré » pour les règles sont « grave » pour le LLM (« Bradycardie
  marquée », « Hématome rachidien », « Arythmie ventriculaire »), contre 13 dans l'autre sens.
- En prenant le LLM comme référence provisoire, les règles sont précises mais couvrent peu : précision 0,93
  et rappel 0,41 sur « grave », F1 macro 0,42. C'est la marge que le classifieur doit combler ; ces chiffres
  seront recalculés sur les étiquettes manuelles.

## Entraînement (`classifier/train.py`)

```bash
python -m classifier.train                           # étiquettes manuelles (colonne gravite)
python -m classifier.train --etiquettes gravite_llm  # essai du pipeline sur les suggestions du LLM
```

- Lignes gardées : étiquette grave / modéré / bénin (les « écarter » et les lignes vides sont retirées).
- Découpage stratifié, graine fixe : 70 % entraînement, 15 % validation, 15 % test.
- Modèle : `cmarkea/distilcamembert-base` + couche de classification ; entrée = libellé (+ classe d'organe en
  second segment), 64 tokens au plus ; 6 époques, taux 5e-5, lots de 16, entropie croisée pondérée par
  l'inverse de la fréquence des classes ; la meilleure époque (F1 macro de validation) est gardée.
- Comparaison sur le même jeu de test : règles, LLM zero-shot (`gravite_llm`), modèle fine-tuné. Une
  prédiction hors classes (« non classé », « écarter ») compte comme une erreur.
- Métriques (`classifier/metriques.py`) : F1 macro, rappel et précision sur « grave », exactitude, matrice
  de confusion.
- Sorties : `classifier/model/` (non versionné) et `eval/results/classifier_<date>_<commit>.json`, affiché
  par la page Benchmarks. Avec `--etiquettes gravite_llm`, rien n'est écrit dans `eval/results/` : le score
  mesure alors l'accord avec le LLM, pas la qualité du classifieur.

### Essai du pipeline (17/11/2026, étiquettes du LLM)

Pour vérifier que l'entraînement tourne de bout en bout avant l'annotation, le modèle a été entraîné sur les
suggestions du LLM (1 296 lignes hors « écarter » : 908 entraînement, 193 validation, 195 test), sur
RTX 2050, en moins d'une minute.

| Sur le jeu de test (référence = LLM) | F1 macro | rappel « grave » | exactitude |
|---|---|---|---|
| Règles de mots-clés | 0,47 | 0,49 | 0,34 |
| DistilCamemBERT, 4 époques, taux 3e-5 | 0,56 | 0,77 | 0,57 |
| DistilCamemBERT, 10 époques, taux 5e-5 | 0,64 | 0,79 | 0,66 |

Ces scores mesurent l'accord avec le LLM, pas la qualité réelle : ils ne sont pas versionnés dans
`eval/results/` et ne doivent pas être cités comme résultat du classifieur. Ils montrent seulement que le
modèle apprend (il dépasse les règles) et ont servi à fixer les valeurs par défaut : avec 10 époques le F1
de validation plafonne à partir de la 5e, d'où 6 époques et un taux de 5e-5.

## Reste à faire

- Annotation manuelle des trois lots, puis double annotation d'un échantillon pour mesurer l'accord.
- Entraînement sur les étiquettes manuelles, puis compléter la carte du modèle
  ([`model_card_classifier.md`](model_card_classifier.md) : usage prévu, données, limites déjà rédigés ;
  comptes, accord entre annotateurs et métriques à remplir).

## Utilisation par `extract_side_effects` (`classifier/predire.py`)

L'outil MCP et l'API appellent `charger_classifieur()` : si `classifier/model/` contient un modèle entraîné
sur l'annotation manuelle (`metriques.json` avec `etiquettes = "gravite"`), il classe les effets et
`gravite_methode` vaut « classifieur » ; sinon les règles s'appliquent, comme avant. Un effet que les règles
disent « grave » reste grave quel que soit le modèle. Le modèle d'essai (étiquettes du LLM) est refusé, sauf
avec `PHARMAVIGIL_CLASSIFIEUR=essai` ; `PHARMAVIGIL_CLASSIFIEUR=0` désactive le modèle. Dans Docker, le
dossier `./classifier/model` est monté dans le conteneur de l'API.
