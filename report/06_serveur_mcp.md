# 6. Serveur MCP et outils

*Section rédigée par Anas (squelette du serveur, `extract_side_effects`) ; `search_leaflets` est décrit par
Yosra. `check_interaction` réutilise le lecteur du thésaurus et le jeu de paires de Fayfa ; l'outil lui-même a
été branché par Anas le 20/11/2026 (intégration serveur MCP, API, interface). Brouillon du 17/11/2026, mis à
jour le 20/11/2026.*

## 6.1 Pourquoi MCP

Le Model Context Protocol standardise la façon dont un client (un agent, un assistant de bureau) découvre et
appelle des outils : le serveur publie pour chaque outil un nom, une description et un schéma JSON d'entrée
et de sortie. Pour PharmaVigil, cela donne trois usages du même code :

- l'**agent LangGraph** appelle `search_leaflets` par le protocole (`langchain-mcp-adapters`) ;
- l'**API** appelle la même logique en direct, sans passer par le réseau ;
- un **client externe** (Claude Desktop, MCP Inspector) utilise les outils sans rien connaître du projet.

## 6.2 Squelette commun

`mcp_server/server.py` utilise `FastMCP`, du SDK Python officiel (`mcp` 1.x : `langchain-mcp-adapters`
n'accepte pas encore la version 2). Trois règles de conception :

1. **La logique des outils est hors du serveur**, dans `mcp_server/tools/` : une fonction pure par outil,
   testable sans serveur ni protocole. Le serveur ne fait que la déclarer (types annotés → schéma JSON) et
   convertir une erreur de paramètre en erreur d'outil lisible par le client.
2. **État partagé chargé une fois** : les passages (2 s) et le retriever (modèle bge-m3, une dizaine de
   secondes) sont chargés au démarrage, pour que le premier appel ne dépasse pas le délai d'attente du client.
3. **Sorties structurées** : chaque outil renvoie un modèle Pydantic ; le client reçoit le JSON et son schéma.

| Transport | Commande | Usage |
|---|---|---|
| stdio | `python -m mcp_server.server` | Claude Desktop, MCP Inspector, agent (le client lance le serveur) |
| HTTP (streamable) | `python -m mcp_server.server --transport streamable-http` | serveur partagé sur `http://127.0.0.1:8001/mcp` |

Sur stdio, la sortie standard porte le protocole : tous les messages (chargement du modèle, journaux) sont
redirigés vers la sortie d'erreur. C'est le piège principal rencontré. Le second concerne HTTP dans
Docker : le SDK protège contre le DNS rebinding en n'acceptant que l'en-tête `Host` localhost, si bien que
l'API, qui appelle le serveur par le nom du service (`mcp:8001`), aurait été refusée (HTTP 421). La liste des
hôtes acceptés est maintenant un paramètre (`PHARMAVIGIL_MCP_HOTES`) ; un hôte inconnu reste refusé.

Configuration par variables d'environnement : `PHARMAVIGIL_RETRIEVER` (`hybride`, `bm25`, `dense`,
`hybride+reranker`), `PHARMAVIGIL_DENSE` (`local` ou `qdrant`), `PHARMAVIGIL_MODE` (taille des passages).

## 6.3 Les outils

| Outil | Entrée | Sortie | État |
|---|---|---|---|
| `search_leaflets` | `query`, filtres `drug`, `section`, `source`, `lang`, `doc_type`, `k` | passages avec texte exact, score et métadonnées de citation | en service |
| `extract_side_effects` | `drug`, filtres `source`, `doc_type`, `tri` | effets structurés : libellé, fréquence, classe d'organe, gravité, passage source | en service |
| `check_interaction` | `drug_a`, `drug_b` | niveau, mécanisme, conduite à tenir, entrées du thésaurus, passages des notices | en service |

### `extract_side_effects`

L'outil ne fait pas de recherche par similarité : il lit **toute** la rubrique « effets indésirables » d'un
seul document de la molécule (substance seule de préférence, RCP ANSM avant notice avant RCP EMA).

1. **Tableaux HTML** : pour un RCP ANSM, l'outil relit les tableaux de la page d'origine gardée en cache. Le
   texte indexé a perdu les colonnes, donc la fréquence ; le HTML la conserve. Trois dispositions sont
   reconnues (une colonne par fréquence, une ligne par fréquence, une fréquence par indication).
2. **Texte** : sinon, lecture ligne à ligne (« Fréquent : … », classes d'organes, puces des notices). La
   fréquence vaut « non précisée » quand elle n'est pas lisible, plutôt que devinée.
3. **Gravité** : estimation ajoutée par le projet (ce n'est pas une information de la notice, et l'interface
   le dit). Règles de mots-clés par défaut ; classifieur fine-tuné quand un modèle entraîné sur l'annotation
   manuelle est présent (section 9). Le champ `gravite_methode` indique laquelle a servi.

Mesures sur le corpus (64 molécules) : au moins 10 effets extraits pour chacune, 3 902 effets au total, 36
molécules lues par tableaux et 28 par texte, 8 % de fréquences « non précisées » (toutes en méthode texte),
46 % de gravités « non classé » avec les seules règles.

Limites : extraction heuristique (environ une ligne extraite sur sept n'est pas un effet, d'après la
pré-annotation du jeu de gravité), un seul document lu par molécule, pas encore de comparaison à une vérité
terrain.

### `check_interaction`

L'outil donne le niveau d'interaction entre deux médicaments tel que le publie le **Thésaurus des
interactions médicamenteuses de l'ANSM** (septembre 2023), sans LLM ni similarité vectorielle :

1. les deux noms (substance ou nom commercial) sont résolus en molécules du corpus, comme pour
   `search_leaflets` ;
2. le lecteur du thésaurus (`eval/thesaurus.py`, écrit par Fayfa) trouve les entrées qui relient la paire,
   directement ou par une classe (« ANTICOAGULANTS ORAUX + ANTI-INFLAMMATOIRES NON STÉROÏDIENS ») ;
3. l'entrée retenue est **la plus spécifique**, puis la plus grave : « IEC + SPIRONOLACTONE » (précaution
   d'emploi) l'emporte sur « IEC + DIURÉTIQUES ÉPARGNEURS DE POTASSIUM » (déconseillée). Sur les 30 paires
   validées à la main, cette règle donne 30 niveaux justes sur 30, contre 29 pour « la plus grave d'abord » ;
4. les rubriques 4.5, 4.3 et 4.4 des RCP et notices qui nomment l'autre médicament (ou sa classe, ou un
   sigle usuel : AINS, AVK, IEC…) sont jointes comme sources, et servent de repli quand la paire est absente
   du thésaurus.

« aucune trouvée » n'affirme pas l'absence d'interaction, et la réponse le dit. Détails :
`docs/check_interaction.md`. Exemple par le protocole MCP (`mcp_server.demo_client --interaction ibuprofène
warfarine`) : « Association déconseillée », thésaurus p. 21 et 24, rubriques 4.5 d'Advil et de Coumadine,
en 1,5 s.

Limite : l'agent n'appelle pas encore cet outil ; une question d'interaction posée au chat passe par la
recherche dans les notices.

### Chargement et transport stdio

Au démarrage, `charger()` précharge les passages, le retriever et le classifieur de gravité. Le classifieur
était d'abord chargé au premier appel d'`extract_side_effects` : sur le transport stdio sous Windows, l'import
de torch dans le thread de travail du serveur bloquait l'appel indéfiniment (le client attendait sans
erreur). Le préchargement dans le thread principal a supprimé le blocage ; tout ce que le chargement écrit
est redirigé vers stderr, puisque stdout porte le protocole.

## 6.4 Branchement de l'agent

`agent/mcp_client.py` fournit `RetrieverMCP`, qui respecte le même protocole que les retrievers locaux : le
graphe ne change pas, il reçoit ce retriever à la place. L'outil est chargé avec `langchain-mcp-adapters`
sur une session MCP gardée ouverte, et les filtres de l'agent sont traduits en paramètres de l'outil
(molécule → `drug`, numéros de rubrique → `section`). Activation : `--retriever mcp` pour l'agent,
`PHARMAVIGIL_AGENT_RETRIEVER=mcp` pour l'API. Vérifié dans Docker le 17/11/2026 : l'API interroge le
conteneur `mcp` en HTTP et renvoie une réponse citée (section 12).

## 6.5 Vérification depuis un client externe

`python -m mcp_server.demo_client` lance le serveur en stdio comme le ferait Claude Desktop, sans importer le
code des outils. Résultat du 17/11/2026 : connexion en 4 s (retriever BM25), deux outils publiés avec leurs
schémas, 39 effets indésirables de l'amoxicilline en 0,4 s, 3 passages de `search_leaflets` en 0,1 s, et un
message explicite pour un médicament inconnu. La même configuration s'utilise dans Claude Desktop
(`docs/mcp.md`) ; c'est la partie « outil MCP dans un client externe » de la démonstration. Avec `--url`, le
même client se connecte à un serveur HTTP déjà lancé : sur le serveur local en BM25, connexion en 0,5 s,
39 effets en 0,5 s, et une requête portant un en-tête `Host` étranger est refusée (421).

## 6.6 Tests

Les outils sont testés sur des passages factices (sans index ni modèle), et un test fait un aller-retour
complet client ↔ serveur par le protocole MCP, en mémoire.
