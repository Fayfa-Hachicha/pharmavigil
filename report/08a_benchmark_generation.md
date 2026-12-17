# 8.a Benchmark de génération : RAG naïf contre agent

*Section rédigée par Fayfa. Brouillon du 15/12/2026. Protocole complet :
[`docs/benchmark_generation.md`](../docs/benchmark_generation.md) ; benchmark de récupération : section 8
(Yosra) ; latence et coût : section 8.b (Anas).*

## 8.a.1 Questions

Le jeu gold (`eval/gold/questions.jsonl`) compte 150 questions :

| Type | Préfixe | n | Auteur | Réponse attendue |
|---|---|---:|---|---|
| informations générales (posologie, contre-indications…) | IG | 50 | Yosra | répondre, avec citations |
| effets indésirables | EI | 50 | Anas | répondre, avec citations |
| interactions | IN | 30 | Fayfa | répondre avec le niveau du thésaurus ([`docs/gold_interactions.md`](../docs/gold_interactions.md)) |
| hors corpus | HC | 20 | Fayfa | s'abstenir |

Les 30 questions IN sont tirées des 30 paires avec interaction validées dans le thésaurus (section 4.a), avec
cinq formulations tournantes et trois questions en anglais ; IN-001 est la question de la démonstration
(ibuprofène + warfarine). Les 20 questions HC portent sur 10 molécules absentes du corpus (vérifié : aucun
document), 7 informations absentes des notices (prix, remboursement, ventes, rupture de stock, brevet,
nombre de personnes traitées) et 3 questions hors sujet.
Deux questions IN (IN-009, IN-022) ont une réponse dans le thésaurus mais pas dans les RCP du médicament
interrogé : elles restent répondables, et une métrique les écarte (`taux_fausses_abstentions_couverture_rcp`).

[À COMPLÉTER : validation croisée (25 questions relues par un autre membre) : EI-001 à 025 validées par Yosra (branche
feat/chat-page, pas encore dans main) ;
HC-001 à 017 validées par Fayfa elle-même, ce qui n'est pas une validation croisée, HC-018 à 020 en
brouillon ; IN à faire relire]

## 8.a.2 Configurations et métriques

| Configuration | Recherche | Génération |
|---|---|---|
| RAG naïf | hybride, 8 passages, question brute sans filtre | un appel au LLM, même prompt que l'agent |
| Agent LangGraph | même retriever, filtres par molécule et rubrique | router, grade_evidence, generate, verify_citations, abstain |

LLM : `openai/gpt-oss-120b` via Groq pour la génération et le jugement. Pas de RAGAS : des métriques maison et
un LLM-juge (schéma pydantic, un appel par réponse) :

- **fidélité** : affirmations soutenues par les passages / affirmations ;
- **pertinence** : note 0 à 2 sur les questions répondables auxquelles une réponse est donnée ;
- **exactitude des citations** : citations [n] dont le passage soutient la phrase, et **validité
  structurelle** (la citation renvoie à un passage fourni, contrôlée sans LLM) ;
- **abstention** : précision, rappel sur les HC, taux de fausses abstentions sur les questions répondables ;
- **niveau d'interaction** annoncé (questions IN) ;
- latence p50 / p95 et tokens par question.

Exécution par lots, avec reprise : le quota gratuit de Groq (100 requêtes par jour, 8 000 tokens par minute
d'après les en-têtes de l'API le 15/12/2026) limite le nombre de questions par jour. Un premier essai a été
bloqué par cette limite par minute : une requête dont l'entrée et le budget de sortie la dépassent est refusée
(HTTP 413), ce qui touchait la plupart des appels avec 8 passages. Le budget de sortie est depuis calculé
d'après la taille de l'entrée (au moins 1 000 tokens) ; les réponses coupées par ce budget sont comptées à
part (`nb_tronquees_generation`, `nb_tronquees_jugement`).

## 8.a.3 Résultats

[À COMPLÉTER : tableau des moyennes des deux configurations sur 100 questions, d'après
eval/results/generation_<date>_<commit>.json]

[À COMPLÉTER : vérification manuelle des citations sur l'échantillon de 30 réponses
(eval/results/generation_*_echantillon.csv, colonnes verdict_humain et commentaire) et accord avec le juge]

## 8.a.4 Analyse d'erreurs

[À COMPLÉTER : catégories d'erreurs relevées sur les réponses (abstention à tort, citation hors sujet, niveau
d'interaction faux, réponse sans citation), avec deux ou trois exemples chacune]

## 8.a.5 Limites

- Le juge est le même modèle que le générateur et peut favoriser ses propres formulations ; l'échantillon
  vérifié à la main sert à mesurer cet écart.
- Le juge ne voit que les passages cités, limités à 9 000 caractères (limite de requête de Groq) : une
  affirmation soutenue par la partie coupée d'un passage peut être comptée comme non soutenue.
- 100 questions sur 150, prises à tour de rôle par type : les écarts de quelques points ne sont pas
  significatifs.
- Le budget de sortie réduit (limite de l'offre gratuite) peut couper des réponses longues : elles ne sont
  pas jugées, ce qui peut favoriser la configuration aux réponses les plus courtes.
- Les questions IG et EI n'ont pas de réponse de référence : leur exactitude n'est jugée qu'à travers la
  fidélité et la pertinence.
