"""Expériences d'embeddings : pertinence multi-rubriques, cache et mesure, sans modèle ni corpus."""
import json

import numpy as np

from eval.run_embeddings import (
    MODELES,
    ModeleEmbeddings,
    enregistrer,
    est_pertinent,
    mesurer,
    numeros_rubriques,
    retriever_dense,
    vecteurs_du_corpus,
)
from ingestion.schema import Chunk, make_chunk_id

QUESTION = {"id": "EI-001", "question": "effets indésirables de l'amoxicilline", "type": "effets_indesirables",
            "drug": "AMOXICILLINE", "rubrique": "effets_indesirables", "gold_chunk_ids": []}


def meta(chunk_id="a" * 16, section_num="4.8", doc_type="rcp", molecules=("AMOXICILLINE",), **autres):
    return {"chunk_id": chunk_id, "section_num": section_num, "doc_type": doc_type, "molecules": list(molecules),
            "text": "texte", "n_tokens": 100, **autres}


def test_numeros_rubriques_mode_1024():
    m = meta(section_num="4.6", sections=["4.6. Fertilité, grossesse et allaitement", "4.7. Conduite",
                                          "4.8. Effets indésirables", "Sans numéro"])
    assert numeros_rubriques(m) == {"4.6", "4.7", "4.8"}
    assert numeros_rubriques(meta(section_num=None)) == set()


def test_pertinence():
    assert est_pertinent(meta(), QUESTION)
    assert est_pertinent(meta(section_num="4", doc_type="notice"), QUESTION)
    assert not est_pertinent(meta(section_num="4.2"), QUESTION)
    assert not est_pertinent(meta(molecules=("IBUPROFENE",)), QUESTION)
    # mode 1024 : la rubrique attendue est dans le passage, mais ce n'est pas celle de départ
    assert est_pertinent(meta(section_num="4.6", sections=["4.6. Grossesse", "4.8. Effets indésirables"]), QUESTION)
    # des gold_chunk_ids priment sur la rubrique
    assert not est_pertinent(meta(), QUESTION | {"gold_chunk_ids": ["b" * 16]})


def test_prefixes_e5():
    assert MODELES["e5-base"].prefixe_requete == "query: " and MODELES["e5-base"].prefixe_passage == "passage: "
    assert MODELES["bge-m3"].prefixe_requete == MODELES["bge-m3"].prefixe_passage == ""


def chunk(i: int, texte: str) -> Chunk:
    doc_id, section = f"ANSM:{i}:rcp", "4.8. Effets indésirables"
    return Chunk(chunk_id=make_chunk_id("ANSM", doc_id, section, 0), drug_name="AMOXICILLINE TEST 500 mg",
                 dci="AMOXICILLINE", source="ANSM", doc_type="rcp", section=section, section_num="4.8", lang="fr",
                 url="https://exemple.test/x", char_start=0, char_end=len(texte), text=texte, doc_id=doc_id)


class FauxModele:
    """Vecteur à 3 dimensions tiré de la longueur du texte ; retient les textes reçus."""

    def __init__(self):
        self.recus: list[str] = []

    def encode(self, textes, **_):
        self.recus.extend(textes)
        return np.array([[len(t), 1.0, 0.0] for t in textes], dtype=np.float32)


def test_cache_des_vecteurs(tmp_path):
    modele = ModeleEmbeddings("faux", "exemple/faux", 512, "query: ", "passage: ")
    chunks = [chunk(1, "Diarrhée, nausées."), chunk(2, "Éruption cutanée.")]
    st = FauxModele()
    matrice, mesures = vecteurs_du_corpus(modele, "section", chunks, st, dossier=tmp_path)
    assert matrice.shape == (2, 3) and mesures["passages_encodes"] == 2 and mesures["dimension"] == 3
    assert all(t.startswith("passage: AMOXICILLINE TEST 500 mg") for t in st.recus)

    # deuxième lancement : tout vient du cache ; un texte modifié est seul recalculé
    st2 = FauxModele()
    matrice2, mesures2 = vecteurs_du_corpus(modele, "section", chunks, st2, dossier=tmp_path)
    assert mesures2["passages_encodes"] == 0 and not st2.recus and np.array_equal(matrice, matrice2)
    _, mesures3 = vecteurs_du_corpus(modele, "section", [chunks[0], chunk(2, "Texte corrigé.")], st2, dossier=tmp_path)
    assert mesures3["passages_encodes"] == 1 and len(st2.recus) == 1


def test_mesurer_et_enregistrer(tmp_path):
    payloads = [meta("a" * 16), meta("b" * 16, section_num="4.2"), meta("c" * 16, molecules=("IBUPROFENE",))]
    matrice = np.array([[1.0, 0.0], [0.6, 0.8], [0.0, 1.0]], dtype=np.float32)
    dense = retriever_dense([p["chunk_id"] for p in payloads], matrice, payloads,
                            lambda _texte: np.array([1.0, 0.0], dtype=np.float32))
    r = mesurer(dense, [QUESTION], payloads)
    assert r["moyennes"]["hit@5"] == 1.0 and r["moyennes"]["mrr"] == 1.0
    assert r["moyennes"]["tokens_contexte@5"] == 300.0
    assert r["details"][0]["nb_pertinents"] == 1 and set(r["par_type"]) == {"effets_indesirables"}

    chemin = enregistrer({"configs": {"section · faux · dense": r | {"index": {"nb_passages": 3}}}},
                         {"commit": "abc1234"}, dossier=tmp_path)
    assert chemin.name.startswith("embeddings_") and chemin.with_suffix(".csv").exists()
    assert json.loads(chemin.read_text(encoding="utf-8"))["meta"] == {"commit": "abc1234"}
