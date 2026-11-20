"""Métriques de récupération et pertinence gold."""
import json
import math

import pytest

from eval.metriques import est_pertinent, evaluer, hit_at, mrr, ndcg_at, precision_at, recall_at
from eval.run_retrieval import GOLD, lire_questions
from rag.rubriques import RUBRIQUES

Q = {"id": "T-1", "drug": "PARACETAMOL", "rubrique": "posologie"}


@pytest.mark.parametrize("meta, attendu", [
    ({"molecules": ["PARACETAMOL"], "doc_type": "rcp", "section_num": "4.2"}, True),
    ({"molecules": ["PARACETAMOL"], "doc_type": "notice", "section_num": "3"}, True),
    ({"molecules": ["PARACETAMOL"], "doc_type": "rcp", "section_num": "3"}, False),   # RCP 3 = forme pharmaceutique
    ({"molecules": ["IBUPROFENE"], "doc_type": "rcp", "section_num": "4.2"}, False),
])
def test_pertinence_par_molecule_et_rubrique(meta, attendu):
    assert est_pertinent(meta, Q) is attendu


def test_pertinence_par_chunk_ids():
    q = {**Q, "gold_chunk_ids": ["a"]}
    assert est_pertinent({"chunk_id": "a"}, q)
    assert not est_pertinent({"chunk_id": "b", "molecules": ["PARACETAMOL"], "doc_type": "rcp",
                              "section_num": "4.2"}, q)


def test_metriques_simples():
    rel = [False, True, False, True, False]
    assert hit_at(rel, 1) == 0 and hit_at(rel, 5) == 1
    assert precision_at(rel, 5) == pytest.approx(0.4)
    assert recall_at(rel, 5, nb_pertinents=2) == 1.0       # les 2 pertinents du corpus sont trouvés
    assert recall_at(rel, 5, nb_pertinents=50) == pytest.approx(0.4)  # plafonné à min(k, R) = 5
    assert mrr(rel) == 0.5
    assert mrr([False] * 3) == 0


def test_ndcg():
    assert ndcg_at([True, True], 10, nb_pertinents=2) == pytest.approx(1.0)
    attendu = (1 / math.log2(3)) / (1 + 1 / math.log2(3))
    assert ndcg_at([False, True], 10, nb_pertinents=2) == pytest.approx(attendu)
    assert ndcg_at([False, False], 10, nb_pertinents=0) == 0


def test_evaluer():
    bon = {"molecules": ["PARACETAMOL"], "doc_type": "rcp", "section_num": "4.2"}
    autre = {"molecules": ["PARACETAMOL"], "doc_type": "rcp", "section_num": "4.8"}
    m = evaluer([autre, bon], Q, nb_pertinents=10)
    assert m["mrr"] == 0.5 and m["hit@5"] == 1 and m["filtre_molecule@5"] == pytest.approx(0.4)


def test_jeu_gold_valide():
    """Le fichier gold est bien formé : identifiants uniques, rubriques connues, champs du format du plan."""
    with open(GOLD, encoding="utf-8") as f:
        brut = [json.loads(ligne) for ligne in f if ligne.strip()]
    assert len({q["id"] for q in brut}) == len(brut)
    for q in brut:
        assert {"id", "question", "type", "drug", "gold_chunk_ids", "reference_answer", "answerable"} <= set(q)
        if q["answerable"] and not q["gold_chunk_ids"]:
            assert q["rubrique"] in RUBRIQUES, q["id"]
    assert len(lire_questions(type_question="info_generale")) >= 50
