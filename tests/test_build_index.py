"""Tests de la construction des index.

Tokenisation BM25, identifiants, payload, cache et lots d'embeddings : sans GPU, sans Qdrant, sans réseau.
Les tests marqués « qdrant » utilisent le serveur local et sont sautés s'il ne répond pas.
"""
import uuid

import numpy as np
import pytest

from ingestion.build_index import (
    CHAMPS_INDEXES,
    MOTS_MOLECULES,
    MOTS_VIDES,
    ecrire_cache,
    empreinte,
    encoder,
    lire_cache,
    payload,
    point_id,
    qdrant_disponible,
    texte_bm25,
    tokeniser_bm25,
)
from ingestion.schema import Chunk, texte_pour_embedding


def _chunk(k=0, dci="CHLORHYDRATE DE TRAMADOL", texte="Un comprimé toutes les 6 heures."):
    return Chunk.creer(drug_name="TOPALGIC 50 mg, gélule", dci=dci, atc_code="N02AX02", source="ANSM",
                       doc_type="rcp", section="4.2. Posologie et mode d'administration", section_num="4.2",
                       lang="fr", url="https://exemple.org/topalgic", char_start=0, char_end=len(texte),
                       text=texte, doc_id=f"ANSM:0000000{k}:rcp", page_map=None)


# ----------------------------------------------------------------------------- BM25
@pytest.mark.parametrize(("texte", "attendu"), [
    ("Posologie du paracétamol chez l'adulte", ["posologie", "paracetamol", "adulte"]),
    ("L'acide acétylsalicylique et la WARFARINE", ["acide", "acetylsalicylique", "warfarine"]),
    ("Sulfaméthoxazole/triméthoprime 800 mg", ["sulfamethoxazole", "trimethoprime", "800", "mg"]),
    ("Qu’est-ce que Xarelto ?", ["xarelto"]),
])
def test_tokenisation_bm25(texte, attendu):
    assert tokeniser_bm25(texte) == attendu


def test_bm25_indexe_le_meme_texte_que_les_embeddings():
    texte = "+ AINS\nAugmentation du risque hémorragique de l'anticoagulant oral."
    c = Chunk.creer(drug_name="COUMADINE 2 mg, comprimé sécable", dci="WARFARINE SODIQUE CLATHRATE",
                    source="ANSM", doc_type="rcp", section="4.5. Interactions avec d'autres médicaments",
                    section_num="4.5", lang="fr", url="https://exemple.org/coumadine", char_start=0,
                    char_end=len(texte), text=texte, doc_id="ANSM:00000009:rcp", niveau="déconseillée",
                    interaction_avec="AINS")
    assert texte_bm25(c) == texte_pour_embedding(c)
    mots = tokeniser_bm25(texte_bm25(c))
    assert "warfarine" not in tokeniser_bm25(c.text)        # le texte seul ne nomme pas la molécule…
    assert {"warfarine", "deconseillees", "ains", "coumadine"} <= set(mots)   # …l'en-tête, si


def test_noms_de_molecules_jamais_retires():
    assert not MOTS_MOLECULES & MOTS_VIDES
    assert {"paracetamol", "acetaminophen", "valproique", "esomeprazole"} <= MOTS_MOLECULES


# ----------------------------------------------------------------------------- identifiants et payload
def test_identifiant_de_point():
    a = point_id("a15e6e4736cf1115")
    assert a == point_id("a15e6e4736cf1115") and a != point_id("a15e6e4736cf1116")
    assert uuid.UUID(a).version == 5


def test_payload():
    p = payload(_chunk())
    assert p["text"] == "Un comprimé toutes les 6 heures." and p["chunk_id"] == _chunk().chunk_id
    assert p["molecules"] == ["TRAMADOL"]          # filtre possible malgré « CHLORHYDRATE DE TRAMADOL »
    assert "page_map" not in p and p["section_num"] == "4.2"
    assert p["niveau"] is None and p["interaction_avec_norm"] is None


def test_payload_entree_d_interaction_indexee():
    c = _chunk().model_copy(update={"niveau": "déconseillée", "interaction_avec": "Anticoagulants oraux",
                                    "interaction_avec_norm": "ANTICOAGULANTS ORAUX"})
    p = payload(c)
    assert p["niveau"] == "déconseillée" and p["interaction_avec_norm"] == "ANTICOAGULANTS ORAUX"
    assert {"niveau", "interaction_avec_norm"} <= set(CHAMPS_INDEXES)


# ----------------------------------------------------------------------------- cache
def test_cache_aller_retour_et_validite(tmp_path):
    ids, emp = ["a" * 16, "b" * 16], [empreinte("x"), empreinte("y")]
    vecteurs = np.random.default_rng(0).random((2, 1024), dtype=np.float32)
    ecrire_cache("test", ids, emp, vecteurs, dossier=tmp_path)
    cache = lire_cache("test", dossier=tmp_path)
    assert set(cache) == {(ids[0], emp[0]), (ids[1], emp[1])}
    np.testing.assert_array_equal(cache[(ids[1], emp[1])], vecteurs[1])
    assert (ids[0], empreinte("texte modifié")) not in cache   # même chunk_id, autre texte : recalculé
    (tmp_path / "emb_test_ids.json").write_text('["' + "a" * 16 + '"]', encoding="utf-8")
    assert lire_cache("test", dossier=tmp_path) == {}           # fichiers incohérents : cache ignoré
    assert lire_cache("absent", dossier=tmp_path) == {}


# ----------------------------------------------------------------------------- lots d'embeddings
class FauxModele:
    """Renvoie un vecteur dont la 1re coordonnée est la longueur du texte ; « manque de mémoire » au-delà de 4."""

    def __init__(self):
        self.tailles = []

    def encode(self, textes, batch_size, **_):
        import torch
        self.tailles.append(len(textes))
        if len(textes) > 4:
            raise torch.cuda.OutOfMemoryError("faux manque de mémoire")
        v = np.zeros((len(textes), 1024), dtype=np.float16)
        v[:, 0] = [len(t) for t in textes]
        return v


def test_lots_tries_et_division_par_deux_en_cas_de_manque_de_memoire():
    pytest.importorskip("torch")
    textes = [("mot " * n).strip() for n in [3, 30, 7, 12, 1, 25, 9, 4, 18, 2]]
    modele = FauxModele()
    vecteurs, taille = encoder(modele, textes, [len(t) for t in textes], batch_size=16)
    assert taille == 4 and modele.tailles[:3] == [10, 8, 4]      # lot de 16 (10 textes) refusé, puis 8, puis 4
    assert vecteurs.dtype == np.float32
    assert list(vecteurs[:, 0]) == [len(t) for t in textes]       # ordre d'origine rétabli


# ----------------------------------------------------------------------------- Qdrant (serveur local)
@pytest.mark.qdrant
def test_collection_qdrant_et_filtre():
    if not qdrant_disponible():
        pytest.skip("Qdrant ne répond pas : docker compose up -d qdrant")
    from qdrant_client import models

    from ingestion.build_index import client_qdrant, envoyer, preparer_collection
    client, nom = client_qdrant(), "pharmavigil_test_tmp"
    chunks = [_chunk(0), _chunk(1, dci="PARACETAMOL", texte="1 g trois fois par jour.")]
    vecteurs = np.eye(2, 1024, dtype=np.float32)
    try:
        preparer_collection(client, nom, recreer=True)
        envoyer(client, nom, chunks, vecteurs)
        assert client.count(nom, exact=True).count == 2
        filtre = models.Filter(must=[models.FieldCondition(key="molecules", match=models.MatchValue(value="PARACETAMOL"))])
        points = client.query_points(nom, query=vecteurs[0].tolist(), query_filter=filtre, limit=5).points
        assert [p.payload["chunk_id"] for p in points] == [chunks[1].chunk_id]
        assert points[0].id == point_id(chunks[1].chunk_id)
    finally:
        client.delete_collection(nom)
