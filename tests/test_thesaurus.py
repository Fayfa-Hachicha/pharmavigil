"""Tests de la lecture du thésaurus ANSM (ingestion/thesaurus.py), du JSON structuré et de la règle du niveau."""
import json

import pymupdf
import pytest

from ingestion.ingest_thesaurus import statistiques
from ingestion.thesaurus import (
    Entree,
    _separer_substances,
    _suite,
    lire_index_classes,
    lire_index_substances,
    lire_thesaurus,
)
from interactions.thesaurus import Thesaurus, charger_thesaurus, interaction_retenue, interactions, sujets_de

GRAS, NORMAL = "hebo", "helv"     # Helvetica-Bold / Helvetica : « Bold » dans le nom de la police


def _pdf(chemin, pages: list[list[tuple[float, float, str, str, float]]]):
    """PDF de test : chaque ligne = (x, y, texte, police, corps)."""
    doc = pymupdf.open()
    for lignes in pages:
        page = doc.new_page()
        for x, y, texte, police, corps in lignes:
            page.insert_text((x, y), texte, fontname=police, fontsize=corps)
    doc.save(chemin)
    return chemin


@pytest.fixture
def thesaurus_pdf(tmp_path):
    return _pdf(tmp_path / "thesaurus.pdf", [[
        (32, 60, "ACIDE ACETYLSALICYLIQUE", GRAS, 10),
        (32, 75, "Voir aussi : antiagrégants plaquettaires - anti-", NORMAL, 7),
        (32, 85, "inflammatoires non stéroïdiens", NORMAL, 7),
        (32, 100, "+ ANTICOAGULANTS ORAUX", GRAS, 8),
        (317, 112, "CI - ASDEC - APEC", GRAS, 7),
        (97, 112, "Majoration du risque hémorragique.", NORMAL, 7),
        (317, 124, "Contre-indication avec des doses anti-inflammatoires.", NORMAL, 7),
        (317, 134, "A prendre en compte avec des doses antiagrégantes.", NORMAL, 7),
        (32, 150, "+ METHOTREXATE", GRAS, 8),
        (317, 162, "CONTRE-INDICATION", GRAS, 7),
        (97, 162, "Majoration de la toxicité hématologique.", NORMAL, 7),
        (284, 820, "3", NORMAL, 7),                        # numéro de page : ignoré
    ], [
        (32, 60, "IBUPROFENE", GRAS, 10),
        (32, 80, "+ ANTICOAGULANTS ORAUX", GRAS, 8),
        (317, 92, "Précaution d'emploi", GRAS, 7),
        (97, 92, "Risque hémorragique.", NORMAL, 7),
        (317, 104, "Surveillance clinique.", NORMAL, 7),
    ]])


def test_lire_thesaurus_separe_mecanisme_et_conduite(thesaurus_pdf):
    entrees, classes = lire_thesaurus(thesaurus_pdf)
    assert [(e.sujet, e.partenaire, e.page) for e in entrees] == [
        ("ACIDE ACETYLSALICYLIQUE", "ANTICOAGULANTS ORAUX", 1), ("ACIDE ACETYLSALICYLIQUE", "METHOTREXATE", 1),
        ("IBUPROFENE", "ANTICOAGULANTS ORAUX", 2)]
    aspirine = entrees[0]
    assert aspirine.niveaux == ["contre-indiquée", "déconseillée", "à prendre en compte"]
    assert aspirine.mecanisme_texte == "Majoration du risque hémorragique."
    assert aspirine.conduite_texte.startswith("Contre-indication avec") and "antiagrégantes" in aspirine.conduite_texte
    assert entrees[1].niveaux == ["contre-indiquée"] and entrees[1].conduite == []
    assert entrees[2].conduite_texte == "Surveillance clinique."
    # « anti- » en fin de ligne est recollé ; le séparateur « - » de la liste est gardé
    assert classes["ACIDE ACETYLSALICYLIQUE"] == ["ANTIAGREGANTS PLAQUETTAIRES", "ANTI-INFLAMMATOIRES NON STEROIDIENS"]


def test_noms_en_gras_sur_deux_lignes(tmp_path):
    chemin = _pdf(tmp_path / "deux_lignes.pdf", [[
        (32, 60, "SUBSTANCES À ABSORPTION RÉDUITE PAR LES TOPIQUES", GRAS, 10),
        (32, 72, "ANTIACIDES ET ADSORBANTS", GRAS, 10),
        (32, 90, "+ TOPIQUES GASTRO-INTESTINAUX, ANTIACIDES ET", GRAS, 8),
        (32, 100, "ADSORBANTS", GRAS, 8),
        (317, 112, "Précaution d'emploi", GRAS, 7),
        (97, 112, "Diminution de l'absorption.", NORMAL, 7),
        (32, 130, "+ FER", GRAS, 8),
        (317, 142, "A prendre en compte", GRAS, 7),
        (97, 142, "Diminution de l'absorption digestive.", NORMAL, 7),
    ]])
    entrees, classes = lire_thesaurus(chemin)
    assert [(e.sujet, e.partenaire) for e in entrees] == [
        ("SUBSTANCES À ABSORPTION RÉDUITE PAR LES TOPIQUES ANTIACIDES ET ADSORBANTS",
         "TOPIQUES GASTRO-INTESTINAUX, ANTIACIDES ET ADSORBANTS"),
        ("SUBSTANCES À ABSORPTION RÉDUITE PAR LES TOPIQUES ANTIACIDES ET ADSORBANTS", "FER")]
    assert list(classes) == ["SUBSTANCES A ABSORPTION REDUITE PAR LES TOPIQUES ANTIACIDES ET ADSORBANTS"]


def test_suite_recolle_les_mots_coupes():
    assert _suite("BÊTA-", "BLOQUANTS") == "BÊTA-BLOQUANTS"
    assert _suite("ANTIVITAMINES K -", "HYPERKALIÉMIANTS") == "ANTIVITAMINES K - HYPERKALIÉMIANTS"
    assert _suite("risque", "hémorragique") == "risque hémorragique"


def test_separer_substances():
    assert _separer_substances("(amoxicilline, ampicilline) Page 9 sur 11") == ["AMOXICILLINE", "AMPICILLINE"]
    assert _separer_substances("(abciximab (c 7e3b fab), acide acetylsalicylique)") == [
        "ABCIXIMAB (C 7E3B FAB)", "ACIDE ACETYLSALICYLIQUE"]
    assert _separer_substances("(adrenaline") == ["ADRENALINE"]
    assert _separer_substances("(sodium (bicarbonate de), trometamol)") == ["SODIUM (BICARBONATE DE)", "TROMETAMOL"]


def test_lire_index_classes(tmp_path):
    chemin = _pdf(tmp_path / "classes.pdf", [[
        (29, 60, "anticoagulants oraux", GRAS, 13),
        (48, 75, "(acenocoumarol, apixaban, warfarine)", NORMAL, 8),
        (29, 95, "pénicillines", GRAS, 13),
        (48, 110, "(amoxicilline, ampicilline,", NORMAL, 8),
        (48, 120, "ticarcilline)", NORMAL, 8),
        (250, 820, "Page 1 sur 1", NORMAL, 8),
    ]])
    assert lire_index_classes(chemin) == {"ANTICOAGULANTS ORAUX": ["ACENOCOUMAROL", "APIXABAN", "WARFARINE"],
                                          "PENICILLINES": ["AMOXICILLINE", "AMPICILLINE", "TICARCILLINE"]}


def test_lire_index_substances(tmp_path):
    chemin = _pdf(tmp_path / "substances.pdf", [[            # mise en page de l'index réel
        (29, 60, "ibuprofène", GRAS, 8),
        (41, 72, "Voir : anti-inflammatoires non stéroïdiens - hyperkaliémiants", NORMAL, 7),
        (29, 90, "métoprolol", GRAS, 8),
        (41, 102, "Voir : bêta-", NORMAL, 7),
        (41, 112, "bloquants (sauf esmolol)", NORMAL, 7),
        (29, 130, "warfarine", GRAS, 8),
        (41, 142, "Interactions en propre + Voir : antivitamines K", NORMAL, 7),
    ]])
    index = lire_index_substances(chemin)
    assert index["IBUPROFENE"] == {"propre": False,
                                   "classes": ["ANTI-INFLAMMATOIRES NON STEROIDIENS", "HYPERKALIEMIANTS"]}
    assert index["METOPROLOL"]["classes"] == ["BETA-BLOQUANTS (SAUF ESMOLOL)"]
    assert index["WARFARINE"] == {"propre": True, "classes": ["ANTIVITAMINES K"]}


def _mini_thesaurus() -> Thesaurus:
    e = [Entree("ANTI-INFLAMMATOIRES NON STÉROÏDIENS", "ANTICOAGULANTS ORAUX", ["déconseillée"], 24,
                mecanisme=["Augmentation du risque hémorragique."], conduite=["Surveillance clinique."]),
         Entree("ANTICOAGULANTS ORAUX", "ANTI-INFLAMMATOIRES NON STÉROÏDIENS", ["déconseillée"], 21),
         Entree("ANTIVITAMINES K", "IBUPROFENE", ["précaution d'emploi"], 30),
         Entree("WARFARINE", "PARACETAMOL", ["à prendre en compte", "précaution d'emploi"], 40)]
    index = {"IBUPROFENE": {"propre": False, "classes": ["ANTI-INFLAMMATOIRES NON STEROIDIENS"]},
             "WARFARINE": {"propre": True, "classes": ["ANTICOAGULANTS ORAUX", "ANTIVITAMINES K"]},
             "PARACETAMOL": {"propre": True, "classes": []}}
    return Thesaurus(entrees=e, index_substances=index, index_classes={}, classes_des_sujets={})


def test_regle_du_niveau_sur_un_petit_thesaurus():
    t = _mini_thesaurus()
    assert sujets_de("IBUPROFENE", t.index_substances) == {"IBUPROFENE", "ANTI-INFLAMMATOIRES NON STEROIDIENS"}
    assert len(interactions("IBUPROFENE", "WARFARINE", t.entrees, t.index_substances)) == 3
    retenue, toutes = interaction_retenue("IBUPROFENE", "WARFARINE", t.entrees, t.index_substances)
    # le plus grave (déconseillée) l'emporte sur l'entrée plus spécifique (précaution d'emploi) ;
    # à égalité, le sujet du côté de A (AINS) passe avant la page la plus basse
    assert retenue.niveaux == ["déconseillée"] and retenue.page == 24 and len(toutes) == 3
    with pytest.raises(ValueError):
        interaction_retenue("IBUPROFENE", "PARACETAMOL", t.entrees, t.index_substances)


def test_json_aller_retour(tmp_path):
    t = _mini_thesaurus()
    d = {"source": {"fichier": "thesaurus.pdf", "url": "https://ansm.sante.fr"},
         "entrees": [e.en_dict() for e in t.entrees], "index_substances": t.index_substances,
         "index_classes": {"ANTICOAGULANTS ORAUX": ["WARFARINE"]}, "classes_des_sujets": {}}
    chemin = tmp_path / "thesaurus.json"
    chemin.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    relu = charger_thesaurus(chemin)
    assert relu.url == "https://ansm.sante.fr" and relu.index_classes == {"ANTICOAGULANTS ORAUX": ["WARFARINE"]}
    assert relu.entrees[0].mecanisme_texte == "Augmentation du risque hémorragique."
    assert relu.entrees[0].conduite_texte == "Surveillance clinique."
    assert relu.entrees[3].niveaux == ["à prendre en compte", "précaution d'emploi"]
    assert interaction_retenue("IBUPROFENE", "WARFARINE", relu.entrees, relu.index_substances)[0].page == 24


def test_charger_thesaurus_absent(tmp_path):
    with pytest.raises(FileNotFoundError, match="ingest_thesaurus"):
        charger_thesaurus(tmp_path / "absent.json")


def test_statistiques():
    t = _mini_thesaurus()
    s = statistiques(t.entrees, {"WARFARINE": ["ANTIVITAMINES K"], "IBUPROFENE": []}, t.index_substances,
                     {"ANTICOAGULANTS ORAUX": ["APIXABAN"]})
    assert s["entrees"] == 4 and s["sujets"] == 2 and s["sujets_avec_voir_aussi"] == 1
    assert s["entrees_sans_mecanisme"] == 3 and s["entrees_sans_conduite"] == 3 and s["entrees_multi_niveaux"] == 1
    assert s["substances_absentes_de_leur_classe"] == ["WARFARINE / ANTICOAGULANTS ORAUX"]
    assert "WARFARINE" not in s["molecules_cibles_absentes"] and "CETIRIZINE" in s["molecules_cibles_absentes"]
