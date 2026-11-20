"""Retriever dense minimal sur la collection Qdrant construite par ingestion.build_index.

Provisoire : il sert à faire tourner l'agent de bout en bout en attendant le retriever hybride
(dense + BM25 + RRF), qui respectera le même protocole `rag.types.Retriever`.
"""
import numpy as np

from rag.types import Filtres, Passage


def filtre_qdrant(filtres: Filtres | None):
    from qdrant_client import models

    if not filtres:
        return None
    conditions = []
    for champ, valeur in filtres.items():
        match = (models.MatchAny(any=valeur) if isinstance(valeur, list) else models.MatchValue(value=valeur))
        conditions.append(models.FieldCondition(key=champ, match=match))
    return models.Filter(must=conditions)


class RetrieverDense:
    def __init__(self, mode: str = "section"):
        from ingestion.build_index import charger_modele, client_qdrant, nom_collection

        self.modele, _ = charger_modele()
        self.client = client_qdrant()
        self.collection = nom_collection(mode)

    def rechercher(self, requete: str, filtres: Filtres | None = None, k: int = 5) -> list[Passage]:
        vecteur = self.modele.encode(requete, normalize_embeddings=True, convert_to_numpy=True).astype(np.float32)
        points = self.client.query_points(self.collection, query=vecteur.tolist(), query_filter=filtre_qdrant(filtres),
                                          limit=k, with_payload=True).points
        return [Passage.depuis_payload(p.payload, p.score) for p in points]
