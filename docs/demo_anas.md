# Démo : partie d'Anas (plan, section 12)

Deux passages de la démo de 10 minutes :

- **étape 4 (2 min)** : effets indésirables de l'amoxicilline triés par gravité, puis le même serveur MCP
  utilisé depuis un client externe ;
- **étape 5 (2 min)** : tableau de bord des benchmarks (gains mesurés).

## Avant la démo (la veille)

```bash
docker compose --profile mcp up --build -d    # Qdrant, API (8000), interface (8080), MCP HTTP (8001)
docker ps                                     # api et mcp doivent être « healthy »
```

- Ouvrir une fois `http://localhost:8080/effets-indesirables` et chercher « amoxicilline » : le premier appel
  charge les données.
- Préparer le client externe : Claude Desktop configuré comme dans [`mcp.md`](mcp.md) (section
  « Claude Desktop »), redémarré, outils PharmaVigil visibles. Sinon, MCP Inspector ou le client de démonstration.
- Ouvrir à l'avance trois onglets :
  1. `http://localhost:8080/effets-indesirables`
  2. Claude Desktop (ou un terminal pour le client de secours)
  3. `http://localhost:8080/benchmarks?resultat=retrieval_20261117-0206_050fc91`

## Étape 4 : effets indésirables + MCP (2 min)

1. **Page Effets indésirables** : saisir « amoxicilline ». 39 effets, lus dans le RCP ANSM d'Amoxicilline
   Almus (tableaux HTML de la rubrique 4.8).
   - Tri par **gravité** (par défaut) : les effets graves en tête (agranulocytose, anémie hémolytique,
     anaphylaxie, œdème de Quincke, méningite aseptique, convulsions, colite hémorragique).
   - Basculer le tri sur la **fréquence**, puis filtrer sur « grave ».
   - À dire : la liste est extraite sans LLM et affiche sa source (document, lien vers la notice). La gravité vient des règles, ou du
     classifieur fine-tuné quand il est entraîné sur l'annotation manuelle. La gravité n'est jamais montrée
     par la couleur seule.
2. **Même serveur, client externe** : dans Claude Desktop, demander
   « Avec l'outil PharmaVigil, liste les effets indésirables graves de l'amoxicilline ». Montrer l'appel
   `extract_side_effects` et la réponse JSON structurée (effet, fréquence, gravité, passage source).
   - À dire : c'est le même serveur MCP que celui de l'agent ; un client qui ne connaît rien du projet
     découvre les outils par le protocole.
   - **Secours** (sans Claude Desktop) :
     ```bash
     python -m mcp_server.demo_client --drug amoxicilline                # serveur lancé en stdio
     python -m mcp_server.demo_client --url http://localhost:8001/mcp    # serveur HTTP du conteneur
     ```

## Étape 5 : tableau de bord des benchmarks (2 min)

Onglet `benchmarks?resultat=retrieval_20261117-0206_050fc91` (benchmark de récupération, 100 questions gold,
passages par section, bge-m3) :

| Retriever | hit@5 | recall@5 | MRR | MRR effets indésirables |
|---|---|---|---|---|
| hybride | 0,87 | 0,57 | 0,77 | 0,66 |
| hybride + reranker | 0,91 | 0,68 | 0,85 | 0,82 |

- Message principal : le **reranker** est le meilleur gain mesuré (MRR 0,77 → 0,85, et 0,66 → 0,82 sur les
  effets indésirables), au prix du temps de calcul (0,88 s par recherche sur GPU, 26,6 s sur CPU).
- Ensuite, montrer le résultat de latence (sélecteur en haut de la page) : p50 / p95 de l'agent, tokens et
  appels au LLM par question, et l'effet du quota de Groq.
- Finir sur l'expérience d'embeddings : bge-m3 contre multilingual-e5-base, et les trois tailles de passage.

## Si quelque chose casse

| Problème | Parade |
|---|---|
| Interface ou API indisponible | client de démonstration MCP (ci-dessus) ; vidéo de secours de l'équipe |
| Claude Desktop ne voit pas les outils | vérifier `PYTHONPATH` dans la configuration et redémarrer ; sinon client de secours |
| Quota Groq (chat lent) | n'affecte pas cette partie : effets indésirables, MCP et benchmarks n'appellent pas le LLM |
