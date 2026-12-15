# Outil MCP `check_interaction`

Logique : `interactions/` (`check.py`, `noms.py`, `thesaurus.py`, `termes.py`), indépendante de MCP.
Lecture du thésaurus : `ingestion/thesaurus.py`, `ingestion/ingest_thesaurus.py`. Enveloppe MCP :
`mcp_server/tools/check_interaction.py`, déclarée dans `mcp_server/server.py`, exposée par
`GET /api/interactions` (`api/main.py`) et affichée par la page Interactions
(`frontend/src/pages/InteractionsPage.tsx`). Tests : `tests/test_interactions_check.py`, `tests/test_noms.py`,
`tests/test_thesaurus.py`, et les tests d'intégration de `tests/test_api.py` et `tests/test_mcp_server.py`.
Évaluation : `eval/check_interaction.py`.

Plan, section 6 : tâche de Fayfa (parsing du thésaurus ANSM + repli RAG). Le module `interactions/` est
celui de Fayfa. La route, la page et l'enregistrement MCP viennent du travail d'Anas (20/11/2026), qui
appelaient une première version de l'outil ; ils appellent désormais `interactions/check.py`.

## Préparer les données

```bash
python -m ingestion.ingest_thesaurus      # PDF du thésaurus (data/sources/ansm/interactions/) -> data/processed/thesaurus.json
```

La résolution des noms commerciaux lit aussi la base publique des médicaments de l'ANSM (fichiers SA et FT
dans `data/sources/`, voir [`SOURCES.md`](../SOURCES.md)).

```bash
curl "http://localhost:8000/api/interactions?drug_a=ibuprofène&drug_b=warfarine"
python -m mcp_server.demo_client --interaction ibuprofène warfarine    # par le protocole MCP
```

## Entrée et sortie

| Paramètre | Exemple | |
|---|---|---|
| `drug_a`, `drug_b` | « warfarine », « Coumadine », « Kardégic » | substance (DCI) ou nom commercial |

Sortie (`ResultatInteraction`) :

| Champ | Contenu |
|---|---|
| `niveau` | `contre-indication`, `association déconseillée`, `précaution d'emploi`, `à prendre en compte`, ou `aucune trouvée` |
| `niveaux_possibles` | autres niveaux donnés par les entrées de la paire (selon la dose ou le contexte), du plus grave au moins grave |
| `source` | `thesaurus` (niveau lu dans le thésaurus), `rcp` (paire absente du thésaurus, niveau lu dans une entrée 4.5 de RCP), `aucune` |
| `mecanisme`, `conduite_a_tenir` | colonnes gauche et droite de l'entrée retenue du thésaurus |
| `paire_retenue` | paire de molécules qui fixe le niveau (utile pour une association) |
| `entrees_thesaurus` | entrées qui relient la paire (sujet, partenaire, niveaux, page du PDF, entrée retenue) |
| `passages` | jusqu'à 3 passages 4.5 de RCP par sens (RCP de A qui citent B, puis l'inverse), nom direct d'abord, avec un extrait |
| `url_thesaurus`, `avertissement`, `message` | lien vers le thésaurus ; rappel « pas un avis médical » ; explication (association, molécule hors corpus, repli) |

Erreurs (message renvoyé par MCP, HTTP 400 pour l'API) : nom inconnu, médicament hors du périmètre du corpus,
nom ambigu (plusieurs compositions). « aucune trouvée » n'affirme pas l'absence d'interaction : le message
le dit.

## Méthode

1. **Noms → molécules** (`interactions/noms.py`) : DCI, noms commerciaux du corpus et de la base publique
   ANSM. Une molécule absente du corpus mais présente dans l'index des substances du thésaurus est acceptée
   (`hors_corpus`) : réponse du thésaurus et RCP de l'autre médicament.
2. **Thésaurus ANSM (septembre 2023)** : entrées qui relient la paire directement ou par une classe. Niveau
   d'une paire = le plus grave de ces entrées (`interaction_retenue`) ; pour une association, la paire la
   plus grave l'emporte. Aucune correction manuelle.
3. **Passages RCP** joints dans tous les cas : rubriques 4.5 des RCP de A qui citent B (nom, classe, sigle),
   et inversement, lus directement dans les payloads.
4. **Repli** quand le thésaurus ne relie pas la paire : niveau d'une entrée 4.5 structurée de RCP qui cite
   l'autre molécule ; sinon « aucune trouvée ».

## Évaluation (34 paires validées à la main)

`python -m eval.check_interaction` sur le commit fcd3ee4
(`eval/results/check_interaction_20261215-0106_fcd3ee4.json`) :

| groupe | n | niveau strict | niveau compatible | page retenue exacte | page attendue citée |
|---|---|---|---|---|---|
| réglage | 10 | 9 | 10 | 9 | 10 |
| test | 20 | 20 | 20 | 20 | 20 |
| sans interaction | 4 | 4 | 4 | | |
| noms commerciaux | 16 | 15 | 16 | 10 / 12 | 12 / 12 |
| cas d'erreur | 7 | 7 / 7 | | | |

Le seul écart strict est P06 (ramipril + spironolactone, et Triatec + Aldactone) : l'outil donne
« association déconseillée » (entrée IEC + épargneurs de potassium, p. 132) avec « précaution d'emploi » dans
`niveaux_possibles` ; le niveau attendu « précaution d'emploi » (entrée IEC + spironolactone, p. 133) avait
été corrigé à la main lors de la validation. **Mesure non indépendante** : les niveaux attendus ont été
construits avec la même règle, puis validés dans le PDF. Elle vérifie surtout la lecture du thésaurus, la
résolution des noms et l'orchestration.

## Limites

- Thésaurus de septembre 2023, plus mis à jour depuis : les RCP font référence pour les interactions récentes.
- Le niveau dépend parfois de la dose (« CI - ASDEC - APEC ») : l'outil donne le plus grave et liste les
  autres dans `niveaux_possibles` ; il ne connaît pas la dose du patient.
- Seule la rubrique 4.5 des RCP est citée (pas 4.3 / 4.4 ni les notices patient).
- L'agent LangGraph n'appelle pas encore l'outil : il répond aux questions d'interaction avec
  `search_leaflets` (rubrique 4.5) ; la page Interactions et les clients MCP l'utilisent directement.
