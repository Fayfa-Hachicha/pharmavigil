# Retriever hybride

Code : `rag/` — tous les retrievers respectent le protocole `rag.types.Retriever`
(`rechercher(requete, filtres, k) -> list[Passage]`), donc l'agent peut en changer sans modification.

| Retriever | Fichier | Besoin | Rôle |
|---|---|---|---|
| BM25 | `rag/bm25.py` | `data/index/bm25_{mode}.pkl` | termes exacts : noms de molécules, « AINS », numéros de rubrique |
| dense local | `rag/dense_local.py` | `data/index/emb_{mode}.npy` + modèle bge-m3 | même sens avec d'autres mots (« effets secondaires » ↔ « effets indésirables ») ; sans Qdrant ni Docker |
| dense Qdrant | `rag/dense.py` | Qdrant + bge-m3 | idem, filtres côté serveur |
| **hybride** | `rag/hybride.py` | les deux | fusion RRF du dense et du BM25 (défaut de l'agent) |

## Fusion RRF

Chaque retriever renvoie ses 50 meilleurs passages (mêmes filtres), puis
`score(passage) = Σ 1 / (60 + rang)` sur les deux listes. Seuls les rangs comptent : pas besoin de rendre
comparables un cosinus et un score BM25. Un passage bien classé par les deux méthodes passe en tête.

## Ce que fait l'agent avec (nœud `retrieve`)

- **rubrique visée** (donnée par le router) : une recherche par type de document, car RCP et notice ne sont
  pas numérotés pareil (posologie = RCP 4.2 et notice 3 ; effets indésirables = RCP 4.8 et notice 4 ;
  interactions = RCP 4.5 et notice 2…) ;
- **une recherche par molécule** reconnue ;
- 15 candidats par recherche, **substance seule d'abord** (hors interactions) : « posologie du
  paracétamol » donne Doliprane/Dafalgan avant Actron (aspirine + caféine + paracétamol) ;
- fusion alternée des listes, déduplication par `chunk_id` et `text_hash`, 8 passages au plus.

Exemple (« Quelle est la posologie du paracétamol chez l'adulte ? ») :

| | 1er | 2e | 3e |
|---|---|---|---|
| BM25 | Dafalgan 1000 mg gélule, RCP 4.2 | Dafalgan 1000 mg, notice 3 | **Actron** (association), RCP 4.2 |
| dense | Paracétamol VJ-Pharm, RCP 4.2 | Paracétamol VJ-Pharm, notice 3 | Paralyoc 250 mg (enfant), RCP 4.2 |
| hybride | Dafalgan 1000 mg gélule, RCP 4.2 | Dafalgan 1000 mg, notice 3 | Paracétamol VJ-Pharm, RCP 4.2 |

Mesure chiffrée (Recall@k, MRR, nDCG@10 sur le jeu gold) : voir [`benchmark_retrieval.md`](benchmark_retrieval.md).

## Lancer

```bash
python -m agent.graph "..."                       # hybride, dense local (défaut)
python -m agent.graph "..." --retriever bm25      # sans modèle d'embeddings
python -m agent.graph "..." --dense qdrant        # partie dense dans Qdrant (docker compose up -d qdrant)
```

Le modèle bge-m3 (~2,3 Go) est téléchargé au premier lancement ; ensuite : ~11 s de chargement, ~0,25 s
par requête sur CPU. Sur un Mac Intel, PyTorch s'arrête à la version 2.2.2, qui demande numpy < 2 :

```bash
pip install "torch==2.2.2" "numpy<2" "sentence-transformers>=3,<4" "transformers<4.50"
```
