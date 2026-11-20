"""Fusion RRF et retriever hybride, sans modèle ni index (retrievers factices)."""
import numpy as np
import pytest

from rag.hybride import K_RRF, RetrieverHybride, fusion_rrf
from rag.types import Passage, correspond


def p(chunk_id, score=1.0, **meta):
    return Passage(chunk_id=chunk_id, texte=chunk_id, score=score, meta={"chunk_id": chunk_id, **meta})


def ids(passages):
    return [x.chunk_id for x in passages]


def test_rrf_favorise_les_passages_trouves_par_les_deux():
    dense = [p("a"), p("b"), p("c")]
    bm25 = [p("c"), p("d"), p("a")]
    fusion = fusion_rrf([dense, bm25], k=4)
    # a : 1/61 + 1/63 ; c : 1/63 + 1/61 -> ex aequo en tête, devant b (1/62) et d (1/62)
    assert set(ids(fusion[:2])) == {"a", "c"}
    assert set(ids(fusion[2:])) == {"b", "d"}
    assert fusion[0].score == pytest.approx(1 / (K_RRF + 1) + 1 / (K_RRF + 3))


def test_rrf_k_et_poids():
    dense = [p("a"), p("b")]
    bm25 = [p("b"), p("c")]
    assert ids(fusion_rrf([dense, bm25], k=1)) == ["b"]
    # poids nul sur le BM25 : seul l'ordre du dense compte
    assert ids(fusion_rrf([dense, bm25], k=2, poids=[1.0, 0.0])) == ["a", "b"]


def test_rrf_garde_les_metadonnees():
    fusion = fusion_rrf([[p("a", section_num="4.2")]], k=1)
    assert fusion[0].meta["section_num"] == "4.2"
    assert fusion[0].score == pytest.approx(1 / (K_RRF + 1))


class Factice:
    def __init__(self, passages):
        self.passages, self.appels = passages, []

    def rechercher(self, requete, filtres=None, k=5):
        self.appels.append((requete, filtres, k))
        return [x for x in self.passages if correspond(x.meta, filtres)][:k]


def test_hybride_transmet_filtres_et_candidats():
    dense = Factice([p("a", molecules=["PARACETAMOL"]), p("b", molecules=["IBUPROFENE"])])
    bm25 = Factice([p("b", molecules=["IBUPROFENE"]), p("a", molecules=["PARACETAMOL"])])
    hybride = RetrieverHybride(dense, bm25, k_candidats=20)
    resultat = hybride.rechercher("posologie", {"molecules": "PARACETAMOL"}, k=3)
    assert ids(resultat) == ["a"]
    assert dense.appels == [("posologie", {"molecules": "PARACETAMOL"}, 20)]
    assert bm25.appels == dense.appels


def test_dense_local(monkeypatch):
    """RetrieverDenseLocal avec une matrice et un encodeur factices."""
    import rag.dense_local as dl

    payloads = {"a": {"chunk_id": "a", "text": "A", "molecules": ["PARACETAMOL"]},
                "b": {"chunk_id": "b", "text": "B", "molecules": ["IBUPROFENE"]},
                "c": {"chunk_id": "c", "text": "C", "molecules": ["PARACETAMOL"]}}
    matrice = np.array([[1, 0], [0.9, 0.1], [0, 1]], dtype=np.float32)
    monkeypatch.setattr(dl, "aligner_cache", lambda mode: (["a", "b", "c"], matrice))
    monkeypatch.setattr(dl, "charger_payloads", lambda mode: payloads)
    r = dl.RetrieverDenseLocal(encodeur=lambda texte: np.array([1, 0], dtype=np.float32))
    assert ids(r.rechercher("q", k=2)) == ["a", "b"]
    assert ids(r.rechercher("q", {"molecules": "PARACETAMOL"}, k=5)) == ["a", "c"]
    assert ids(r.rechercher("q", {"molecules": "WARFARINE"}, k=5)) == []
