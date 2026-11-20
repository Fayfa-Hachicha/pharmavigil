"""Tests de la liste des molécules cibles (ne dépend d'aucune donnée téléchargée)."""
import re

import pytest
from unidecode import unidecode

from ingestion.dci_cibles import DCI_CIBLES, NOMS_FR, SYNONYMES, cibles_de


def test_cles_en_majuscules_sans_accents():
    # les clés sont cherchées telles quelles dans CIS_COMPO_bdpm.txt après suppression des accents
    for cle in DCI_CIBLES:
        assert re.fullmatch(r"[A-Z ]+", cle), cle


def test_noms_anglais_renseignes():
    for cle, en in DCI_CIBLES.items():
        assert en and en == en.lower(), (cle, en)


def test_noms_francais_avec_accents():
    # un nom par clé, en minuscules, qui redonne la clé une fois les accents retirés
    assert set(NOMS_FR) == set(DCI_CIBLES)
    for cle, nom in NOMS_FR.items():
        assert nom == nom.lower() and unidecode(nom).upper() == cle, (cle, nom)
    assert NOMS_FR["PARACETAMOL"] == "paracétamol" and NOMS_FR["ACIDE ACETYLSALICYLIQUE"] == "acide acétylsalicylique"


def test_pas_de_doublon_de_nom_anglais():
    noms = list(DCI_CIBLES.values())
    assert len(noms) == len(set(noms))


def test_synonymes_rattaches_a_une_cible():

    assert set(SYNONYMES) <= set(DCI_CIBLES)


@pytest.mark.parametrize(("dci", "attendu"), [
    ("SULFATE DE MORPHINE", ["MORPHINE"]),
    ("CHLORHYDRATE D'ETHYLMORPHINE / GRINDELIA (TEINTURE DE)", []),
    ("CHLORHYDRATE D'APOMORPHINE", []),
    ("METHYLPREDNISOLONE", []),
    ("ACETATE DE PREDNISOLONE", ["PREDNISOLONE"]),
    ("DICHLORHYDRATE DE LEVOCETIRIZINE", []),
    ("OMEPRAZOLE MAGNESIUM", ["OMEPRAZOLE"]),
    ("ESOMEPRAZOLE MAGNESIQUE", ["ESOMEPRAZOLE"]),
    ("ACIDE VALPROIQUE / VALPROATE DE SODIUM", ["VALPROATE"]),
    ("VALPROMIDE", []),
    ("LYSINATE D'IBUPROFENE", ["IBUPROFENE"]),
    ("CAFEINE / PARACETAMOL", ["PARACETAMOL"]),
    ("BESILATE D'AMLODIPINE / VALSARTAN", ["AMLODIPINE", "VALSARTAN"]),
])
def test_cibles_par_mot_entier(dci, attendu):
    assert cibles_de(dci) == attendu
