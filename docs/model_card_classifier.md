# Carte du modèle : classifieur de gravité des effets indésirables

*Format inspiré de Mitchell et al., « Model Cards for Model Reporting » (2019). Détails techniques :
[`classifier.md`](classifier.md). État au 17/11/2026 : **modèle d'essai seulement** ; les sections marquées
« à compléter » attendent l'annotation manuelle.*

## Résumé

| | |
|---|---|
| Tâche | classer le libellé d'un effet indésirable en **grave / modéré / bénin** |
| Modèle de base | `cmarkea/distilcamembert-base` (DistilCamemBERT, 68 M paramètres, français), + couche de classification |
| Entrée | libellé de l'effet (+ classe de système d'organes en second segment), 64 tokens au plus |
| Sortie | une classe ; sans modèle installé, les règles de mots-clés s'appliquent (« non classé » si aucune ne correspond) |
| Code | `classifier/train.py` (entraînement), `classifier/predire.py` (inférence), `classifier/metriques.py` |
| Utilisé par | outil MCP `extract_side_effects` et route `/api/side-effects` (champ `gravite`, `gravite_methode`) |
| Responsable | Anas (entraînement, carte) ; annotation : Yosra, Fayfa, Anas (500 lignes chacun) |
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
- **Étiquettes de référence** : colonne `gravite`, remplie à la main. *À compléter : nombre de lignes
  annotées, lignes écartées, répartition des classes, accord entre annotateurs (kappa de Cohen sur
  l'échantillon en double annotation).*
- **Découpage** : stratifié, graine 0 ; 70 % entraînement, 15 % validation, 15 % test.
- **Biais connus du jeu** : libellés d'extraction heuristique (le LLM proposait d'en écarter 14 %, surtout
  des fragments) ; surreprésentation des molécules qui ont de longues listes d'effets ; libellés en
  français uniquement (les documents EMA sont aussi en français).

## Entraînement

6 époques, taux 5e-5, lots de 16, entropie croisée pondérée par l'inverse de la fréquence des classes ; on
garde l'époque de meilleur F1 macro de validation. Valeurs fixées par un essai sur les étiquettes du LLM
(le F1 de validation plafonne à partir de la 5e époque). Moins d'une minute sur une RTX 2050 (4 Go).

## Évaluation

Métriques retenues (plan, section 9) : **F1 macro**, **rappel sur « grave »** (la classe la plus
critique), précision sur « grave », exactitude, matrice de confusion. Comparaison sur le même jeu de test
avec deux baselines : règles de mots-clés et LLM zero-shot.

*À compléter après l'annotation manuelle* (`python -m classifier.train`, résultat dans
`eval/results/classifier_<date>_<commit>.json`) :

| Jeu de test, référence = annotation manuelle | F1 macro | rappel « grave » | précision « grave » | exactitude |
|---|---|---|---|---|
| Règles de mots-clés | | | | |
| LLM zero-shot (`gravite_llm`) | | | | |
| DistilCamemBERT fine-tuné | | | | |

**Essai du pipeline (référence = LLM, pas une mesure de qualité).** Sur 195 libellés de test, le modèle
d'essai atteint un F1 macro de 0,64 et un rappel « grave » de 0,79, contre 0,47 et 0,49 pour les règles.
Cela montre que le modèle apprend la frontière proposée par le LLM ; ce n'est pas un résultat à citer.

## Modèle actuellement dans `classifier/model/`

Le dossier contient le **modèle d'essai** entraîné sur `gravite_llm` (`metriques.json` :
`"etiquettes": "gravite_llm"`). `charger_classifieur()` le **refuse** par défaut : l'outil applique alors les
règles et indique `gravite_methode = "regles"`. Il n'est utilisé qu'avec `PHARMAVIGIL_CLASSIFIEUR=essai`
(démonstration). Le dossier n'est pas versionné ; Docker le monte en lecture seule dans l'API et le serveur
MCP.

## Limites et risques

- Le libellé seul ne suffit pas : « hypotension » peut être bénigne ou grave selon l'intensité. Le
  classifieur donne une gravité *typique*, pas celle d'un cas.
- Les libellés rares ou mal extraits (fragments) sont mal classés ; le modèle ne sait pas répondre
  « ce n'est pas un effet » (les lignes « écarter » sont retirées de l'entraînement).
- Jeu petit (environ 1 300 exemples attendus après exclusions) et annoté par des non-spécialistes, avec un
  guide écrit (`classifier.md`) : l'accord entre annotateurs borne la qualité atteignable.
- Pas d'évaluation sur des libellés d'autres sources (autres pays, langage des patients).

## Mise à jour de cette carte

Après l'annotation : remplir la section « Données » (comptes, kappa), le tableau d'évaluation et la
matrice de confusion à partir du fichier `eval/results/classifier_*.json`, puis retirer la mention
« modèle d'essai ».
