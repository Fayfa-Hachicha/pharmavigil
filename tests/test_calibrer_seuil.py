"""Calibration du seuil d'abstention : partage, choix du seuil et mesures, sans modèle."""
from eval.calibrer_seuil import choisir_seuil, lire_toutes, mesurer, partager, resume_scores, scorer
from rag.types import Passage


def ligne(id_, score, answerable=True, type_="info_generale"):
    return {"id": id_, "type": type_, "answerable": answerable, "score_max": score}


def test_partager_stratifie_et_reproductible():
    questions = [{"id": f"IG-{i:03d}", "type": "info_generale"} for i in range(9)]
    questions += [{"id": f"HC-{i:03d}", "type": "hors_corpus"} for i in range(5)]
    cal, test = partager(questions)
    assert len(cal) == 5 + 3 and len(test) == 4 + 2
    assert {q["id"] for q in cal}.isdisjoint({q["id"] for q in test})
    assert partager(list(reversed(questions))) == (cal, test)         # ne dépend pas de l'ordre du fichier


def test_choisir_seuil_respecte_la_cible():
    lignes = [ligne(f"R{i}", s) for i, s in enumerate([0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.15, 0.1])]
    lignes += [ligne("H1", 0.05, False), ligne("H2", 0.12, False)]
    assert choisir_seuil(lignes, 0.0) == 0.1          # aucune question avec réponse sous le seuil
    assert choisir_seuil(lignes, 0.1) == 0.15         # une sur dix tolérée
    assert choisir_seuil([ligne("H", 0.3, False)], 0.05) is None


def test_mesurer():
    lignes = [ligne("R1", 0.9), ligne("R2", 0.1), ligne("H1", 0.05, False, "hors_corpus"),
              ligne("H2", 0.5, False, "hors_corpus")]
    m = mesurer(lignes, 0.2)
    assert m["rappel_abstention"] == 0.5 and m["taux_fausses_abstentions"] == 0.5
    assert m["precision_abstention"] == 0.5
    assert m["par_type"]["hors_corpus"] == {"n": 2, "abstentions": 1}
    assert mesurer([ligne("R1", 0.9)], 0.2)["precision_abstention"] is None   # aucune abstention
    assert resume_scores(lignes)["info_generale"]["max"] == 0.9


def test_scorer_garde_le_meilleur_passage():
    class Faux:
        def rechercher(self, requete, filtres=None, k=5):
            assert filtres is None
            meta = {"chunk_id": "a", "drug_name": "DOLIPRANE", "molecules": ["PARACETAMOL"],
                    "section": "4.2. Posologie", "source": "ANSM", "doc_type": "rcp"}
            return [] if "vide" in requete else [Passage(chunk_id="a", texte="t", score=0.73, meta=meta)]

    questions = [{"id": "IG-001", "type": "info_generale", "answerable": True, "question": "posologie",
                  "drug": "PARACETAMOL", "rubrique": "posologie"},
                 {"id": "HC-001", "type": "hors_corpus", "answerable": False, "question": "vide"}]
    lignes = scorer(questions, Faux())
    assert lignes[0]["score_max"] == 0.73 and lignes[0]["meilleur_chunk_id"] == "a"
    assert lignes[1]["score_max"] == 0.0 and not lignes[1]["meilleur_pertinent"]


def test_lire_toutes_garde_les_non_repondables(tmp_path):
    import json
    chemin = tmp_path / "q.jsonl"
    chemin.write_text("\n".join(json.dumps(q) for q in [{"id": "IG-001", "answerable": True},
                                                         {"id": "HC-001", "answerable": False}]) + "\n",
                      encoding="utf-8")
    assert [q["id"] for q in lire_toutes(chemin)] == ["IG-001", "HC-001"]
