"""Vérification des preuves du jeu gold, sur des passages factices."""
import json

from eval.run_retrieval import GOLD
from eval.verifier_gold import contient, verifier

Q = {"id": "EI-005", "drug": "METFORMINE", "rubrique": "effets_indesirables", "gold_chunk_ids": [],
     "termes_preuve": ["acidose lactique"]}


def passage(texte, molecule="METFORMINE", section_num="4.8"):
    return {"chunk_id": "a" * 16, "text": texte, "molecules": [molecule], "doc_type": "rcp", "section_num": section_num}


def test_contient_ignore_accents_et_casse():
    assert contient("Hypomagnésémie sévère", ["hypomagnesemie"])
    assert contient("syndrome de STEVENS-Johnson", ["Stevens"])
    assert not contient("Nausées", ["toux"])


def test_verifier():
    avec = verifier(Q, [passage("Très rare : acidose lactique."), passage("Nausées."), passage("acidose lactique", "IBUPROFENE")])
    assert avec == {"id": "EI-005", "passages": 2, "avec_preuve": 1, "ok": True}
    assert not verifier(Q, [passage("Nausées.")])["ok"]                      # rubrique trouvée, pas le terme
    assert not verifier(Q, [passage("acidose lactique", section_num="4.2")])["ok"]   # mauvaise rubrique
    sans_termes = verifier({**Q, "termes_preuve": []}, [passage("Nausées.")])
    assert sans_termes["avec_preuve"] is None and sans_termes["ok"]


def test_jeu_gold_bien_forme():
    with open(GOLD, encoding="utf-8") as f:
        questions = [json.loads(ligne) for ligne in f if ligne.strip()]
    effets = [q for q in questions if q["type"] == "effets_indesirables"]
    assert len(effets) == 50 and len({q["id"] for q in questions}) == len(questions)
    assert all(isinstance(q.get("termes_preuve", []), list) for q in effets)
    assert sum(bool(q.get("termes_preuve")) for q in effets) == 34
