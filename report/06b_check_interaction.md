# 6.b Outil MCP `check_interaction`

*Section rédigée par Fayfa. Brouillon du 15/12/2026. Le serveur MCP, son transport et ses tests sont décrits
par Anas (section 6) ; détails techniques : [`docs/check_interaction.md`](../docs/check_interaction.md).*

## 6.b.1 Rôle

Répondre à « puis-je associer A et B ? » par le **niveau officiel** du thésaurus des interactions de l'ANSM
(contre-indication, association déconseillée, précaution d'emploi, à prendre en compte), avec la page du
thésaurus, la conduite à tenir et les passages 4.5 des RCP des deux médicaments. Le RAG seul est fragile sur
ce type de question (section 4.a : vocabulaire de classe) ; une table de référence structurée est plus sûre
qu'une génération libre pour un niveau de gravité.

Le même code (`interactions/check.py`, indépendant de MCP) sert l'outil MCP, la route
`GET /api/interactions` et la page Interactions de l'interface.

## 6.b.2 Méthode

1. **Résolution des noms** (`interactions/noms.py`) : DCI, noms commerciaux du corpus et de la base publique
   ANSM (substances actives et fractions thérapeutiques), associations (une spécialité à plusieurs substances
   donne plusieurs molécules). Erreurs explicites plutôt qu'une réponse au hasard : nom inconnu, médicament
   hors du périmètre, nom ambigu (plusieurs compositions possibles), même substance des deux côtés. Une
   molécule absente du corpus mais présente dans le thésaurus (aténolol, prednisone…) est acceptée, avec un
   message « Hors corpus ».
2. **Thésaurus** : entrées qui relient la paire directement ou par une classe (index des substances et des
   classes). L'entrée retenue est la **plus spécifique** (substance + substance > substance + classe > classe
   + classe), puis la plus grave (`entree_retenue`) : une entrée qui nomme la substance précise une entrée de
   classe. Les niveaux des autres entrées (ou d'une entrée à plusieurs niveaux selon la dose) sont donnés en
   information dans `niveaux_possibles`.
3. **Passages RCP** : jusqu'à 3 passages 4.5 par sens (RCP de A qui citent B, puis l'inverse), ceux qui
   nomment directement l'autre molécule d'abord.
4. **Repli** quand le thésaurus ne relie pas la paire : niveau d'une entrée 4.5 structurée d'un RCP ; sinon
   « aucune trouvée », qui n'affirme pas l'absence d'interaction (le message le dit).

## 6.b.3 Évaluation

Sur les 34 paires validées à la main (`python -m eval.check_interaction`,
`eval/results/check_interaction_20261215-0134_e43814a.json`) :

| Groupe | n | Niveau exact | Niveau compatible | Page de l'entrée retenue | Page attendue citée |
|---|---|---|---|---|---|
| réglage | 10 | 10 | 10 | 10 | 10 |
| test | 20 | 20 | 20 | 20 | 20 |
| sans interaction (« aucune trouvée » attendu) | 4 | 4 | 4 | | |
| noms commerciaux (Advil + Coumadine…) | 16 | 16 | 16 | 11 / 12 | 12 / 12 |
| cas d'erreur (nom inconnu, ambigu, hors périmètre…) | 7 | 7 | | | |

Avec la première règle (« la plus grave d'abord », `check_interaction_20261215-0106_fcd3ee4.json`), le seul
écart était P06 (ramipril + spironolactone, Triatec + Aldactone) : « association déconseillée » (entrée IEC +
épargneurs de potassium, p. 132) au lieu de « précaution d'emploi » (entrée plus spécifique IEC +
spironolactone, p. 133, niveau corrigé à la main lors de la validation). La règle « entrée la plus spécifique
d'abord », décidée par l'équipe, le corrige sans changer aucune autre paire ; le niveau plus grave reste
affiché dans `niveaux_possibles`. Seul écart de page : Xarelto + Zeclar cite l'entrée miroir de même niveau
(p. 218 au lieu de 142).

**Limite de la mesure** : elle n'est pas indépendante, les niveaux attendus ayant été construits avec une
règle voisine (la plus grave) puis vérifiés dans le PDF. Elle valide la lecture du thésaurus, la résolution des noms et
l'orchestration, pas la justesse de la règle. [À COMPLÉTER : comparaison avec DDInter (2e source), non faite]

## 6.b.4 Limites

- Thésaurus de septembre 2023, plus mis à jour : interactions récentes absentes.
- Niveau dépendant de la dose : l'outil donne le plus grave et ne connaît pas la dose du patient.
- Seule la rubrique 4.5 des RCP est citée (pas 4.3 / 4.4 ni les notices patient).
- L'agent LangGraph n'appelle pas encore l'outil : il répond aux questions d'interaction par la recherche dans
  les rubriques 4.5. [À COMPLÉTER : branchement de check_interaction dans l'agent, ou mention en perspective]
