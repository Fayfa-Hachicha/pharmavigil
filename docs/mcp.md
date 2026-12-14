# Serveur MCP et outil `search_leaflets`

Code : `mcp_server/server.py` (serveur FastMCP minimal, SDK officiel `mcp` v1) et
`mcp_server/tools/search_leaflets.py` (logique de l'outil). Le squelette commun du serveur (autres outils,
transport HTTP…) est la partie d'Anas et peut remplacer `server.py` ; l'outil reste dans `tools/`.

Version : `mcp>=1.24,<2`, car `langchain-mcp-adapters` (pour brancher l'agent LangGraph sur les outils)
n'accepte pas encore `mcp` 2.x, où `FastMCP` a été renommé `MCPServer`.

Le serveur expose aussi `extract_side_effects` (voir [`api.md`](api.md)) et accepte
`--transport streamable-http` (HTTP sur le port 8001) en plus de stdio.

## `search_leaflets`

| Paramètre | Type | Exemple | Effet |
|---|---|---|---|
| `query` | texte, obligatoire | « posologie chez l'adulte » | requête du retriever hybride |
| `drug` | texte | « ibuprofène », « Doliprane » | substance → toutes les spécialités qui la contiennent (`molecules`) ; nom commercial → ce médicament précis (`drug_name`) |
| `section` | texte | « posologie », « 4.8 » | rubrique (une recherche RCP + une recherche notice, voir `rag/rubriques.py`) ou numéro exact |
| `source` | ANSM / EMA | | |
| `lang` | fr / en | | |
| `doc_type` | rcp / notice | | |
| `k` | 1 à 20 (5) | | nombre de passages |

Sortie structurée (`ResultatRecherche`) : `filtres_appliques`, `nb_resultats`, `message` (si rien n'est
trouvé, ex. médicament inconnu) et `passages` : `rang`, `chunk_id`, `score`, `texte` (exact, à citer),
`reference`, `drug_name`, `dci`, `molecules`, `source`, `doc_type`, `section`, `section_num`, `lang`,
`revision_date`, `url`, `page`, `char_start`, `char_end`, `niveau` et `interaction_avec` (entrées
d'interaction). Un paramètre invalide (section inconnue, k hors limites) renvoie une erreur d'outil lisible.

## Lancer et tester

```bash
python -m mcp_server.server          # stdio ; charge le retriever et le classifieur au démarrage (~30-50 s sur CPU)
```

Retriever : `PHARMAVIGIL_RETRIEVER=hybride|bm25|dense` (défaut hybride), `PHARMAVIGIL_DENSE=local|qdrant`.

**MCP Inspector** (interface web officielle pour essayer un serveur MCP, demande Node.js) :

```bash
npx @modelcontextprotocol/inspector .venv/bin/python -m mcp_server.server          # Node.js 22 ou plus
npx @modelcontextprotocol/inspector@0.15.0 .venv/bin/python -m mcp_server.server   # avec Node.js 20
```

Les versions récentes de l'Inspector demandent Node.js 22 (sinon : « Cannot find native binding ») ; la
0.15.0 (ancienne, sans nouvelles fonctions) fonctionne avec Node.js 20.

Ouvrir le lien affiché dans le terminal (il contient le jeton `MCP_PROXY_AUTH_TOKEN`), puis : *Connect*
(attendre ~40 s, chargement du modèle), onglet *Tools*, *List Tools*, `search_leaflets`, remplir `query`
(et par exemple `drug` = Doliprane, `section` = posologie), *Run Tool*.

Si l'appel échoue avec « MCP error -32001: Request timed out » : l'Inspector n'attend que 10 s par défaut.
Dans *Configuration*, passer *Request Timeout* à 60000, puis relancer (un appel prend ~1 s une fois le
modèle chargé, plus si la machine manque de mémoire). Les cases laissées vides comptent comme « pas de
filtre ».

**Claude Desktop** (ou un autre client MCP), dans `claude_desktop_config.json` (Windows :
`%APPDATA%\Claude\`, macOS : `~/Library/Application Support/Claude/`). Claude Desktop ne prend pas de
dossier de travail (`cwd`) : c'est `PYTHONPATH` qui rend le paquet `mcp_server` importable ; les données sont
retrouvées à partir de l'emplacement des fichiers du projet, quel que soit le dossier courant.

```json
{"mcpServers": {"pharmavigil": {
  "command": "C:\\chemin\\vers\\pharmavigil\\.venv\\Scripts\\python.exe",
  "args": ["-m", "mcp_server.server"],
  "env": {"PYTHONPATH": "C:\\chemin\\vers\\pharmavigil", "PYTHONIOENCODING": "utf-8",
          "PHARMAVIGIL_RETRIEVER": "bm25"}}}}
```

Sous Linux ou macOS : `"command": "/chemin/vers/pharmavigil/.venv/bin/python"` et le même `PYTHONPATH`.
`PHARMAVIGIL_RETRIEVER=bm25` fait démarrer le serveur en quelques secondes (sans bge-m3) ; on peut le retirer
pour le retriever hybride. Vérifié le 20/11/2026 sous Windows : serveur lancé depuis un autre dossier avec ces
seules variables, deux outils listés, 39 effets pour l'amoxicilline. Redémarrer Claude Desktop après
modification du fichier.

**Client de démonstration** (`mcp_server/demo_client.py`) : lance le serveur en stdio comme un client
externe, liste les outils et appelle `extract_side_effects` puis `search_leaflets`, uniquement par le
protocole MCP. Vérifié le 17/11/2026 (connexion en 4 s avec le retriever BM25, 39 effets pour l'amoxicilline
en 0,4 s) ; sert aussi de secours pour la démo.

```bash
python -m mcp_server.demo_client --drug amoxicilline          # --retriever hybride pour le retriever complet
python -m mcp_server.demo_client --url http://localhost:8001/mcp   # serveur HTTP déjà lancé (Docker)
```

**Serveur HTTP et Docker.** `docker compose --profile mcp up -d mcp` lance le serveur en streamable HTTP
sur `http://localhost:8001/mcp` (même image que l'API, données montées en lecture seule ; retriever choisi
par `PHARMAVIGIL_MCP_RETRIEVER`, `hybride` par défaut). Le SDK n'accepte par défaut que l'en-tête
`Host: localhost` / `127.0.0.1` (protection contre le DNS rebinding) : un appel depuis le conteneur de
l'API vers `http://mcp:8001/mcp` serait refusé (HTTP 421). `PHARMAVIGIL_MCP_HOTES` donne la liste des
hôtes acceptés ; le service Docker la fixe à `mcp:*,localhost:*,127.0.0.1:*`. Pour que l'agent de l'API
passe par ce serveur : `PHARMAVIGIL_AGENT_RETRIEVER=mcp` et `PHARMAVIGIL_MCP_URL=http://mcp:8001/mcp` dans
`.env`.

Tests sans index ni modèle (retriever factice ; dont un aller-retour client ↔ serveur par le protocole MCP,
en mémoire) : `pytest tests/test_search_leaflets.py`.

Sur stdio, stdout transporte le protocole : rien ne doit y être écrit (les messages de chargement du modèle
sont redirigés vers stderr).
