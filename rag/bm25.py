"""Retriever lexical BM25 sur data/index/bm25_{mode}.pkl (construit par ingestion.build_index).

Le BM25 n'a pas de filtre intégré : on parcourt les passages par score décroissant et on garde les k
premiers qui respectent les filtres. Les payloads sont ceux de Qdrant (ingestion.build_index.payload),
relus depuis data/processed/chunks_{mode}.jsonl.
"""
import numpy as np

from ingestion.build_index import PROCESSED, charger_bm25, payload, tokeniser_bm25
from ingestion.schema import lire_jsonl
from rag.types import Filtres, Passage, correspond


class RetrieverBM25:
    def __init__(self, mode: str = "section"):
        index = charger_bm25(mode)
        self.bm25 = index["bm25"]
        self.chunk_ids: list[str] = index["chunk_ids"]
        par_id = {c.chunk_id: payload(c) for c in lire_jsonl(PROCESSED / f"chunks_{mode}.jsonl")}
        manquants = [i for i in self.chunk_ids if i not in par_id]
        if manquants:
            raise ValueError(f"{len(manquants)} chunk_id du BM25 absents de chunks_{mode}.jsonl : index à reconstruire")
        self.payloads = [par_id[i] for i in self.chunk_ids]

    def rechercher(self, requete: str, filtres: Filtres | None = None, k: int = 5) -> list[Passage]:
        scores = self.bm25.get_scores(tokeniser_bm25(requete))
        resultats = []
        for i in np.argsort(-scores):
            if scores[i] <= 0:
                break
            if correspond(self.payloads[i], filtres):
                resultats.append(Passage.depuis_payload(self.payloads[i], scores[i]))
                if len(resultats) == k:
                    break
        return resultats
