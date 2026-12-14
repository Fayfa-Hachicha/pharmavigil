# Carte du modèle : classifieur de gravité des effets indésirables

*Format inspiré de Mitchell et al., « Model Cards for Model Reporting » (2019). Détails techniques :
[`classifier.md`](classifier.md). État au 20/11/2026 : **modèle entraîné sur une annotation automatique
par un modèle de langage** (colonne `gravite_llm_ref`), en attendant la relecture humaine prévue par le plan (colonne
`gravite`).*

## Résumé

| | |
|---|---|
| Tâche | classer le libellé d'un effet indésirable en **grave / modéré / bénin** |
| Modèle de base | `cmarkea/distilcamembert-base` (DistilCamemBERT, 68 M paramètres, français), + couche de classification |
| Entrée | libellé de l'effet (+ classe de système d'organes en second segment), 64 tokens au plus |
| Sortie | une classe ; sans modèle installé, les règles de mots-clés s'appliquent (« non classé » si aucune ne correspond) |
| Code | `classifier/train.py` (entraînement), `classifier/predire.py` (inférence), `classifier/metriques.py` |
| Utilisé par | outil MCP `extract_side_effects` et route `/api/side-effects` (champ `gravite`, `gravite_methode`) |
| Responsable | Anas (entraînement, carte) ; étiquettes : annotation automatique par un modèle de langage, relecture humaine à faire par Yosra, Fayfa, Anas |
| Licence | celle du modèle de base (MIT) ; données dérivées de documents publics ANSM / EMA (voir `data_card.md`) |

## Usage prévu

- **Prévu** : trier, dans l'interface, la liste des effets indésirables d'une notice pour montrer d'abord
  ceux qui demandent le plus d'attention. Le libellé, la fréquence et la source restent ceux de la notice ;
  la gravité est une **estimation ajoutée par le projet**, signalée comme telle dans l'interface.
- **Hors usage** : décision clinique, évaluation d'un cas réel chez un patient, déclaration de
  pharmacovigilance, comparaison de la sécurité de deux médicaments. La gravité clinique d'un effet dépend du
  patient, de l'intensité et du contexte, que le libellé seul ne contient pas.
- **Garde-fou dans le code** : un effet que les règles de mots-clés classent « grave » reste grave quelle
  que soit la prédiction du modèle (`classifier/predire.py`) ; une erreur vers « bénin » sur un effet grave
  est l'erreur la plus coûteuse.

## Données

- **Source** : 1 500 libellés distincts tirés des 1 838 effets extraits par `extract_side_effects` sur les
  notices et RCP du corpus (rubrique 4.8 du RCP, rubrique 4 de la notice), en trois lots de 500.
- **Pré-annotation** : règles de mots-clés (`gravite_regles`) et LLM `openai/gpt-oss-120b`
  (`gravite_llm`, 17/11/2026), à titre de suggestion.
- **Étiquettes de référence actuelles** : colonne `gravite_llm_ref`, annotation automatique par un modèle de langage le
  20/11/2026 : un passage à l'aveugle (sans voir les suggestions), puis l'arbitrage des 117 désaccords
  « modéré / grave » avec le LLM (34 lignes passées en « grave »). Méthode détaillée dans `classifier.md`.
  Répartition : 422 grave, 536 modéré, 347 bénin, 195 écartées (fragments d'extraction).
- **Accord** : entre le passage à l'aveugle de l'annotateur automatique et le LLM, kappa de Cohen 0,66 (75,5 % d'accord brut,
  4 classes). Ce n'est pas un accord entre annotateurs humains : ce sont deux modèles de langage.
- **Découpage** : stratifié, graine 0 ; 70 % entraînement, 15 % validation, 15 % test (913 / 197 / 195
  exemples ; test : 63 grave, 80 modéré, 52 bénin).
- **Biais connus du jeu** : libellés d'extraction heuristique (13 % écartés, surtout des fragments) ;
  surreprésentation des molécules qui ont de longues listes d'effets ; libellés en français uniquement (les
  documents EMA sont aussi en français) ; étiquettes d'un seul annotateur, non médecin.

## Entraînement

6 époques, taux 5e-5, lots de 16, entropie croisée pondérée par l'inverse de la fréquence des classes ; on
garde l'époque de meilleur F1 macro de validation (la 5e : 0,70). Valeurs fixées par un essai sur les
étiquettes du LLM. 43 s sur une RTX 2050 (4 Go).

## Évaluation

Métriques retenues (plan, section 9) : **F1 macro**, **rappel sur « grave »** (la classe la plus
critique), précision sur « grave », exactitude, matrice de confusion. Résultat
`eval/results/classifier_20261120-1047_9a7e5ec.json` (page Benchmarks).

| Jeu de test (195), référence = `gravite_llm_ref` | F1 macro | rappel « grave » | précision « grave » | exactitude |
|---|---|---|---|---|
| Règles de mots-clés | 0,42 | 0,41 | 0,96 | 0,30 |
| LLM zero-shot (`gravite_llm`) | 0,75 | 0,90 | 0,79 | 0,74 |
| DistilCamemBERT fine-tuné | 0,70 | 0,78 | 0,70 | 0,70 |
| **Fine-tuné + règles (utilisé par l'application)** | **0,72** | **0,84** | **0,72** | **0,72** |

Matrice de confusion de la combinaison utilisée (lignes : référence ; colonnes : grave / modéré / bénin) :

| | grave | modéré | bénin |
|---|---|---|---|
| grave (63) | 53 | 9 | 1 |
| modéré (80) | 15 | 52 | 13 |
| bénin (52) | 6 | 11 | 35 |

Le LLM zero-shot reste meilleur, mais il est 1 700 fois plus gros, distant et soumis à un quota, et ses
suggestions ont servi à l'arbitrage des étiquettes (référence qui l'avantage). Le modèle local dépasse
largement les règles et tourne sans réseau.

## Modèle actuellement dans `classifier/model/`

Le modèle entraîné sur `gravite_llm_ref` (`metriques.json` : `"etiquettes": "gravite_llm_ref"`).
`charger_classifieur()` l'accepte : `extract_side_effects` renvoie `gravite_methode = "classifieur"` pour
les effets que les règles ne disent pas « grave ». Le dossier n'est pas versionné (poids de 260 Mo) ; Docker
le monte en lecture seule dans l'API et le serveur MCP. Pour le reproduire :
`python -m classifier.train --etiquettes gravite_llm_ref` (ajouter `--tokenizer
data/tokenizers/distilcamembert-base` si `sentencepiece` est indisponible).

## Limites et risques

- Le libellé seul ne suffit pas : « hypotension » peut être bénigne ou grave selon l'intensité. Le
  classifieur donne une gravité *typique*, pas celle d'un cas.
- Les libellés rares ou mal extraits (fragments) sont mal classés ; le modèle ne sait pas répondre
  « ce n'est pas un effet » (les lignes « écarter » sont retirées de l'entraînement).
- Les étiquettes viennent d'un modèle de langage, pas d'un professionnel de santé. Catégories les plus
  incertaines : cytopénies isolées et saignements de site mineur (classés « modéré »).
- 195 exemples de test : un écart de 2 à 3 points de F1 n'est pas significatif.
- Pas d'évaluation sur des libellés d'autres sources (autres pays, langage des patients).

## Mise à jour de cette carte

Après la relecture humaine (colonne `gravite`) : mesurer l'accord humain / annotateur automatique sur un échantillon,
relancer `python -m classifier.train` (colonne `gravite` par défaut), remplacer les chiffres ci-dessus et
la mention de l'annotation automatique.
