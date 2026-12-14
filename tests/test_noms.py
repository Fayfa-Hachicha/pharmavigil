"""Tests de la résolution des noms de médicaments (interactions/noms.py), sur de petits répertoires."""
import pytest

from interactions.noms import (
    HorsPerimetre,
    NomAmbigu,
    NomInconnu,
    Repertoire,
    Specialite,
    a_l_endroit,
    charger_repertoire,
    specialites_bdpm,
    specialites_corpus,
)


@pytest.fixture
def repertoire():
    b = "ANSM BDPM"
    return Repertoire([
        Specialite("ADVIL 200 mg, comprimé enrobé", ("IBUPROFENE",), b),
        Specialite("COUMADINE 2 mg, comprimé sécable", ("WARFARINE SODIQUE", "WARFARINE"), b),
        Specialite("KARDEGIC 75 mg, poudre", ("ACETYLSALICYLATE DE DL-LYSINE", "ACIDE ACETYLSALICYLIQUE"), b),
        Specialite("ASPIRINE DU RHONE 500 mg, comprimé à croquer", ("ACETYLSALICYLIQUE (ACIDE)",), b),
        Specialite("DAFALGAN 1000 mg, comprimé", ("PARACETAMOL",), b),
        Specialite("DAFALGAN CODEINE, comprimé", ("PARACETAMOL", "PHOSPHATE DE CODEINE HEMIHYDRATE"), b),
        Specialite("MIXTO 10 mg, comprimé", ("SERTRALINE",), b),
        Specialite("MIXTO 20 mg, comprimé", ("FLUOXETINE",), b),
        Specialite("SPASFON 80 mg, comprimé", ("PHLOROGLUCINOL HYDRATE",), b),
        Specialite("ATENOLOL ARROW 50 mg, comprimé", ("ATENOLOL",), b),
        Specialite("SANSCOMPO 5 mg, comprimé", (), b),
        Specialite("SANSCOMPO 10 mg, comprimé", ("ZOLPIDEM (TARTRATE DE)",), b),
    ])


@pytest.mark.parametrize("nom, molecules, par", [
    ("warfarine", ["WARFARINE"], "dci"),
    ("WARFARINE", ["WARFARINE"], "dci"),
    ("Ibuprofène", ["IBUPROFENE"], "dci"),
    ("ibuprofen", ["IBUPROFENE"], "dci"),                    # nom anglais
    ("acide valproïque", ["VALPROATE"], "dci"),              # synonyme
    ("Advil", ["IBUPROFENE"], "specialite"),
    ("advil", ["IBUPROFENE"], "specialite"),
    ("Coumadine", ["WARFARINE"], "specialite"),
    ("Kardégic", ["ACIDE ACETYLSALICYLIQUE"], "specialite"),  # fraction thérapeutique
    ("aspirine du Rhône", ["ACIDE ACETYLSALICYLIQUE"], "specialite"),   # écriture inversée
    ("Dafalgan", ["PARACETAMOL"], "specialite"),              # pas DAFALGAN CODEINE
    ("Dafalgan codéine", ["CODEINE", "PARACETAMOL"], "specialite"),
    ("paracétamol + codéine", ["CODEINE", "PARACETAMOL"], "association"),
    ("paracetamol et codeine", ["CODEINE", "PARACETAMOL"], "association"),
    ("Sanscompo", ["ZOLPIDEM"], "specialite"),                # spécialité sans composition ignorée
    ("warfarine sodique", ["WARFARINE"], "substance"),
])
def test_resolution(repertoire, nom, molecules, par):
    r = repertoire.resoudre(nom)
    assert (r.molecules, r.par) == (molecules, par)


def test_specialites_citees(repertoire):
    r = repertoire.resoudre("Coumadine")
    assert r.specialites == ["COUMADINE 2 mg, comprimé sécable"] and r.sources == ["ANSM BDPM"]


@pytest.mark.parametrize("nom, erreur, motif", [
    ("xyzzy", NomInconnu, "inconnu"),
    ("", NomInconnu, "vide"),
    ("   ", NomInconnu, "vide"),
    ("Spasfon", HorsPerimetre, "hors du périmètre"),
    ("aténolol", HorsPerimetre, "hors du périmètre"),
    ("phloroglucinol hydrate", HorsPerimetre, "substance hors du périmètre"),
    ("Mixto", NomAmbigu, "plusieurs compositions"),
])
def test_erreurs(repertoire, nom, erreur, motif):
    with pytest.raises(erreur, match=motif):
        repertoire.resoudre(nom)


@pytest.fixture
def repertoire_thesaurus():
    """Avec l'index des substances du thésaurus : les substances hors corpus qui y figurent sont acceptées."""
    b = "ANSM BDPM"
    return Repertoire([
        Specialite("TENORMINE 100 mg, comprimé", ("ATENOLOL",), b),
        Specialite("TENORETIC 50 mg/12,5 mg, comprimé", ("ATENOLOL", "CHLORTALIDONE"), b),
        Specialite("ASPIRINE ARROW 100 mg, comprimé", ("ACIDE ACETYLSALICYLIQUE",), b),
        Specialite("ASPIRINE UPSA VITAMINEE C, comprimé", ("ACIDE ACETYLSALICYLIQUE", "ACIDE ASCORBIQUE"), b),
        Specialite("CLARADOL 500 mg CAFEINE, comprimé", ("PARACETAMOL", "CAFEINE"), b),
        Specialite("SPASFON 80 mg, comprimé", ("PHLOROGLUCINOL HYDRATE",), b),
        Specialite("DEPAKINE 500 mg, comprimé", ("VALPROATE DE SODIUM",), b),
    ], index_thesaurus=["ATENOLOL", "CHLORTALIDONE", "ASCORBIQUE (ACIDE)", "CAFEINE", "VALPROATE DE SODIUM",
                        "WARFARINE"])


@pytest.mark.parametrize("nom, molecules, hors_corpus, par", [
    ("aténolol", ["ATENOLOL"], ["ATENOLOL"], "thesaurus"),
    ("Ténormine", ["ATENOLOL"], ["ATENOLOL"], "specialite"),
    ("Tenoretic", ["ATENOLOL", "CHLORTALIDONE"], ["ATENOLOL", "CHLORTALIDONE"], "specialite"),
    ("acide ascorbique", ["ASCORBIQUE (ACIDE)"], ["ASCORBIQUE (ACIDE)"], "thesaurus"),     # écriture inversée
    ("aténolol + warfarine", ["ATENOLOL", "WARFARINE"], ["ATENOLOL"], "association"),
    # la composition se choisit sur les molécules du corpus ; la vitamine C n'est pas dans toutes les aspirines
    ("aspirine", ["ACIDE ACETYLSALICYLIQUE"], [], "specialite"),
    ("Claradol", ["CAFEINE", "PARACETAMOL"], ["CAFEINE"], "specialite"),
    ("Dépakine", ["VALPROATE"], [], "specialite"),           # sel d'une molécule du corpus : pas compté deux fois
    ("warfarine", ["WARFARINE"], [], "dci"),                  # molécule du corpus : DCI_CIBLES d'abord
])
def test_substances_du_thesaurus(repertoire_thesaurus, nom, molecules, hors_corpus, par):
    r = repertoire_thesaurus.resoudre(nom)
    assert (r.molecules, r.hors_corpus, r.par) == (molecules, hors_corpus, par)


def test_hors_perimetre_ni_corpus_ni_thesaurus(repertoire_thesaurus):
    with pytest.raises(HorsPerimetre, match="ni de l'index des substances du thésaurus"):
        repertoire_thesaurus.resoudre("Spasfon")


def test_hors_perimetre_et_inconnu_sont_distincts(repertoire):
    assert not issubclass(HorsPerimetre, NomInconnu) and not issubclass(NomInconnu, HorsPerimetre)


def test_a_l_endroit():
    assert a_l_endroit("ACETYLSALICYLIQUE (ACIDE)") == "ACIDE ACETYLSALICYLIQUE"
    assert a_l_endroit("PARACETAMOL") == "PARACETAMOL"


def test_specialites_corpus():
    payloads = [{"drug_name": "Eliquis", "dci": "APIXABAN"},
                {"drug_name": "DAFALGAN CODEINE, comprimé", "dci": "PARACETAMOL / CODEINE (PHOSPHATE DE) HEMIHYDRATE"},
                {"drug_name": "Eliquis", "dci": "APIXABAN"}]
    specialites = specialites_corpus(payloads)
    assert [(s.nom, s.molecules) for s in specialites] == [
        ("Eliquis", ("APIXABAN",)), ("DAFALGAN CODEINE, comprimé", ("CODEINE", "PARACETAMOL"))]


def test_specialites_bdpm_et_repertoire(tmp_path):
    # mêmes formats que la base publique : tabulations, latin-1, sans en-tête
    (tmp_path / "CIS_bdpm.txt").write_text(
        "60000001\tKARDEGIC 75 mg, poudre\tpoudre\torale\tAutorisation active\tProcédure nationale\tCommercialisée\n"
        "60000002\tZOLOFT 50 mg, gélule\tgélule\torale\tAutorisation active\tProcédure nationale\tCommercialisée\n",
        encoding="latin-1")
    (tmp_path / "CIS_COMPO_bdpm.txt").write_text(
        "60000001\tpoudre\t1\tACÉTYLSALICYLATE DE DL-LYSINE\t75 mg\tun sachet\tSA\t1\n"
        "60000001\tpoudre\t2\tACIDE ACÉTYLSALICYLIQUE\t75 mg\tun sachet\tFT\t1\n"
        "60000001\tpoudre\t3\tGLYCINE\t\t\tEX\t\n"
        "60000002\tgélule\t4\tCHLORHYDRATE DE SERTRALINE\t56 mg\tune gélule\tSA\t1\n",
        encoding="latin-1")
    specialites = specialites_bdpm(tmp_path)
    assert [(s.nom, s.molecules) for s in specialites] == [
        ("KARDEGIC 75 mg, poudre", ("ACIDE ACETYLSALICYLIQUE",)), ("ZOLOFT 50 mg, gélule", ("SERTRALINE",))]
    assert "GLYCINE" not in specialites[0].substances
    repertoire = Repertoire(specialites)
    assert repertoire.resoudre("Zoloft").molecules == ["SERTRALINE"]


def test_charger_repertoire_sans_source():
    r = charger_repertoire([{"drug_name": "ADVIL 200 mg", "dci": "IBUPROFENE"}], sources=())
    assert r.resoudre("Advil").sources == ["corpus"]
