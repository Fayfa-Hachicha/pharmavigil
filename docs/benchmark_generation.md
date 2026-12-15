# Benchmark de génération

Code : `eval/run_generation.py`, tests : `tests/test_run_generation.py`. Plan, section 8 : fidélité,
pertinence de la réponse, exactitude des citations, abstention ; comparaison RAG naïf contre agent LangGraph.
Métriques maison et LLM-juge, sans RAGAS.

## Lancer

```bash
python -m eval.run_generation --n 10                 # essai : 10 questions, les deux configurations
python -m eval.run_generation --n 100 --lot 20       # 20 réponses de plus ; relancer la même commande reprend
python -m eval.run_generation --n 100 --lot 0        # tout ce qui reste
```

Clé Groq dans `.env` (`GROQ_API_KEY`, ou `GROQ_API_KEY_1`, `_2`… pour la rotation, comme `eval/run_latency.py`).
Le dense utilise le cache local d'embeddings (`data/index/`), sans Qdrant.

**Reprise.** Chaque réponse jugée est ajoutée à `data/eval/generation_en_cours.jsonl` (non versionné). Une
(question, configuration) déjà faite n'est pas refaite. Une erreur HTTP 429 qui persiste après les relances
du client (quota) arrête le script proprement (code 2) : rien n'est enregistré pour la question en cours, et
la même commande reprend plus tard. Une autre erreur du LLM (HTTP 400, réponse tronquée) est enregistrée pour
la question (`erreur`, avec `etape_erreur` = `generation` ou `jugement`), exclue des moyennes et comptée dans
`nb_erreurs`.

**Budget de sortie.** L'offre gratuite de Groq refuse (HTTP 413) une requête dont l'entrée et le budget de
sortie demandé dépassent sa limite de 8 000 tokens par minute : à l'essai du 15/12/2026, avec 8 passages,
6 réponses sur 10 du RAG naïf et toutes les réponses de l'agent essayées (`grade_evidence`) ont été refusées.
`agent/llm.py` calcule donc le budget de sortie d'après la taille de l'entrée (limite moins entrée estimée,
au moins 1 000 tokens). Une réponse coupée par ce budget (`finish_reason = length`, raisonnement du modèle
compris) est marquée `tronquee` et comptée dans `nb_tronquees_generation` ou `nb_tronquees_jugement`.

**Sorties**, quand toutes les réponses sont là : `eval/results/generation_<date>_<commit>.json` et `.csv`
(format `{"meta", "configs": {nom: {"moyennes", "details"}}}` de la page Benchmarks), et
`…_echantillon.csv` : 30 réponses citées tirées au hasard (graine fixe), avec les passages cités, pour la
vérification manuelle demandée par le plan (colonnes `verdict_humain`, `commentaire` à remplir).

## Questions

Les `--n` premières questions du jeu gold prises à tour de rôle par type, dans l'ordre du fichier. Un type
épuisé est sauté. Avec `--n 100` et le jeu actuel (50 IG, 50 EI, 30 IN, 17 HC) : les 17 HC, puis environ 28
IG, 28 EI et 27 IN.

## Configurations

| nom | recherche | génération | contrôles |
|---|---|---|---|
| `rag_naif` | hybride (dense bge-m3 + BM25, RRF), 8 passages pour la question brute, sans filtre | un appel, prompt `agent.prompts.GENERATE` | aucun |
| `agent` | même retriever, filtres par molécule et rubrique (nœud retrieve) | graphe complet | router, grade_evidence, verify_citations, abstain |

## Métriques

Le juge reçoit la question, les passages cités par la réponse avec leur numéro d'origine (tous les passages
donnés au générateur si elle n'en cite aucun ; pour l'agent, les numéros désignent les passages retenus), la
réponse de référence quand il y en a une (questions IN, HC) et la réponse sans l'avertissement final. Les
passages envoyés au juge sont limités à 9 000 caractères en tout, chacun coupé à sa part
(`passages_juge_coupes` le signale) : sans cette limite, l'offre gratuite de Groq refuse la requête
(HTTP 413) dès que les passages sont de longues rubriques 4.8. Le juge n'est pas appelé quand l'agent
s'abstient explicitement.

| métrique | calcul |
|---|---|
| `fidelite` | affirmations soutenues par les passages / affirmations (juge), sur les réponses données |
| `pertinence` | note du juge (0, 1, 2) / 2, sur les questions répondables auxquelles une réponse est donnée |
| `exactitude_citations` | citations [n] dont le passage soutient la phrase / citations (juge) |
| `citations_valides` | citations qui renvoient à un passage fourni (`rag.citations.controler`, sans LLM) |
| `reponses_sans_citation` | part des réponses données sans aucune citation |
| `abstention_precision` | abstentions sur des questions non répondables / abstentions |
| `abstention_rappel` | questions non répondables où le système s'abstient / questions non répondables |
| `taux_fausses_abstentions` | questions répondables où le système s'abstient / questions répondables |
| `taux_fausses_abstentions_couverture_rcp` | idem, sans les questions IN dont les RCP de A ne citent pas B (voir [`gold_interactions.md`](gold_interactions.md)) |
| `exactitude_niveau_repondues` / `_toutes` | questions IN dont le niveau annoncé (juge) est le niveau attendu, parmi les réponses données / parmi toutes les IN |
| `latence_p50_s`, `latence_p95_s`, `tokens_par_question`, `tokens_juge_par_question` | mesures directes |

Abstention = abstention explicite de l'agent (nœud abstain), ou refus constaté par le juge (le RAG naïf
n'a pas de nœud d'abstention). Une métrique sans question pour la calculer vaut `null`.

## Limites

- Le juge est un LLM, par défaut le même modèle que le générateur (`--modele-juge` pour en changer) : il
  peut favoriser ses propres formulations. L'échantillon de 30 réponses vérifiées à la main sert à mesurer cet
  écart.
- Le quota gratuit de Groq (en-têtes x-ratelimit du 15/12/2026 : 100 requêtes par jour, 8 000 tokens par
  minute) limite le nombre de questions par jour : une question coûte 2 requêtes au RAG naïf (réponse,
  jugement) et 4 à 6 à l'agent (router, grade_evidence, generate, verify_citations, relances, jugement). Les
  réponses d'un même benchmark peuvent venir de plusieurs commits (`meta.commits_des_reponses`).
- Le budget de sortie réduit peut couper des réponses longues : elles sont comptées, pas jugées. Ordre de grandeur relevé pendant l'essai du
  15/12/2026 (RAG naïf, 3 questions) : 3 700 à 8 200 tokens par génération, 4 800 à 7 400 par jugement.
- Fidélité et exactitude des citations sont jugées sur les passages cités, éventuellement coupés : une
  affirmation soutenue par la partie coupée d'un passage peut être comptée comme non soutenue.
- Les questions IG et EI n'ont pas de réponse de référence : leur exactitude n'est jugée qu'à travers la
  fidélité aux passages et la pertinence.

## Résultats

[À COMPLÉTER : résultats du benchmark complet, après le lancement sur 100 questions]
