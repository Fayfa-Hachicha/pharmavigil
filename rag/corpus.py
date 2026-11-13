"""Chargement des passages indexés, partagé par les retrievers locaux (BM25, dense sur le cache numpy).

Les payloads sont ceux de Qdrant (`ingestion.build_index.payload` : tous les champs du Chunk + molecules),
pour que tous les retrievers renvoient exactement les mêmes métadonnées.
"""
from functools import lru_cache

from ingestion.build_index import PROCESSED, payload
from ingestion.schema import Chunk, lire_jsonl


@lru_cache(maxsize=3)
def charger_chunks(mode: str) -> dict[str, Chunk]:
    return {c.chunk_id: c for c in lire_jsonl(PROCESSED / f"chunks_{mode}.jsonl")}


@lru_cache(maxsize=3)
def charger_payloads(mode: str) -> dict[str, dict]:
    return {chunk_id: payload(c) for chunk_id, c in charger_chunks(mode).items()}
