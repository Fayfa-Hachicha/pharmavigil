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
| `router` | type de question (`info_generale`, `interaction`, `effets_indesirables`, `hors_sujet`), demande personnalisée (dosage pour soi, diagnostic), DCI des médicaments cités ; les molécules sont ensuite reconnues de façon déterministe avec `cibles_de`, et les noms commerciaux du corpus avec `rag/marques.py` (le LLM avait pris Lixiana, édoxaban, pour du dabigatran) | oui (sortie structurée) |
| `retrieve` | une recherche par molécule (filtre `molecules`), rubrique 4.8/4 pour les effets indésirables, 4.5/2 pour les interactions ; fusion alternée et déduplication par `chunk_id` et `text_hash` | non |
| `check_interaction` | questions d'interaction avec au moins deux molécules : ajoute en tête l'entrée du thésaurus ANSM qui fixe le niveau de chaque paire (passage citable, page du PDF), puis les passages des notices qui nomment l'autre médicament ; en cas de panne de l'outil, les passages de `retrieve` sont gardés | non |
| `effets_indesirables` | questions sur les effets d'un médicament reconnu : ajoute en tête le tableau officiel du RCP, une ligne par fréquence (outil `extract_side_effects`) ; sans tableau, les passages d'origine de la rubrique passent devant ; en cas de panne de l'outil, les passages de `retrieve` sont gardés | non |
| `grade_evidence` | seuil de score optionnel (pour le futur reranker) ; passages entiers dans l'ordre du classement, jusqu'à 9 000 caractères au total (`MAX_CARACTERES`) ; puis le LLM garde les passages pertinents et dit s'ils suffisent | oui, sauf pour une paire présente dans le thésaurus |
| `generate` | réponse en français, chaque phrase citée `[n]`, uniquement à partir des passages retenus ; après un refus, le LLM reçoit sa réponse précédente et ne corrige que les phrases en cause | oui |
| `verify_citations` | contrôle structurel (numéros valides, aucune phrase sans citation), le niveau officiel doit être donné et cité si la paire est dans le thésaurus, pas de catégorie de fréquence absente des passages cités, ni d'effet donné avec la fréquence d'un autre (comparé à la liste officielle), puis contrôle du contenu par le LLM, qui ne reçoit que les passages cités ; en cas d'échec, le problème est renvoyé à `generate` | oui, si le contrôle structurel passe |
| `repli_officiel` | la rédaction a échoué (citations refusées, LLM indisponible) mais un outil a donné l'information (thésaurus, tableau des effets) : réponse avec le texte officiel, sans LLM ; aussi quand le niveau d'une interaction dépend de la dose ou de la situation (21 des 338 paires du thésaurus), car sa reformulation mélangeait les cas | non |
| `abstain` | message selon la raison : hors sujet, demande personnalisée, information absente des notices (+ suggestions), service indisponible | non |
| `finaliser` | ajoute l'avertissement « ne remplace pas l'avis d'un médecin ou d'un pharmacien » | non |

Raisons d'abstention (`etat["abstention"]`) : `hors_sujet`, `personnalise`, `aucun_passage`,
`preuves_insuffisantes`, `citations_invalides`, `erreur_llm`. Elles serviront au benchmark de l'abstention.

### Questions d'interaction

`retrieve ──► check_interaction ──► grade_evidence` (code : `agent/nodes/check_interaction.py`). L'outil est injecté
comme le retriever : `construire_graphe(llm, retriever, outil_interaction=...)`. L'API et la ligne de commande
l'appellent directement, ou par le protocole MCP (`RetrieverMCP.check_interaction`) quand l'agent est branché sur
le serveur MCP. Tests sans PDF ni index : `tests/test_agent_interaction.py`. Vérifié sur le
vrai corpus et le vrai thésaurus, et avec le vrai LLM (ibuprofène + warfarine : « déconseillée »).

Pour une paire présente dans le thésaurus, `grade_evidence` n'appelle pas le LLM et, si la rédaction échoue,
`repli_officiel` remplace l'abstention.

### Quota du LLM

Offre gratuite de Groq pour `gpt-oss-120b` : 8 000 tokens par minute, 200 000 par jour, 100 requêtes par jour. Une
requête qui dépasse à elle seule 8 000 tokens est refusée (HTTP 413). D'où `MAX_CARACTERES`, et un raisonnement court
(`EFFORT_AGENT = "low"`, modèles gpt-oss). Mesuré le 17 décembre 2026, une question à la fois, BM25, `gpt-oss-120b` :

| Question | Avant | Après |
|---|---|---|
| ibuprofène + warfarine | 13 743 et 20 916 tokens (35 s et 130 s) | 4 815 tokens (8 s) |
| effets indésirables de l'amoxicilline | échec, HTTP 413 | 9 916 tokens (79 s, dont l'attente du quota) |

Mesures faites juste avant les derniers réglages (niveau officiel obligatoire, 5 000 caractères au plus pour une
paire du thésaurus). Les durées dépendent surtout du quota déjà consommé dans la minute. Contrôle de `verify_citations` avec ce réglage :
six erreurs ajoutées exprès dans deux réponses (niveau, effet inversé, dose, intervalle, indication, conseil inventé), six détectées.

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

LLM : Groq (`openai/gpt-oss-120b` par défaut, `PHARMAVIGIL_MODELE` pour changer). Dans le chat, quand son quota est épuisé, `openai/gpt-oss-20b`
prend le relais jusqu'au délai annoncé par Groq (`PHARMAVIGIL_MODELE_SECOURS`, « aucun » pour le désactiver). Les benchmarks
n'utilisent qu'un seul modèle.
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
- seuil d'abstention sur le score du reranker (`construire_graphe(..., seuil_score=...)`) ;
- LLM local (Ollama) avec les deux méthodes du protocole `agent.llm.LLM`, pour le benchmark.

Le fournisseur par défaut est `groq` (`PHARMAVIGIL_FOURNISSEUR=groq` dans `.env`, ou `--llm groq`).
