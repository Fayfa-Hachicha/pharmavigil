"""Outil check_interaction : thésaurus factice + passages factices (pas de PDF, pas d'index)."""
import json
from pathlib import Path

import pytest

from eval.thesaurus import THESAURUS, Entree
from mcp_server.tools import check_interaction as ci

ENTREES = [
    Entree("ANTICOAGULANTS ORAUX", "ANTI-INFLAMMATOIRES NON STÉROÏDIENS", ["déconseillée"], 21,
           conduite=["Si l'association ne peut être évitée, surveillance clinique étroite."],
           mecanisme=["Augmentation du risque hémorragique de l'anticoagulant oral."]),
    Entree("ANTI-INFLAMMATOIRES NON STÉROÏDIENS", "ANTICOAGULANTS ORAUX", ["déconseillée"], 24,
           conduite=["Si l'association ne peut être évitée, surveillance clinique étroite."],
           mecanisme=["Augmentation du risque hémorragique de l'anticoagulant oral."]),
    # classe + classe (déconseillée) et entrée spécifique (précaution d'emploi) : la spécifique l'emporte
    Entree("INHIBITEURS DE L'ENZYME DE CONVERSION", "DIURÉTIQUES ÉPARGNEURS DE POTASSIUM", ["déconseillée"], 120,
           mecanisme=["Hyperkaliémie potentiellement létale."]),
    Entree("INHIBITEURS DE L'ENZYME DE CONVERSION", "SPIRONOLACTONE", ["précaution d'emploi"], 121,
           conduite=["Contrôle de la kaliémie."], mecanisme=["Risque d'hyperkaliémie."]),
]
INDEX = {
    "WARFARINE": {"propre": False, "classes": ["ANTICOAGULANTS ORAUX", "ANTIVITAMINES K"]},
    "IBUPROFENE": {"propre": False, "classes": ["ANTI-INFLAMMATOIRES NON STEROIDIENS"]},
    "RAMIPRIL": {"propre": False, "classes": ["INHIBITEURS DE L'ENZYME DE CONVERSION"]},
    "SPIRONOLACTONE": {"propre": True, "classes": ["DIURETIQUES EPARGNEURS DE POTASSIUM"]},
}


def payload(texte, chunk_id, molecule, drug_name, section_num="4.5", niveau=None, avec=None, doc_type="rcp"):
    return {"chunk_id": chunk_id, "text": texte, "doc_id": f"ANSM:{chunk_id}:{doc_type}", "doc_type": doc_type,
            "section_num": section_num, "section": f"{section_num}. Interactions", "molecules": [molecule],
            "dci": molecule, "drug_name": drug_name, "source": "ANSM", "lang": "fr", "atc_code": None,
            "url": "https://base-donnees-publique.medicaments.gouv.fr/x", "page": None, "char_start": 0,
            "char_end": len(texte), "revision_date": "2026-01-01", "niveau": niveau, "interaction_avec": avec}


PAYLOADS = [
    payload("Augmentation du risque hémorragique.", "a" * 16, "IBUPROFENE", "ADVIL 200 mg, comprimé",
            niveau="déconseillée", avec="Anticoagulants oraux"),
    payload("Augmentation du risque hémorragique.", "b" * 16, "IBUPROFENE", "NUROFEN 200 mg, comprimé",
            niveau="déconseillée", avec="Anticoagulants oraux"),          # même texte : gardé une fois
    payload("Avec les AINS : surveillance de l'INR.", "c" * 16, "WARFARINE", "COUMADINE 2 mg, comprimé"),
    payload("Posologie : 1 comprimé.", "d" * 16, "WARFARINE", "COUMADINE 2 mg, comprimé", section_num="4.2"),
    payload("Fréquent : nausées.", "e" * 16, "PARACETAMOL", "DOLIPRANE 1000 mg, comprimé", section_num="4.8"),
    payload("Pas d'interaction connue.", "f" * 16, "AMOXICILLINE", "CLAMOXYL 1 g, comprimé"),
    payload("Associations déconseillées : metformine.", "g" * 16, "AMOXICILLINE", "CLAMOXYL 1 g, comprimé",
            niveau="déconseillée", avec="Metformine"),
    payload("Prudence avec l'amoxicilline.", "h" * 16, "METFORMINE", "GLUCOPHAGE 500 mg, comprimé",
            niveau="précaution d'emploi", avec="Amoxicilline"),
    payload("Kaliémie à surveiller.", "i" * 16, "RAMIPRIL", "TRIATEC 5 mg, comprimé"),
    payload("Avec les IEC : contrôle de la kaliémie.", "j" * 16, "SPIRONOLACTONE", "ALDACTONE 25 mg, comprimé"),
]


@pytest.fixture(autouse=True)
def thesaurus_factice(monkeypatch):
    monkeypatch.setattr(ci, "thesaurus", lambda: (ENTREES, INDEX))


def test_niveau_du_thesaurus_et_sources():
    r = ci.check_interaction(PAYLOADS, "ibuprofène", "Coumadine")
    assert (r.niveau, r.methode) == ("déconseillée", "thesaurus")
    assert r.molecules_a == ["IBUPROFENE"] and r.molecules_b == ["WARFARINE"]
    assert r.conduite.startswith("Si l'association") and "hémorragique" in r.mecanisme
    assert [e.page for e in r.entrees_thesaurus] == [21, 24]
    # côté A : une seule copie du texte identique ; côté B : « AINS » (sigle de la classe) dans le RCP
    assert [p.chunk_id for p in r.passages] == ["a" * 16, "c" * 16]
    assert r.passages[0].interaction_avec == "Anticoagulants oraux"
    assert "p. 21" in r.sources[0] and len(r.sources) == 4
    assert "pas un avis médical" in r.avertissement


def test_entree_specifique_avant_entree_de_classe():
    r = ci.check_interaction(PAYLOADS, "ramipril", "spironolactone")
    assert r.niveau == "précaution d'emploi"
    assert r.entrees_thesaurus[0].partenaire == "SPIRONOLACTONE" and r.conduite == "Contrôle de la kaliémie."


def test_repli_sur_les_notices_quand_le_thesaurus_ne_contient_pas_la_paire():
    r = ci.check_interaction(PAYLOADS, "amoxicilline", "metformine")
    assert (r.niveau, r.methode) == ("déconseillée", "notices")    # le plus grave des passages
    assert {p.chunk_id for p in r.passages} == {"g" * 16, "h" * 16} and not r.entrees_thesaurus


def test_aucune_interaction_trouvee():
    r = ci.check_interaction(PAYLOADS, "paracétamol", "amoxicilline")
    assert (r.niveau, r.methode, r.passages) == ("aucune trouvée", "aucune", [])
    assert "pas une preuve d'absence" in r.message


def test_medicament_inconnu_et_parametres():
    r = ci.check_interaction(PAYLOADS, "Zorglub", "warfarine")
    assert r.niveau == "aucune trouvée" and "Zorglub" in r.message and r.molecules_a == []
    assert "même substance" in ci.check_interaction(PAYLOADS, "warfarine", "Coumadine").message
    with pytest.raises(ci.ErreurParametre):
        ci.check_interaction(PAYLOADS, " ", "warfarine")


def test_sans_pdf_du_thesaurus(monkeypatch):
    def absent():
        raise FileNotFoundError("thesaurus")
    monkeypatch.setattr(ci, "thesaurus", absent)
    r = ci.check_interaction(PAYLOADS, "amoxicilline", "metformine")
    assert r.methode == "notices" and "Thésaurus ANSM absent" in r.message


@pytest.mark.skipif(not Path(THESAURUS).exists(), reason="PDF du thésaurus absent (data/ non versionné)")
def test_paires_validees_a_la_main(monkeypatch):
    """Sur le vrai thésaurus : niveau juste pour les 30 paires validées de eval/interaction_pairs.json."""
    monkeypatch.undo()
    racine = Path(__file__).resolve().parents[1]
    paires = json.loads((racine / "eval" / "interaction_pairs.json").read_text(encoding="utf-8"))["paires"]
    paires = [p for p in paires if p.get("valide") == "oui" and p["niveau"] in ci.NIVEAUX]
    faux = []
    for p in paires:
        retenue, _ = ci.chercher_thesaurus([p["molecule_a"]], [p["molecule_b"]])
        niveau = ci.NIVEAUX[ci._gravite(retenue.niveaux)] if retenue else "aucune trouvée"
        if niveau != p["niveau"]:
            faux.append((p["id"], niveau, p["niveau"]))
    assert len(paires) == 30 and faux == []
