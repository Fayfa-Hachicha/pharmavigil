# 8 (partie Anas). Expériences d'embeddings, reranker, coûts et latence

*Brouillon du 17/11/2026, récupération mesurée à nouveau le 20/11/2026 sur le corpus régénéré (encadré
ci-dessous). Tableaux complets : `docs/experiences_embeddings.md` et `docs/api.md` ; fichiers de
résultats dans `eval/results/` (préfixes `embeddings_`, `retrieval_`, `latency_` ; LLM local :
`latency_20261117-1730_113a18b.json`), affichés par la page
Benchmarks.*

## 8.x Modèle d'embeddings et taille des passages

**Protocole.** 100 questions gold répondables (50 infos générales, 50 effets indésirables), sans filtre, 10
passages par question. Deux modèles (`BAAI/bge-m3`, `intfloat/multilingual-e5-base`), trois tailles de
passage (une rubrique entière, 512 tokens, 1024 tokens), trois retrievers (BM25, dense, hybride RRF). Un
passage est pertinent s'il concerne la bonne molécule et la bonne rubrique.

> **Correction du 20/11/2026.** Les mesures du 17/11 avaient été faites sur une copie locale des passages
> antérieure au découpage des rubriques 4.5 par entrée du thésaurus (13 589 passages en mode section au lieu
> de 16 317) et qui contenait encore 475 passages vides (« [à compléter ultérieurement par le titulaire] »),
> que le code retire depuis le 12/11. Les passages ont été régénérés (`python -m ingestion.rechunk`), les
> embeddings, le BM25 et les collections Qdrant reconstruits, puis les deux expériences relancées
> (`embeddings_20261120-1042_6df0300`, `retrieval_20261120-1040_6df0300`). Les conclusions ne changent pas ;
> les tableaux ci-dessous donnent les nouveaux chiffres.

| Passages | Retriever | hit@5 | MRR | tokens pour 5 passages |
|---|---|---|---|---|
| section | BM25 | 0,68 | 0,56 | 2 888 |
| section | bge-m3 dense | 0,87 | 0,79 | 3 359 |
| section | bge-m3 hybride | 0,85 | 0,72 | 3 122 |
| section | e5-base dense | 0,86 | 0,71 | 2 835 |
| 512 | bge-m3 dense | 0,89 | 0,76 | 1 895 |
| 512 | e5-base dense | 0,86 | 0,76 | 1 754 |
| 1024 | bge-m3 dense | 0,86 | 0,78 | 3 934 |
| 1024 | bge-m3 hybride | 0,89 | 0,77 | 3 818 |

**Ce que montrent les chiffres.**

1. *Le dense est indispensable* : hit@5 de 0,86 à 0,89 contre 0,68 à 0,72 pour le BM25 seul.
2. *L'hybride à poids égaux n'est pas un gain.* Il ne change presque rien sur les infos générales (MRR
   0,80 → 0,81 en mode section ; le gain était de 0,79 → 0,87 sur l'ancienne copie du corpus) et dégrade les
   effets indésirables (0,78 → 0,64), où le BM25 est faible (MRR 0,43). C'est le résultat le moins attendu :
   la fusion suppose que les deux retrievers sont de qualité comparable.
3. *Les deux modèles sont proches* ; bge-m3 est devant sur les rubriques entières, qu'il lit en totalité
   (1024 tokens contre 512 pour e5). e5-base encode 3 à 5 fois plus vite (104 contre 21 à 33 passages par
   seconde sur RTX 2050) et son index est 25 % plus petit.
4. *La taille des passages change peu le classement mais divise le contexte par 1,8* entre les modes section
   et 512, ce qui se répercute directement sur le nombre de tokens envoyés au LLM.

**Reranker.** Un cross-encoder (`BAAI/bge-reranker-v2-m3`) reclasse les 30 premiers candidats de l'hybride.

| Mode section, bge-m3 | hit@5 | recall@5 | MRR | MRR effets indésirables | s/question |
|---|---|---|---|---|---|
| hybride | 0,85 | 0,56 | 0,72 | 0,64 | 0,04 |
| hybride + reranker | 0,91 | 0,68 | 0,84 | 0,82 | 1,01 |

Le reranker est la meilleure amélioration mesurée : il corrige la faiblesse de l'hybride sur les effets
indésirables sans rien perdre ailleurs. Son prix est le temps de calcul.

**Décisions.** bge-m3 est conservé. Le reranker est disponible en option (`hybride+reranker`) et recommandé
quand un GPU est présent. Les passages de 512 tokens sont retenus pour les mesures de latence (voir
ci-dessous) et proposés pour le benchmark de génération.

**Limites.** 100 questions : un écart inférieur à 0,03 n'est pas significatif. Le critère de pertinence
(molécule + rubrique) est large ; 34 des 50 questions sur les effets indésirables portent maintenant des
termes de preuve (`termes_preuve`) qui permettront une mesure plus stricte. Le jeu gold est encore au statut
brouillon.

## 8.y Latence et coût de l'agent

**Protocole.** `eval/run_latency.py` exécute le graphe en flux et relève, par question : durée totale, durée
de chaque nœud, nombre d'appels au LLM, tokens d'entrée et de sortie (champ `usage` de l'API), abstention.
Mesure du 17/11/2026 : 8 questions par configuration, passages de 512 tokens, LLM `openai/gpt-oss-20b` chez
Groq (offre gratuite), retrievers sur GPU.

| Retriever | p50 | p95 | appels LLM | tokens (entrée / sortie) | temps de recherche | abstentions |
|---|---|---|---|---|---|---|
| BM25 | 16,4 s | 62,8 s | 5,0 | 11 059 / 3 744 | 0,10 s | 4 / 8 |
| hybride | 28,4 s | 63,6 s | 5,1 | 11 965 / 4 029 | 0,19 s | 1 / 8 |
| hybride + reranker | 23,8 s | 56,4 s | 4,8 | 12 167 / 3 454 | 5,30 s | 2 / 8 |

**Où part le temps.** Le LLM représente presque toute la latence : `grade_evidence`, `generate` et
`verify_citations` prennent chacun 3 à 12 s en moyenne, contre 0,1 à 0,2 s pour la recherche. Une question
demande 4 à 7 appels : le routage, le tri des preuves, la rédaction, la vérification, et une ou deux boucles
de correction quand une citation est jugée invalide. Le reranker ajoute 5 s par question dans l'agent
(plusieurs recherches par question, 30 candidats chacune, GPU de 4 Go partagé), ce qui reste inférieur au
temps d'un seul appel au LLM.

**Coût.** Une question consomme environ 12 000 tokens d'entrée et 3 700 de sortie. L'offre utilisée étant
gratuite, aucun coût en dollars n'est rapporté ; le runner le calcule à partir d'un tarif
(`--prix-entree`, `--prix-sortie`, en dollars par million de tokens) : coût ≈ (12 000 × prix d'entrée +
3 700 × prix de sortie) / 10⁶. La vérification des citations est le poste le plus cher : elle relit les
passages, et chaque correction relance deux appels.

**La contrainte du quota a pesé sur l'architecture de mesure.** Les modèles disponibles sont limités à
8 000 tokens par minute et par clé. Avec des rubriques entières (3 400 tokens pour cinq passages), une
requête dépassait à elle seule cette limite : 17 questions sur 24 échouaient. Passer aux passages de 512
tokens a rendu la mesure possible, ce qui illustre concrètement le lien entre taille des passages et coût.
Avec le modèle `gpt-oss-120b` et le BM25, même protocole : p50 de 17,0 s, 11 783 / 4 120 tokens, 1 abstention
sur 8 ; le quota journalier n'a pas permis de mesurer les deux autres configurations avec ce modèle.

> **Réplication du 20/11/2026** (`latency_20261120-1100_9a7e5ec`, corpus régénéré, même protocole). Elle
> n'est pas retenue comme référence : 6 des 24 questions (2 par configuration) ont échoué sur une erreur
> HTTP 400 de Groq (`erreur_llm`), et le GPU était partagé avec un autre calcul pendant la mesure, ce qui
> a porté la recherche avec reranker à 14,7 s par question (5,3 s le 17/11). Sur les questions abouties,
> elle confirme l'ordre de grandeur : p50 de 27 à 30 s, 4,1 à 4,3 appels au LLM, 8 700 à 9 700 tokens
> d'entrée et 2 600 à 2 800 de sortie, et le tri des preuves et la rédaction comme postes dominants. Hors
> erreurs de l'API, l'hybride et l'hybride + reranker n'ont eu aucune abstention, le BM25 deux
> (preuves insuffisantes, citations invalides), ce qui va dans le sens du 17/11.

**Limites.** Huit questions par configuration : le p95 est en pratique le maximum, et les écarts
d'abstention (4, 1 et 2 sur 8) sont des indications. Les latences incluent les attentes imposées par le
quota : elles décrivent le système sous cette offre, pas la vitesse du modèle.

## 8.y bis LLM par API contre LLM local

**Protocole.** Mêmes 8 questions, passages de 512 tokens, retriever BM25 (la configuration mesurée avec les
deux modèles de Groq). LLM local : `qwen2.5:3b` (quantifié en 4 bits) servi par Ollama sur la machine de
test, entièrement sur le GPU (RTX 2050, 4 Go ; 2,3 Go occupés), fenêtre de contexte portée à 8 192 tokens
(`eval/Modelfile.qwen2.5-3b` ; par défaut Ollama ouvre 4 096 tokens et tronquerait les appels de
vérification). Le client local (`eval/llm_local.py`) réutilise les prompts, les schémas de sortie et les
contrôles de l'agent : seul le serveur change. Seul le BM25 a été mesuré : l'hybride et le reranker
auraient chargé bge-m3 sur le même GPU de 4 Go, déjà occupé à 90 %.

| LLM (BM25, 512 tokens) | p50 | p95 | appels LLM | tokens (entrée / sortie) | réponses citées | coût |
|---|---|---|---|---|---|---|
| `gpt-oss-120b`, Groq | 17,0 s | 53,8 s | 4,9 | 11 783 / 4 120 | 7 / 8 | gratuit (quota) |
| `gpt-oss-20b`, Groq | 16,4 s | 62,8 s | 5,0 | 11 059 / 3 744 | 4 / 8 | gratuit (quota) |
| `qwen2.5:3b`, Ollama local | 6,6 s | 17,0 s | 4,6 | 9 755 / 384 | **0 / 8** | électricité du poste |

**Le local est plus rapide, mais inutilisable pour la génération.** Sans quota, la latence baisse de
moitié et le p95 de deux tiers ; le modèle écrit aussi dix fois moins de tokens (pas de raisonnement
interne, réponses courtes). Mais l'agent s'est abstenu sur les 8 questions : 7 « citations invalides » et
une question sur le surdosage classée hors sujet par le routeur. Une trace sur la question « combien de
comprimés de Doliprane 1000 mg par jour au maximum ? » montre la cause : le modèle n'écrit jamais les
marqueurs `[n]`, même après les deux retours du vérificateur, et sa réponse est fausse (« 6 comprimés »
pour une dose de 3 g par jour). Le routage et le tri des preuves, eux, sont corrects et prennent 1 à 2 s.

**Ce que la mesure montre sur l'architecture.** Le contrôle structurel des citations (`rag.citations`,
sans LLM) a bloqué une réponse fausse dans tous les cas : un modèle faible produit des abstentions, pas
des erreurs affichées. C'est le comportement voulu pour un outil de pharmacovigilance. Pour un usage
local, le choix réaliste est mixte : petit modèle local pour le routage et le tri des preuves (deux
appels sur cinq, peu de tokens de sortie), modèle plus capable par API pour la rédaction et la
vérification. Un modèle de 7 à 8 milliards de paramètres ne tient pas entier dans 4 Go de mémoire
graphique ; il n'a pas été mesuré.

**Coût.** Le coût marginal local est nul en dollars ; il se paie en matériel (un GPU de 4 Go suffit au
modèle de 3B, pas à la fois au modèle et au retriever dense) et en qualité. Côté API, le coût par question
reste la formule ci-dessus, avec environ 12 000 tokens d'entrée.

**Limites.** 8 questions, une configuration de retriever, un seul petit modèle local ; les prompts sont
ceux écrits pour `gpt-oss`, sans adaptation au petit modèle (des exemples de citation dans le prompt
pourraient changer le résultat).

## 8.z Pistes

- Réduire le nombre d'appels : fusionner le tri des preuves et la vérification quand le score du reranker
  est élevé (il donne une probabilité de pertinence utilisable comme seuil).
- Donner moins de poids au BM25 pour les questions d'effets indésirables, ou n'utiliser que le dense.
- Reranker sur CPU : mesuré le 17/11/2026 (10 questions, 30 candidats BM25 de 512 tokens, 6 fils), **26,6 s
  par recherche** en médiane contre 0,88 s sur la RTX 2050, soit 30 fois plus lent. Il reste désactivé dans
  l'image Docker (torch CPU) ; pour l'activer sans GPU, il faudrait reclasser moins de candidats (10) et
  couper les paires à 256 tokens, à mesurer.
- Configuration mixte : LLM local pour `router` et `grade_evidence`, LLM par API pour `generate` et
  `verify_citations` (demande que `construire_graphe` accepte un LLM par nœud ; aujourd'hui il en reçoit un
  seul).
