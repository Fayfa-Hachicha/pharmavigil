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
2. **Thésaurus ANSM (septembre 2023)** : entrées qui relient la paire directement ou par une classe. Entrée
   retenue (`entree_retenue`) = la plus spécifique (substance + substance > substance + classe > classe +
   classe), puis la plus grave : une entrée qui nomme la substance précise une entrée de classe. Les niveaux
   des autres entrées restent en information dans `niveaux_possibles`. Pour une association, la paire la plus
   grave l'emporte. Aucune correction manuelle.
3. **Passages RCP** joints dans tous les cas : rubriques 4.5 des RCP de A qui citent B (nom, classe, sigle),
   et inversement, lus directement dans les payloads.
4. **Repli** quand le thésaurus ne relie pas la paire : niveau d'une entrée 4.5 structurée de RCP qui cite
   l'autre molécule ; sinon « aucune trouvée ».

## Évaluation (34 paires validées à la main)

`python -m eval.check_interaction` sur le commit e43814a
(`eval/results/check_interaction_20261215-0134_e43814a.json`) :

| groupe | n | niveau strict | niveau compatible | page retenue exacte | page attendue citée |
|---|---|---|---|---|---|
| réglage | 10 | 10 | 10 | 10 | 10 |
| test | 20 | 20 | 20 | 20 | 20 |
| sans interaction | 4 | 4 | 4 | | |
| noms commerciaux | 16 | 16 | 16 | 11 / 12 | 12 / 12 |
| cas d'erreur | 7 | 7 / 7 | | | |

Avec la règle « le plus grave d'abord » (commit fcd3ee4, résultat `check_interaction_20261215-0106_fcd3ee4.json`),
P06 (ramipril + spironolactone, et Triatec + Aldactone) était le seul écart : « association déconseillée »
(IEC + épargneurs de potassium, p. 132) au lieu de « précaution d'emploi » (IEC + spironolactone, p. 133,
niveau corrigé à la main lors de la validation). La règle « entrée la plus spécifique d'abord » le corrige
sans changer aucune autre paire. Seul écart de page restant : Xarelto + Zeclar (P15) cite l'entrée miroir de
même niveau p. 218 au lieu de p. 142 (départage par le côté du sujet quand on inverse A et B).
**Mesure non indépendante** : les niveaux attendus ont été construits avec une règle voisine (le plus grave),
puis validés dans le PDF. Elle vérifie surtout la lecture du thésaurus, la résolution des noms et
l'orchestration.

## Limites

- Thésaurus de septembre 2023, plus mis à jour depuis : les RCP font référence pour les interactions récentes.
- Le niveau dépend parfois de la dose (« CI - ASDEC - APEC ») : l'outil donne le plus grave de l'entrée
  retenue et liste les autres dans `niveaux_possibles` ; il ne connaît pas la dose du patient.
- Une entrée plus spécifique mais moins grave l'emporte (P06) : le niveau plus grave d'une entrée de classe
  reste affiché dans `niveaux_possibles`, à lire avec la conduite à tenir.
- Seule la rubrique 4.5 des RCP est citée (pas 4.3 / 4.4 ni les notices patient).
- L'agent LangGraph n'appelle pas encore l'outil : il répond aux questions d'interaction avec
  `search_leaflets` (rubrique 4.5) ; la page Interactions et les clients MCP l'utilisent directement.
