# Démo : partie de Fayfa (plan, section 12)

**Étape 3 (2 min)** : « Puis-je prendre de l'ibuprofène avec de la warfarine ? » : outil `check_interaction`,
badge de risque, sources ; puis une question hors corpus : abstention.

Dépend des branches `feat/check-interaction-mcp` (outil branché sur le thésaurus, page Interactions) et
`fix/disclaimer-readme` (avertissement visible) : à faire après leur fusion.

## Avant la démo (la veille)

```bash
python -m ingestion.ingest_thesaurus          # data/processed/thesaurus.json, si absent
docker compose --profile mcp up --build -d    # Qdrant, API (8000), interface (8080), MCP HTTP (8001)
docker ps                                     # api et mcp « healthy »
```

- Ouvrir une fois `http://localhost:8080/interactions` et lancer ibuprofène + warfarine : le premier appel
  charge le thésaurus et la base des noms.
- Vérifier le chat avec la question hors corpus (ci-dessous) : il appelle le LLM, donc le quota Groq.
- Ouvrir à l'avance :
  1. `http://localhost:8080/interactions`
  2. `http://localhost:8080/` (chat)
  3. le PDF du thésaurus à la page 24
     (https://ansm.sante.fr/uploads/2023/09/15/20230915-thesaurus-interactions-medicamenteuses-septembre-2023.pdf#page=24)

## Étape 3a : interaction (1 min 15)

1. **Page Interactions** : saisir « ibuprofène » et « warfarine ».
   - Badge orange ▲ **Association déconseillée**, source : thésaurus des interactions de l'ANSM.
   - Conduite à tenir : « Si l'association ne peut être évitée, surveillance clinique étroite, voire
     biologique. »
   - Entrées du thésaurus : AINS + anticoagulants oraux, p. 24 (entrée retenue), et l'entrée miroir p. 21.
   - Passages des RCP : rubrique 4.5 d'Advil, et celle de Coumadine (« + AINS »).
   - À dire : le niveau n'est pas généré par le LLM, il est lu dans le thésaurus officiel ; l'outil passe de la
     molécule à sa classe (ibuprofène -> AINS, warfarine -> anticoagulants oraux), ce que la recherche seule
     manque quand le RCP de la warfarine ne parle que des « AINS ».
2. **Noms commerciaux** : « Advil » et « Coumadine » donnent le même résultat (résolution par la base publique
   des médicaments).
3. Si le temps le permet : « paracétamol » + « amoxicilline » -> **aucune trouvée**, avec le message « ce qui ne
   prouve pas l'absence d'interaction ».
4. À dire : sur les 34 paires validées à la main dans le thésaurus, 34 niveaux exacts ; pour ramipril +
   spironolactone, l'entrée la plus spécifique (IEC + spironolactone) l'emporte sur l'entrée de classe
   (rapport, section 6.b).

## Étape 3b : abstention (45 s)

Dans le chat, poser une question sur une molécule absente du corpus, par exemple :
« Quelle est la posologie de l'aténolol chez l'adulte ? » (question HC-001 du jeu gold).

- Attendu : l'agent s'abstient (aucun passage sur l'aténolol), dit qu'il ne trouve pas l'information dans les
  notices disponibles et renvoie vers un professionnel de santé ; aucune citation.
- À dire : l'abstention est mesurée sur 20 questions hors corpus dans le benchmark de génération.
  [À COMPLÉTER : rappel d'abstention de l'agent, d'après eval/results/generation_*.json]

[À COMPLÉTER : vérifier la réponse du chat à cette question la veille de la démo ; garder une capture]

## Par le protocole MCP (secours, ou pour le client externe)

```bash
python -m mcp_server.demo_client --interaction ibuprofène warfarine                       # stdio
python -m mcp_server.demo_client --url http://localhost:8001/mcp --interaction Advil Coumadine
```

Sortie attendue : `association déconseillée [thesaurus]`, la conduite à tenir et les entrées p. 24 et p. 21.

## Si quelque chose casse

| Problème | Parade |
|---|---|
| Page Interactions indisponible | client de démonstration MCP (ci-dessus) ; capture d'écran |
| Thésaurus absent (`thesaurus.json`) | `python -m ingestion.ingest_thesaurus` (PDF dans `data/sources/ansm/interactions/`) |
| Quota Groq (chat lent ou en erreur) | n'affecte que l'abstention (3b) : montrer la capture préparée la veille ; la page Interactions n'appelle pas le LLM |
