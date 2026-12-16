# Agent LangGraph

Code : `agent/` (graphe, état, nœuds, prompts, accès au LLM) et `rag/citations.py` (contrôle des citations).

## Graphe

```
router ──► retrieve ──► grade_evidence ──► generate ──► verify_citations ──► finaliser ──► FIN
  │                          │               ▲               │
  │                          │               └── à corriger ─┤ (au plus 2 régénérations)
  └── hors sujet /           └── preuves                     │
      personnalisé               insuffisantes ──► abstain ◄─┘ citations toujours invalides
```

| Nœud | Rôle | LLM |
|---|---|---|
| `router` | type de question (`info_generale`, `interaction`, `effets_indesirables`, `hors_sujet`), demande personnalisée (dosage pour soi, diagnostic), DCI des médicaments cités ; les molécules sont ensuite reconnues de façon déterministe avec `cibles_de` | oui (sortie structurée) |
| `retrieve` | une recherche par molécule (filtre `molecules`), rubrique 4.8/4 pour les effets indésirables, 4.5/2 pour les interactions ; fusion alternée et déduplication par `chunk_id` et `text_hash` | non |
| `check_interaction` | questions d'interaction avec au moins deux molécules : ajoute en tête l'entrée du thésaurus ANSM qui fixe le niveau de chaque paire (passage citable, page du PDF), puis les passages des notices qui nomment l'autre médicament ; en cas de panne de l'outil, les passages de `retrieve` sont gardés | non |
| `grade_evidence` | seuil de score optionnel (pour le futur reranker), puis le LLM garde les passages pertinents et dit s'ils suffisent | oui |
| `generate` | réponse en français, chaque phrase citée `[n]`, uniquement à partir des passages retenus | oui |
| `verify_citations` | contrôle structurel (numéros valides, aucune phrase sans citation), puis contrôle du contenu par le LLM ; en cas d'échec, le problème est renvoyé à `generate` | oui, si le contrôle structurel passe |
| `abstain` | message selon la raison : hors sujet, demande personnalisée, information absente des notices (+ suggestions), service indisponible | non |
| `finaliser` | ajoute l'avertissement « ne remplace pas l'avis d'un médecin ou d'un pharmacien » | non |

Raisons d'abstention (`etat["abstention"]`) : `hors_sujet`, `personnalise`, `aucun_passage`,
`preuves_insuffisantes`, `citations_invalides`, `erreur_llm`. Elles serviront au benchmark de l'abstention.

### Questions d'interaction

`retrieve ──► check_interaction ──► grade_evidence` (code : `agent/nodes/check_interaction.py`). L'outil est injecté
comme le retriever : `construire_graphe(llm, retriever, outil_interaction=...)`. L'API et la ligne de commande
l'appellent directement, ou par le protocole MCP (`RetrieverMCP.check_interaction`) quand l'agent est branché sur
le serveur MCP. Tests sans PDF ni index : `tests/test_agent_interaction.py`. Vérifié sur le
vrai corpus et le vrai thésaurus avec un LLM factice (ibuprofène + warfarine : « déconseillée ») ; reste à vérifier
avec le vrai LLM.

## Sortie

`repondre(graphe, question)` renvoie l'état final ; les champs utiles à l'API et à l'interface :

- `reponse` : texte avec citations `[n]` ;
- `sources` : une entrée par numéro cité : `numero`, `chunk_id`, `reference`, `extrait`, `drug_name`,
  `source`, `doc_type`, `section`, `page`, `url` ; une entrée du thésaurus a aussi `niveau`, `libelle_niveau` et
  `paire` (« ibuprofène et warfarine »), que le chat affiche au-dessus de la réponse ;
- `abstention` : `None` ou la raison.

## Lancer

```bash
# Remplir GROQ_API_KEY dans .env (voir .env.example)
python -m agent.graph "Quelle est la posologie du paracétamol chez l'adulte ?"          # BM25 (défaut)
python -m agent.graph "..." --retriever dense      # Qdrant (docker compose up -d qdrant) + bge-m3
python -m agent.graph "Puis-je prendre de l'ibuprofène avec de la warfarine ?" --json
```

LLM : Groq (`openai/gpt-oss-120b` par défaut, `PHARMAVIGIL_MODELE` pour changer).
Le fichier `.env` à la racine est chargé automatiquement ; ses valeurs non vides passent avant les variables
exportées dans le terminal (un ancien `export GROQ_API_KEY=...` ne masque donc pas la clé du projet).
Autres fournisseurs : `--llm meta` (`MODEL_API_KEY`, Meta Model API) ou `--llm xai` (`XAI_API_KEY`, Grok).
En cas d'abstention `erreur_llm`, la commande affiche le détail (`HTTP 401` : clé invalide ; `HTTP 429` :
limite gratuite de Groq atteinte, réessayer après une minute).
Installer les dépendances avec `pip install -r requirements.txt`, puis renseigner `GROQ_API_KEY` dans `.env`.
Les sorties JSON sont validées par Pydantic ; les refus, réponses tronquées, sorties invalides et erreurs
API donnent une abstention `erreur_llm`.
Documentation API : https://console.groq.com/docs/structured-outputs

Tests sans réseau ni Qdrant (faux LLM, faux retriever) :
`pytest tests/test_agent.py tests/test_citations.py tests/test_llm.py`.

## Suite prévue

- remplacer `rag.dense.RetrieverDense` par le retriever hybride (dense + BM25 + RRF), puis par l'outil MCP
  `search_leaflets` (même protocole `rag.types.Retriever`) ;
- brancher `extract_side_effects` pour les questions d'effets indésirables ;
- seuil d'abstention sur le score du reranker (`construire_graphe(..., seuil_score=...)`) ;
- LLM local (Ollama) avec les deux méthodes du protocole `agent.llm.LLM`, pour le benchmark.

Le fournisseur par défaut est `groq` (`PHARMAVIGIL_FOURNISSEUR=groq` dans `.env`, ou `--llm groq`).
