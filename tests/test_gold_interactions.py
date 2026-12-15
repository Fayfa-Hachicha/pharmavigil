"""Questions gold IN (interactions) et HC (hors corpus) : construction et fichier versionné."""
import json

from eval.construire_gold_interactions import construire, ecrire
from eval.interactions import PAIRES
from eval.run_retrieval import GOLD

PAIRE = {"id": "P07", "molecule_a": "ACIDE ACETYLSALICYLIQUE", "molecule_b": "EDOXABAN", "niveau": "contre-indiquée",
         "page": 4, "entree": "ACIDE ACETYLSALICYLIQUE + ANTICOAGULANTS ORAUX"}
NEGATIVE = {"id": "P31", "molecule_a": "PERINDOPRIL", "molecule_b": "PANTOPRAZOLE", "niveau": "aucune", "page": None,
            "entree": None}


def termes_factices(b, a):
    return ["ANTICOAGULANTS ORAUX", b]


def test_construire():
    questions = construire([PAIRE, NEGATIVE], termes_factices)
    interactions = [q for q in questions if q["type"] == "interactions"]
    assert len(interactions) == 1                                   # pas de question pour une paire sans interaction
    q = interactions[0]
    assert q["id"] == "IN-001" and q["paire"] == "P07" and q["drug"] == "ACIDE ACETYLSALICYLIQUE"
    assert q["drug_b"] == "EDOXABAN" and q["niveau_attendu"] == "contre-indiquée" and q["answerable"]
    assert q["reference_answer"].startswith("Association contre-indiquée") and "p. 4 :" in q["reference_answer"]
    assert "édoxaban" in q["question"] and q["termes_preuve"] == ["anticoagulants oraux", "edoxaban"]
    hc = [q for q in questions if q["type"] == "hors_corpus"]
    assert len(hc) == 20 and not any(q["answerable"] for q in hc)
    assert all(q["valide_par"] == "fayfa" for q in hc[:17])
    assert all(q["statut"] == "brouillon" and q["valide_par"] is None for q in hc[17:])
    assert [q["id"] for q in hc[:2]] == ["HC-001", "HC-002"]
    assert hc[0]["reference_answer"] == "Abstention attendue : aucune notice ni aucun RCP de l'aténolol dans le corpus."


def test_ecrire_remplace_seulement_in_et_hc(tmp_path):
    chemin = tmp_path / "questions.jsonl"
    garde = {"id": "IG-001", "question": "q"}
    chemin.write_text("\n".join(json.dumps(q) for q in [garde, {"id": "IN-001", "question": "ancienne"}]) + "\n",
                      encoding="utf-8")
    ecrire(construire([PAIRE], termes_factices), chemin)
    lignes = [json.loads(ligne) for ligne in chemin.read_text(encoding="utf-8").splitlines()]
    assert lignes[0] == garde and len(lignes) == 1 + 1 + 20
    assert [q["question"] for q in lignes if q["id"] == "IN-001"] != ["ancienne"]


def test_ecrire_garde_une_validation(tmp_path):
    chemin = tmp_path / "questions.jsonl"
    validee = {**construire([PAIRE], termes_factices)[0], "statut": "validée", "valide_par": "yosra"}
    chemin.write_text(json.dumps(validee, ensure_ascii=False) + "\n", encoding="utf-8")
    ecrire(construire([PAIRE], termes_factices), chemin)
    q = json.loads(chemin.read_text(encoding="utf-8").splitlines()[0])
    assert (q["id"], q["statut"], q["valide_par"]) == ("IN-001", "validée", "yosra")


def test_fichier_gold_interactions_et_hors_corpus():
    questions = [json.loads(ligne) for ligne in GOLD.read_text(encoding="utf-8").splitlines() if ligne.strip()]
    interactions = [q for q in questions if q["type"] == "interactions"]
    hc = [q for q in questions if q["type"] == "hors_corpus"]
    assert len(interactions) == 30 and len(hc) == 20
    assert len({q["id"] for q in questions}) == len(questions)
    paires = {p["id"]: p for p in json.loads(PAIRES.read_text(encoding="utf-8"))["paires"]}
    for q in interactions:                                          # référence = paire validée à la main
        p = paires[q["paire"]]
        assert (q["drug"], q["drug_b"], q["niveau_attendu"]) == (p["molecule_a"], p["molecule_b"], p["niveau"])
        assert f"p. {p['page']} :" in q["reference_answer"] and q["termes_preuve"]
    assert not any(q["answerable"] for q in hc)
    assert {q["motif"] for q in hc} == {"molecule_hors_corpus", "information_absente", "hors_sujet"}
    assert all(q["auteur"] == "fayfa" for q in interactions + hc)
    assert all(q["statut"] == "validée" and q["valide_par"] == "fayfa" for q in hc[:17])
    assert all(q["statut"] == "brouillon" for q in hc[17:])
