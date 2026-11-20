# Journal de travail : tâches d'Anas, 20/11/2026

Travail fait avec l'assistant IA Claude (Claude Code), sur la branche `feat/api-side-effects`. Objectif :
terminer les tâches d'Anas du plan (section 6 et 7 de `Plan_projet_PharmaVigil.pdf`) et les points des
autres membres dont elles dépendent, en documentant chaque étape.

## 1. Corpus local régénéré

La copie locale des passages datait d'avant le découpage des rubriques 4.5 par entrée du thésaurus (13 589
passages en mode section au lieu de 16 317) et contenait 475 passages vides. Elle a été régénérée
(`python -m ingestion.rechunk`), puis les embeddings, le BM25 et les collections Qdrant reconstruits. Les
deux échecs de `test_rechunk` venaient de là. Les expériences de récupération et d'embeddings ont été
relancées (`retrieval_20261120-1040_6df0300`, `embeddings_20261120-1042_6df0300`) : chiffres mis à jour dans
`docs/experiences_embeddings.md` et `report/08b_experiences_cout_latence.md`, conclusions inchangées sauf
une : l'hybride à poids égaux n'aide plus sur les infos générales.

## 2. `check_interaction` (outil MCP, route, page)

Le plan confiait le parsing du thésaurus et le repli RAG à Fayfa ; son lecteur (`eval/thesaurus.py`) et ses
34 paires validées ont été réutilisés pour brancher l'outil, qui manquait aux tâches d'intégration d'Anas
(serveur MCP, API, interface) :

- `14f10cb` : le lecteur sépare la conduite à tenir du mécanisme ;
- `441e77c` : outil `check_interaction` (entrée la plus spécifique, 30 / 30 sur les paires validées) ;
- `6fbc735` : déclaration MCP et `GET /api/interactions` (remplace la réponse 501) ;
- `6df0300` : page Interactions du frontend.

Documentation : `docs/check_interaction.md` ; rapport : section 6.3 de `report/06_serveur_mcp.md`.
`mcp_server.demo_client --interaction A B` appelle l'outil par le protocole.

## 3. Classifieur de gravité

- `9259c9a` : étiquettes de gravité posées par Claude (passe à l'aveugle puis arbitrage), colonne
  `gravite_claude`, en attendant la relecture humaine ; acceptées par `classifier/predire.py`.
- `9a7e5ec` : option `--tokenizer` de `classifier/train.py` (la DLL de sentencepiece est bloquée par le
  contrôle d'applications de Windows sur la machine de test) ; l'évaluation mesure aussi la combinaison
  règles + modèle utilisée par l'application.

Résultats sur le jeu de test (195 effets, `classifier_20261120-1047_9a7e5ec`) :

| Méthode | F1 macro | rappel « grave » |
|---|---|---|
| règles seules | 0,43 | 0,41 |
| LLM zero-shot | 0,75 | 0,91 |
| distilcamembert fine-tuné | 0,70 | 0,78 |
| fine-tuné + règles (application) | 0,72 | 0,84 |

Documentation : `docs/classifier.md`, `docs/model_card_classifier.md`, `report/09_fine_tuning.md`.

## 4. Blocage du serveur MCP en stdio

Symptôme : par le transport stdio, `extract_side_effects` ne répondait jamais (le client attendait sans
erreur), alors que l'appel direct et le transport en mémoire des tests fonctionnaient. Cause : le classifieur
était chargé au premier appel, dans le thread de travail du serveur, et l'import de torch y bloquait sous
Windows (avec le retriever BM25, rien n'avait encore importé torch au démarrage). Correction :
`mcp_server.server.charger()` précharge le classifieur dans le thread principal, sortie standard redirigée
vers stderr. Test : `test_charger_precharge_le_classifieur`. Vérifié avec
`python -m mcp_server.demo_client --interaction ibuprofène warfarine` : `extract_side_effects` en 0,6 s,
`check_interaction` en 1,5 s.

## 5. Latence

Mesure relancée (`latency_20261120-1100_9a7e5ec`) mais non retenue comme référence : 6 questions sur 24 en
erreur HTTP 400 chez Groq et GPU partagé pendant la mesure (recherche avec reranker à 14,7 s). Elle figure
comme réplication dans la section 8.y du rapport ; le tableau du 17/11 reste la référence.

## 6. Documentation mise à jour

`report/03_architecture.md`, `report/06_serveur_mcp.md`, `report/12_deploiement.md`, `docs/api.md` et
`docs/mcp.md` ne présentent plus `check_interaction` comme « à venir » et donnent les nouveaux nombres de
tests.

## État en fin de journée

- `pytest` : 336 tests passent, 1 sauté (Qdrant non démarré) ; `ruff` propre ; `npm run build` réussit.
- `docker compose config` valide ; images non reconstruites localement (Docker Desktop arrêté), le job
  Docker de la CI les construit à chaque Pull Request.

## Reste à faire

- Relecture humaine des étiquettes `gravite_claude` (au moins un échantillon), puis réentraînement.
- Faire appeler `check_interaction` par l'agent pour les questions d'interaction.
- Relancer la mesure de latence quand le quota Groq et le GPU sont libres.
