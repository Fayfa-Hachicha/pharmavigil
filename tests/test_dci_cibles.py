"""Tests de la liste des molécules cibles (ne dépend d'aucune donnée téléchargée)."""
import re

from ingestion.dci_cibles import DCI_CIBLES


def test_cles_en_majuscules_sans_accents():
    # les clés sont cherchées telles quelles dans CIS_COMPO_bdpm.txt après suppression des accents
    for cle in DCI_CIBLES:
        assert re.fullmatch(r"[A-Z ]+", cle), cle


def test_noms_anglais_renseignes():
    for cle, en in DCI_CIBLES.items():
        assert en and en == en.lower(), (cle, en)


def test_pas_de_doublon_de_nom_anglais():
    noms = list(DCI_CIBLES.values())
    assert len(noms) == len(set(noms))
