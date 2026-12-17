# Classifieur de gravité des effets indésirables

Code : `classifier/` (`regles.py`, `dataset.py`, `preannoter.py`, `train.py`, `metriques.py`).
Plan : section 9 (fine-tuning optionnel). **État au 20/11/2026 : les 1 500 lignes sont annotées
automatiquement par un modèle de langage, l'« annotateur automatique » (colonne `gravite_llm_ref`, méthode
ci-dessous), le modèle est entraîné sur ces
étiquettes et utilisé par l'application. La relecture humaine (colonne `gravite`) reste à faire : elle
remplacera ces étiquettes comme référence.**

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
| `gravite_llm_ref_1er_passage` | annotation automatique **à l'aveugle** (sans voir les règles ni le LLM) |
| `gravite_llm_ref` | même annotation après arbitrage des désaccords sur « grave » (34 lignes relevées) |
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

## Annotation automatique par un modèle de langage (20/11/2026)

L'annotation manuelle prévue (trois lots de 500, un par membre) n'avait pas commencé. Pour pouvoir entraîner
et évaluer le modèle final, les 1 500 lignes ont fait l'objet d'une **annotation automatique par un modèle de langage**
(l'« annotateur automatique »), à la demande d'Anas. Ce n'est **pas** une annotation humaine, et les documents du projet ne la présentent jamais
comme telle.

**Méthode.**

1. *Passage à l'aveugle* : l'annotateur automatique a lu les lignes par lots de 150 en ne voyant que le libellé et la classe
   d'organe (ni `gravite_regles`, ni `gravite_llm`), et a appliqué le guide ci-dessus (définitions des trois
   classes, « écarter » pour les fragments, la classe la plus grave en cas d'hésitation). Résultat dans
   `gravite_llm_ref_1er_passage`.
2. *Mesure d'accord* avec l'autre annotateur automatique indépendant (le LLM `gpt-oss-120b`) : 75,5 %
   d'accord brut, **kappa de Cohen 0,66** sur les 4 classes (0,61 sur les 1 280 lignes que ni l'un ni
   l'autre n'écarte). Les deux s'accordent sur 179 des lignes à écarter (annotateur automatique 195, LLM 204).
3. *Arbitrage* des désaccords qui touchent « grave » (l'erreur la plus coûteuse) : l'annotateur automatique a relu les 117
   lignes « modéré » pour lui et « grave » pour le LLM, et en a passé **34** en « grave » en appliquant la
   définition du guide (effet qui impose en général l'arrêt du traitement ou expose à un risque vital) :
   ulcères digestifs, hémorragies (les « saignements » de faible abondance restent « modéré »), ictères
   d'origine médicamenteuse, troubles de conduction auriculo-ventriculaire, pneumonies, délire,
   hyperammoniémie, atrophie surrénalienne, diarrhée persistante sévère. Les anomalies biologiques,
   l'hypotension et la confusion restent « modéré », comme le dit le guide. Les 43 lignes « grave » pour
   l'annotateur automatique et non pour le LLM ont été gardées (par exemple « Névrite optique », « Rupture des tendons »,
   « Syncope », « Pemphigoïde bulleuse »). Résultat dans `gravite_llm_ref` : accord avec le LLM 77,1 %,
   kappa 0,68.

| Étiquettes | grave | modéré | bénin | écarter |
|---|---|---|---|---|
| Annotateur automatique, passage à l'aveugle | 388 | 570 | 347 | 195 |
| **Annotateur automatique, après arbitrage (`gravite_llm_ref`)** | **422** | **536** | **347** | **195** |
| LLM `gpt-oss-120b` (`gravite_llm`) | 465 | 593 | 238 | 204 |

Les règles de mots-clés sont d'accord avec `gravite_llm_ref` sur 78 % des 517 lignes qu'elles classent, et
195 des 208 effets qu'elles disent « grave » le sont aussi pour l'annotateur automatique (précision 0,94).

**Limites propres à cette annotation.** Un seul annotateur ; pas de professionnel de santé ; l'annotateur automatique et le
LLM de pré-annotation sont deux modèles de langage, qui peuvent partager des biais : leur accord n'est pas
un accord inter-annotateurs humain. Les deux catégories les plus incertaines sont les cytopénies isolées
(thrombopénie, neutropénie : « modéré » ici, « grave » pour le LLM) et les saignements de site mineur.

## Résultats du modèle (référence = `gravite_llm_ref`)

`python -m classifier.train --etiquettes gravite_llm_ref --tokenizer data/tokenizers/distilcamembert-base`,
résultat `eval/results/classifier_20261120-1047_9a7e5ec.json`. 1 305 lignes gardées (hors « écarter ») :
913 entraînement, 197 validation, 195 test (63 grave, 80 modéré, 52 bénin). Meilleure époque : 5 (F1 macro
de validation 0,70). 43 s sur RTX 2050.

| Jeu de test (195) | F1 macro | rappel « grave » | précision « grave » | exactitude |
|---|---|---|---|---|
| Règles de mots-clés | 0,42 | 0,41 | 0,96 | 0,30 |
| LLM zero-shot (`gravite_llm`) | **0,75** | **0,90** | 0,79 | **0,74** |
| DistilCamemBERT fine-tuné | 0,70 | 0,78 | 0,70 | 0,70 |
| **Fine-tuné + règles** (combinaison de l'application) | 0,72 | 0,84 | 0,72 | 0,72 |

Matrice de confusion de la combinaison utilisée par l'application (lignes : référence ; colonnes :
prédiction grave / modéré / bénin) : grave 53 / 9 / 1, modéré 15 / 52 / 13, bénin 6 / 11 / 35.

**Lecture.** Le modèle fine-tuné fait bien mieux que les règles (qui laissent 60 % du jeu de test « non
classé ») et reste derrière le LLM zero-shot, qui a plus de 1 000 fois plus de paramètres (120 milliards contre 68 millions) et dont les
suggestions ont servi à l'arbitrage (le LLM est donc avantagé par la référence). La combinaison avec les
règles gagne 6 points de rappel sur « grave » (0,78 → 0,84) sans perdre en précision (0,70 → 0,72). Le modèle a l'avantage
d'être local, gratuit et rapide (aucun appel réseau) ; le LLM zero-shot coûterait un appel par médicament
affiché et dépend du quota.

**Environnement.** Le 20/11/2026, une stratégie Windows (contrôle des applications) bloquait la DLL de
`sentencepiece` sur la machine de développement, ce qui empêche de lire le tokenizer de DistilCamemBERT
depuis le modèle de base. `--tokenizer` lit à la place le `tokenizer.json` du même modèle, sauvegardé lors
de l'essai du 17/11 (`data/tokenizers/distilcamembert-base/`, non versionné ; tout dossier
`classifier/model/` produit par `train.py` contient aussi ce fichier).

## Reste à faire

- Relecture humaine : remplir `gravite` (au minimum un échantillon de 150 lignes en double annotation pour
  mesurer l'accord avec `gravite_llm_ref`), puis `python -m classifier.train` sur la colonne `gravite`.
- Mettre à jour la carte du modèle avec ces chiffres.

## Utilisation par `extract_side_effects` (`classifier/predire.py`)

L'outil MCP et l'API appellent `charger_classifieur()` : si `classifier/model/` contient un modèle entraîné
sur des étiquettes de référence (`metriques.json` avec `etiquettes` = « gravite » ou « gravite_llm_ref »), il
classe les effets et
`gravite_methode` vaut « classifieur » ; sinon les règles s'appliquent, comme avant. Un effet que les règles
disent « grave » reste grave quel que soit le modèle. Le modèle d'essai (étiquettes du LLM) est refusé, sauf
avec `PHARMAVIGIL_CLASSIFIEUR=essai` ; `PHARMAVIGIL_CLASSIFIEUR=0` désactive le modèle. Dans Docker, le
dossier `./classifier/model` est monté dans le conteneur de l'API.
