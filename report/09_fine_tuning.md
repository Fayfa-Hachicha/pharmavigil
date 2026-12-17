# 9. Fine-tuning : classifieur de gravité des effets indésirables

*Section rédigée par Anas. Brouillon du 17/11/2026, complété le 20/11/2026 : le modèle est entraîné sur
une annotation automatique par un modèle de langage (colonne `gravite_llm_ref`) ; la relecture humaine prévue reste à faire
et remplacera cette référence.*

## 9.1 Tâche et motivation

`extract_side_effects` renvoie, pour un médicament, plusieurs dizaines d'effets indésirables. Pour qu'un
lecteur voie d'abord ceux qui comptent, chaque effet reçoit une gravité : **grave** (pronostic vital,
séquelles, arrêt du traitement ou prise en charge urgente), **modéré** (avis médical ou surveillance) ou
**bénin** (gênant, sans danger). Cette gravité est une estimation du projet, pas une donnée de la notice.

La première version utilisait des règles de mots-clés (`classifier/regles.py`). Elles sont fiables quand
elles s'appliquent, mais laissent 46 % des effets du corpus « non classé » : c'est la marge que le
classifieur doit combler.

## 9.2 Données

- **Source** : les effets extraits par l'outil sur les 64 molécules ; 1 838 libellés distincts, dont 1 500
  tirés au sort en gardant les proportions des classes des règles.
- **Pré-annotation** par deux méthodes : les règles (colonne `gravite_regles`) et un LLM
  (`openai/gpt-oss-120b`, colonne `gravite_llm`), qui reçoit la définition des classes et peut proposer
  d'écarter une ligne qui n'est pas un effet.
- **Annotation manuelle prévue** : trois lots de 500 lignes, un par membre, qui corrige la suggestion et
  remplit la colonne `gravite`. Consigne en cas d'hésitation : choisir la classe la plus grave. Elle n'avait
  pas commencé le 20/11.
- **Annotation automatique par un modèle de langage** (20/11/2026, à la demande d'Anas) : un passage à l'aveugle sur les 1 500 lignes
  (libellé et classe d'organe seulement, avec le guide d'annotation), puis l'arbitrage des 117 lignes
  « modéré » pour l'annotateur automatique et « grave » pour le LLM, dont 34 passent en « grave » (ulcères digestifs,
  hémorragies, ictères, troubles de conduction…). Ce n'est pas une annotation humaine.

| | grave | modéré | bénin | non classé / écarter |
|---|---|---|---|---|
| Règles de mots-clés | 208 | 248 | 69 | 975 (65 %) |
| LLM | 465 | 593 | 238 | 204 (14 %) |
| Annotateur automatique, passage à l'aveugle | 388 | 570 | 347 | 195 (13 %) |
| **Annotateur automatique après arbitrage (référence)** | **422** | **536** | **347** | **195 (13 %)** |

Sur les 517 lignes classées par les deux méthodes automatiques, l'accord est de 75 %. Les désaccords vont
surtout dans un sens : 74 effets « modéré » pour les règles sont « grave » pour le LLM (« Bradycardie
marquée », « Hématome rachidien »), contre 13 dans l'autre sens. Les 204 lignes à écarter sont surtout des
fragments de phrase produits par l'extraction (« Et du genou », « Parfois mortels »).

Entre le passage à l'aveugle de l'annotateur automatique et le LLM, l'accord est de 75,5 % (kappa de Cohen 0,66 sur quatre
classes ; 0,61 sur les trois classes). Les deux s'accordent sur 179 lignes à écarter. Le désaccord principal
porte sur la frontière modéré / grave : le LLM classe « grave » les cytopénies isolées et la plupart des
saignements, que le guide laisse « modéré ». Ce kappa mesure l'accord entre deux modèles de langage, pas
entre humains.

## 9.3 Modèle et entraînement

- **Modèle** : DistilCamemBERT (`cmarkea/distilcamembert-base`, 68 millions de paramètres) avec une couche
  de classification à trois classes. Entrée : le libellé de l'effet et, en second segment, la classe de
  système d'organes quand elle est connue ; 64 tokens au plus.
- **Découpage** : stratifié par classe, graine fixe : 70 % entraînement, 15 % validation, 15 % test.
- **Réglages** : 6 époques, taux d'apprentissage 5e-5 avec montée progressive puis décroissance linéaire,
  lots de 16, entropie croisée pondérée par l'inverse de la fréquence des classes (« grave » est la classe
  critique et n'est pas majoritaire). L'époque gardée est celle du meilleur F1 macro de validation.
- **Matériel** : une carte RTX 2050 (4 Go) suffit ; l'entraînement dure moins d'une minute.

## 9.4 Protocole d'évaluation

Trois méthodes sont comparées sur le même jeu de test : les règles, le LLM en zero-shot et le modèle
fine-tuné. Métriques : **F1 macro**, **rappel sur la classe « grave »** (l'erreur la plus coûteuse est de
dire bénin un effet grave), exactitude et matrice de confusion. Une réponse hors classes (« non classé »,
« écarter ») compte comme une erreur.

## 9.5 Résultats

**Essai du pipeline (étiquettes du LLM, pas un résultat du classifieur).** Avant l'annotation, le modèle a
été entraîné sur les suggestions du LLM pour vérifier la chaîne complète (1 296 lignes : 908 / 193 / 195).

| Référence = suggestions du LLM | F1 macro | rappel « grave » | exactitude |
|---|---|---|---|
| Règles de mots-clés | 0,47 | 0,49 | 0,34 |
| DistilCamemBERT, 4 époques, 3e-5 | 0,56 | 0,77 | 0,57 |
| DistilCamemBERT, 10 époques, 5e-5 | 0,64 | 0,79 | 0,66 |

Ces chiffres mesurent l'accord avec le LLM. Ils montrent que le modèle apprend à partir de libellés très
courts et dépasse les règles, et ils ont servi à fixer les réglages (le F1 de validation plafonne à partir
de la cinquième époque). Ils ne disent rien de la qualité réelle.

**Résultats sur la référence `gravite_llm_ref`** (`eval/results/classifier_20261120-1047_9a7e5ec.json`) :
1 305 lignes gardées, 913 / 197 / 195 ; jeu de test : 63 grave, 80 modéré, 52 bénin ; meilleure époque : 5.

| Jeu de test (195) | F1 macro | rappel « grave » | précision « grave » | exactitude |
|---|---|---|---|---|
| Règles de mots-clés | 0,42 | 0,41 | 0,96 | 0,30 |
| LLM zero-shot (`gpt-oss-120b`) | 0,75 | 0,90 | 0,79 | 0,74 |
| DistilCamemBERT fine-tuné | 0,70 | 0,78 | 0,70 | 0,70 |
| **Fine-tuné + règles (application)** | **0,72** | **0,84** | **0,72** | **0,72** |

- Les règles sont précises sur « grave » (0,96) mais laissent 60 % du jeu de test « non classé » : leur
  exactitude n'est que de 0,30.
- Le modèle fine-tuné comble l'essentiel de l'écart : F1 macro 0,70, et 0,72 avec la règle « un grave des
  règles reste grave », qui fait passer le rappel sur « grave » de 0,78 à 0,84 sans perte de précision.
  Matrice de confusion de cette combinaison (référence en ligne, grave / modéré / bénin) : 53 / 9 / 1,
  15 / 52 / 13, 6 / 11 / 35. L'erreur la plus coûteuse (grave prédit bénin) ne touche qu'un effet sur 63.
- Le LLM zero-shot reste devant (F1 0,75, rappel « grave » 0,90). Il est 1 700 fois plus gros, distant, payant
  au-delà du quota gratuit, et ses suggestions ont servi à l'arbitrage, ce qui l'avantage. Le choix retenu
  pour l'application est le modèle local : pas d'appel réseau à chaque affichage, résultat reproductible.

**Environnement.** Le jour de l'entraînement, une stratégie Windows (contrôle des applications) bloquait la
bibliothèque `sentencepiece` ; le tokenizer a été lu depuis le `tokenizer.json` du même modèle de base
(option `--tokenizer` de `train.py`). Le résultat ne change pas : c'est le même vocabulaire.

## 9.6 Intégration

`classifier/predire.py` charge le modèle s'il a été entraîné sur une référence (`gravite`, ou `gravite_llm_ref`
en attendant la relecture humaine), et l'outil
`extract_side_effects` l'utilise alors à la place des règles (`gravite_methode = "classifieur"`). Deux
garde-fous : un effet que les règles disent « grave » le reste quel que soit le modèle, et sans modèle
valable l'outil retombe sur les règles. Le modèle d'essai entraîné sur les étiquettes du LLM est refusé par
défaut.

## 9.7 Carte du modèle (résumé)

| | |
|---|---|
| Usage prévu | trier les effets indésirables affichés par gravité estimée, dans un outil d'information |
| Usage exclu | toute décision médicale ; classer autre chose que des libellés d'effets en français |
| Données | 1 305 libellés d'effets des RCP et notices ANSM / EMA du corpus, annotés automatiquement par un modèle de langage (relecture humaine à faire) |
| Entrée / sortie | libellé (+ classe d'organe) → grave / modéré / bénin |
| Métriques (test, 195) | F1 macro 0,72, rappel « grave » 0,84, précision « grave » 0,72 (modèle + règles) |
| Limites connues | libellés très courts et sans contexte ; gravité intrinsèque seulement (ni dose, ni terrain) ; annotateurs non médecins ; bruit de l'extraction en amont |

## 9.8 Limites

- Les étiquettes de référence viennent d'une annotation automatique par un modèle de langage, pas d'un professionnel de santé ni
  des membres de l'équipe : elles suivent une consigne écrite et le principe « dans le doute, plus grave »,
  pas un référentiel clinique. La relecture humaine d'un échantillon est la prochaine étape.
- La gravité d'un effet dépend en réalité du patient et du contexte ; le modèle ne voit qu'un libellé.
- 1 305 exemples après retrait des lignes à écarter, 195 en test : les écarts de 2 à 3 points de F1 ne sont
  pas significatifs.
