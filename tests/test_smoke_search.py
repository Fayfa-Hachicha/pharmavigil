"""Tests du filtre de smoke_search (sans Qdrant ni modèle)."""
import pytest

from ingestion.smoke_search import correspond, filtres, normaliser_dci


@pytest.mark.parametrize(("valeur", "attendu"), [
    ("paracetamol", {"molecules": "PARACETAMOL"}),
    ("Paracétamol", {"molecules": "PARACETAMOL"}),
    ("  PARACÉTAMOL ", {"molecules": "PARACETAMOL"}),
    ("acide   acétylsalicylique", {"molecules": "ACIDE ACETYLSALICYLIQUE"}),
    ("chlorhydrate de tramadol", {"molecules": "TRAMADOL"}),
    ("acide valproïque", {"molecules": "VALPROATE"}),
    ("cafeine", {"dci": "CAFEINE"}),            # pas une molécule cible : filtre exact sur dci
])
def test_filtre_dci_normalise(valeur, attendu):
    assert filtres(valeur, None, None) == attendu


def test_normaliser_dci():
    assert normaliser_dci(" Éthyl-morphine\tsodique ") == "ETHYL-MORPHINE SODIQUE"


def test_correspond_liste_et_valeur():
    payload = {"molecules": ["CAFEINE", "PARACETAMOL"], "source": "ANSM", "dci": "CAFEINE / PARACETAMOL"}
    assert correspond(payload, filtres("paracétamol", "ANSM", None))
    assert not correspond(payload, filtres("paracetamol", "EMA", None))
