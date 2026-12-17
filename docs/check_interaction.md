# Outil MCP `check_interaction`

Code : `mcp_server/tools/check_interaction.py` (logique), déclaré dans `mcp_server/server.py`, exposé par
`GET /api/interactions` (`api/main.py`) et affiché par la page Interactions (`frontend/src/pages/
InteractionsPage.tsx`). Tests : `tests/test_check_interaction.py`.

Plan, section 6 : tâche de Fayfa (parsing du thésaurus ANSM + repli RAG). Fayfa avait écrit le lecteur du
thésaurus (`eval/thesaurus.py`), le découpage des rubriques 4.5 par entrée et le jeu de 34 paires validées
(`eval/interaction_pairs.json`, voir [`interaction_chunks.md`](interaction_chunks.md)). L'outil, la route et
la page ont été réalisés le 20/11/2026 dans le cadre des tâches d'Anas (serveur MCP, API, intégration), avec
l'assistant IA Claude, en réutilisant ce travail.

```bash
curl "http://localhost:8000/api/interactions?drug_a=ibuprofène&drug_b=warfarine"
python -m mcp_server.demo_client --interaction ibuprofène warfarine    # par le protocole MCP
```

## Entrée et sortie

| Paramètre | Exemple | |
|---|---|---|
| `drug_a`, `drug_b` | « warfarine », « Coumadine », « aspirine » | substance (DCI) ou nom commercial ; résolus en molécules du corpus |

Sortie (`ResultatInteraction`) :

| Champ | Contenu |
|---|---|
| `niveau` | `contre-indiquée`, `déconseillée`, `précaution d'emploi`, `à prendre en compte`, ou `aucune trouvée` |
| `libelle_niveau` | libellé pour l'affichage (« Association déconseillée ») |
| `methode` | `thesaurus` (niveau lu dans le thésaurus), `notices` (paire absente du thésaurus, niveau lu dans les rubriques 4.5), `aucune` |
| `mecanisme`, `conduite` | colonnes gauche et droite de l'entrée retenue du thésaurus |
| `entrees_thesaurus` | toutes les entrées qui relient la paire (sujet, partenaire, niveaux, conduite, mécanisme, page du PDF) |
| `passages` | jusqu'à 3 passages par côté (RCP / notices de A qui nomment B, puis l'inverse), avec métadonnées de citation et `extrait` centré sur la phrase qui nomme l'autre médicament |
| `sources`, `avertissement`, `message` | références lisibles ; rappel « pas un avis médical » ; explication quand rien n'est trouvé |

« aucune trouvée » n'affirme pas l'absence d'interaction : le message le dit.

## Méthode

1. **Noms → molécules** : `filtre_medicament` (même résolution que `search_leaflets`) ; une spécialité à
   plusieurs substances donne plusieurs molécules, et la paire la plus grave l'emporte.
2. **Thésaurus ANSM (septembre 2023)** : `eval/thesaurus.py` lit le PDF (1 s, une fois par processus) ;
   `interactions(a, b)` trouve les entrées qui relient la paire directement ou par une classe (« ANTICOAGULANTS
   ORAUX + ANTI-INFLAMMATOIRES NON STÉROÏDIENS »). Le lecteur sépare maintenant la conduite à tenir (colonne de
   droite) du mécanisme (colonne de gauche), selon la position du texte dans la page.
3. **Entrée retenue : la plus spécifique**, puis la plus grave. Une entrée substance + substance précise une
   entrée de classe : pour ramipril + spironolactone, « IEC + SPIRONOLACTONE » (précaution d'emploi) l'emporte
   sur « IEC + DIURÉTIQUES ÉPARGNEURS DE POTASSIUM » (déconseillée). Sur les 30 paires validées à la main par
   Fayfa, cette règle donne **30 niveaux justes sur 30** ; la règle « la plus grave d'abord »
   (`interaction_retenue`, utilisée pour construire le jeu) en donne 29 (P06 avait été corrigée à la main).
   Ce contrôle est un test (`test_paires_validees_a_la_main`, sauté si le PDF manque).
4. **Passages des notices** (sources, et repli quand la paire n'est pas dans le thésaurus) : rubriques 4.5,
   4.3 et 4.4 des documents de A qui nomment B par son nom, une classe de B présente dans les entrées du
   thésaurus pour cette paire, un sigle usuel (AINS, AVK, IEC, ISRS, ARA II) ou un terme de RCP (motifs du
   benchmark des interactions, `eval/interactions.py`). Sélection exacte, sans similarité vectorielle.
   Ordre : entrée 4.5 qui nomme le partenaire, même niveau que le thésaurus, rubrique 4.5 > 4.3 > 4.4, RCP
   avant notice, substance seule avant association, ANSM avant EMA. Les passages au texte identique
   (génériques) ne sont gardés qu'une fois.
5. **Sans thésaurus** (PDF absent de `data/sources/`) : niveau lu dans les champs `niveau` des passages 4.5
   découpés par entrée, avec un message qui le signale.

## Exemples (corpus du 20/11/2026)

| Paire | Niveau | Méthode | Entrée retenue |
|---|---|---|---|
| ibuprofène + warfarine | déconseillée | thésaurus | AINS + anticoagulants oraux, p. 21 et 24 |
| Coumadine + aspirine | contre-indiquée | thésaurus | anticoagulants oraux + acide acétylsalicylique (selon la dose) |
| simvastatine + clarithromycine | contre-indiquée | thésaurus | inhibiteurs puissants du CYP3A4 + simvastatine, p. 142 |
| paracétamol + warfarine | précaution d'emploi | thésaurus | antivitamines K + paracétamol |
| ramipril + spironolactone | précaution d'emploi | thésaurus | IEC + spironolactone |
| fluconazole + dompéridone | contre-indiquée | thésaurus | |
| paracétamol + amoxicilline | aucune trouvée | aucune | |

Un appel prend 0,1 à 0,4 s après le premier (2,8 s avec la lecture du PDF).

## Limites

- Thésaurus de septembre 2023 : les interactions plus récentes manquent.
- Le niveau dépend parfois de la dose (« CI - ASDEC - APEC ») : l'outil donne le plus grave et la conduite
  détaille les doses ; il ne connaît pas la dose du patient.
- Les passages des notices peuvent citer une entrée voisine de la même classe (par exemple les AINS
  pyrazolés pour un autre AINS) : ils sont classés après ceux du même niveau que le thésaurus.
- L'agent LangGraph appelle l'outil pour les questions qui citent au moins deux molécules du corpus (nœud
  `check_interaction`, voir [`agent.md`](agent.md)) ; l'effet sur la qualité des réponses n'est pas encore mesuré.
