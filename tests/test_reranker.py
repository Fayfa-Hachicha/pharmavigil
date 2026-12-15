"""Reranker : reclassement par un scoreur factice, sans modèle."""
from rag.reranker import RetrieverRerank, reclasser, texte_a_noter
from rag.types import Passage


def p(chunk_id, texte, score=1.0, **meta):
    return Passage(chunk_id=chunk_id, texte=texte, score=score,
                   meta={"chunk_id": chunk_id, "drug_name": "DOLIPRANE", "source": "ANSM", "doc_type": "rcp", **meta})


def scoreur_longueur(requete, textes):
    """Note un passage par le nombre de mots de la requête qu'il contient."""
    return [float(sum(mot in t for mot in requete.split())) for t in textes]


class FauxRetriever:
    def __init__(self, passages):
        self.passages, self.appels = passages, []

    def rechercher(self, requete, filtres=None, k=5):
        self.appels.append((requete, filtres, k))
        return self.passages[:k]


def test_texte_note_contient_la_rubrique():
    texte = texte_a_noter(p("a", "Ne pas dépasser 4 g par jour.", section="4.2. Posologie"))
    assert texte == "DOLIPRANE · ANSM RCP · 4.2. Posologie\nNe pas dépasser 4 g par jour."


def test_reclasser():
    passages = [p("a", "mises en garde"), p("b", "contre-indications : allergie"), p("c", "allergie"), p("d", "rien")]
    resultat = reclasser("contre-indications allergie", passages, scoreur_longueur, k=3)
    assert [x.chunk_id for x in resultat] == ["b", "c", "a"]          # ex aequo a/d : ordre d'origine gardé
    assert [x.score for x in resultat] == [2.0, 1.0, 0.0]
    assert resultat[0].meta["drug_name"] == "DOLIPRANE"
    assert reclasser("x", [], scoreur_longueur, k=3) == []


def test_retriever_rerank_demande_plus_de_candidats():
    base = FauxRetriever([p(str(i), "allergie" if i == 7 else "autre") for i in range(40)])
    retriever = RetrieverRerank(base, scoreur_longueur, k_candidats=30)
    resultat = retriever.rechercher("allergie", {"molecules": "PARACETAMOL"}, k=5)
    assert base.appels == [("allergie", {"molecules": "PARACETAMOL"}, 30)]    # filtres transmis, 30 candidats
    assert len(resultat) == 5 and resultat[0].chunk_id == "7"                 # remonté du rang 8 au rang 1
    retriever.rechercher("allergie", None, k=50)
    assert base.appels[-1][2] == 50


def test_seuil_abstention(monkeypatch):
    from rag import reranker
    retriever = RetrieverRerank(FauxRetriever([]), scoreur_longueur)
    monkeypatch.setattr(reranker, "SEUIL_ABSTENTION", 0.2)
    monkeypatch.delenv("PHARMAVIGIL_SEUIL", raising=False)
    assert reranker.seuil_abstention(retriever) == 0.2
    assert reranker.seuil_abstention(FauxRetriever([])) is None            # score RRF ou cosinus : pas de seuil
    monkeypatch.setenv("PHARMAVIGIL_SEUIL", "0.35")
    assert reranker.seuil_abstention(retriever) == 0.35
    monkeypatch.setenv("PHARMAVIGIL_SEUIL", "aucun")
    assert reranker.seuil_abstention(retriever) is None
