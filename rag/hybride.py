"""Retriever hybride : fusion RRF (Reciprocal Rank Fusion) d'un retriever dense et d'un retriever BM25.

Chaque retriever renvoie ses `k_candidats` meilleurs passages (mêmes filtres). Un passage reçoit
    score_RRF = Σ_retrievers  poids / (k_rrf + rang)        (rang à partir de 1)
puis on garde les k meilleurs. La RRF n'utilise que les rangs : pas besoin de rendre comparables un
cosinus (0 à 1) et un score BM25 (0 à 30+). k_rrf = 60 est la valeur de l'article d'origine
(Cormack et al., 2009) ; plus il est grand, plus les rangs lointains comptent.

Pourquoi les deux : le BM25 trouve les termes exacts (noms de molécules, « AINS », « 4.5 »), le dense
trouve les reformulations (« effets secondaires » ↔ « effets indésirables », « prise » ↔ « posologie »).
"""
from dataclasses import replace

from rag.types import Filtres, Passage, Retriever

K_RRF = 60


def fusion_rrf(listes: list[list[Passage]], k: int, k_rrf: int = K_RRF,
               poids: list[float] | None = None) -> list[Passage]:
    """Fusionne des listes triées ; le score du passage renvoyé est son score RRF."""
    poids = poids or [1.0] * len(listes)
    scores: dict[str, float] = {}
    passages: dict[str, Passage] = {}
    for liste, w in zip(listes, poids, strict=True):
        for rang, p in enumerate(liste, start=1):
            scores[p.chunk_id] = scores.get(p.chunk_id, 0.0) + w / (k_rrf + rang)
            passages.setdefault(p.chunk_id, p)
    ordre = sorted(scores, key=lambda i: scores[i], reverse=True)[:k]
    return [replace(passages[i], score=scores[i]) for i in ordre]


class RetrieverHybride:
    def __init__(self, dense: Retriever, bm25: Retriever, k_candidats: int = 50, k_rrf: int = K_RRF,
                 poids_dense: float = 1.0, poids_bm25: float = 1.0):
        self.dense, self.bm25 = dense, bm25
        self.k_candidats, self.k_rrf = k_candidats, k_rrf
        self.poids = [poids_dense, poids_bm25]

    def rechercher(self, requete: str, filtres: Filtres | None = None, k: int = 5) -> list[Passage]:
        n = max(k, self.k_candidats)
        listes = [self.dense.rechercher(requete, filtres, k=n), self.bm25.rechercher(requete, filtres, k=n)]
        return fusion_rrf(listes, k=k, k_rrf=self.k_rrf, poids=self.poids)


def creer_retriever(nom: str = "hybride", mode: str = "section", dense: str = "local") -> Retriever:
    """« bm25 », « dense », « hybride » ou « hybride+reranker » (rag.reranker) ; dense = « local » (cache numpy)
    ou « qdrant »."""
    from rag.bm25 import RetrieverBM25

    def retriever_dense() -> Retriever:
        if dense == "qdrant":
            from rag.dense import RetrieverDense
            return RetrieverDense(mode)
        from rag.dense_local import RetrieverDenseLocal
        return RetrieverDenseLocal(mode)

    if nom == "bm25":
        return RetrieverBM25(mode)
    if nom == "dense":
        return retriever_dense()
    if nom == "hybride":
        return RetrieverHybride(retriever_dense(), RetrieverBM25(mode))
    if nom == "hybride+reranker":
        from rag.reranker import RetrieverRerank
        return RetrieverRerank(RetrieverHybride(retriever_dense(), RetrieverBM25(mode)))
    raise ValueError(f"retriever inconnu : {nom}")
