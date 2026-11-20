"""Tests du jeu de paires d'interactions (lecture du thésaurus, import de la validation)."""
from eval.import_validation import appliquer
from eval.thesaurus import cle, niveaux_de


def test_niveaux_du_thesaurus():
    assert niveaux_de("CONTRE-INDICATION") == ["contre-indiquée"]
    assert niveaux_de("Association DECONSEILLEE") == ["déconseillée"]
    assert niveaux_de("Précaution d'emploi") == ["précaution d'emploi"]
    assert niveaux_de("A prendre en compte") == ["à prendre en compte"]
    assert niveaux_de("CI - ASDEC - APEC") == ["contre-indiquée", "déconseillée", "à prendre en compte"]
    assert niveaux_de("Texte quelconque") == []


def test_cle():
    assert cle("Anti-inflammatoires non stéroïdiens") == "ANTI-INFLAMMATOIRES NON STEROIDIENS"
    assert cle("médicaments, bradykinine et angio-œdème Page 33 sur 43") == "MEDICAMENTS, BRADYKININE ET ANGIO-OEDEME"


def _paire(i, groupe="reglage", niveau="déconseillée"):
    return {"id": f"P{i:02d}", "molecule_a": "A", "molecule_b": "B", "groupe": groupe, "niveau": niveau, "valide": ""}


def test_import_validation():
    paires = [_paire(1), _paire(2), _paire(3), _paire(4)]
    lignes = {
        "P01": {"valide": "oui", "niveau_corrige": "", "commentaire": ""},
        "P02": {"valide": "Non", "niveau_corrige": "", "commentaire": "pas dans le thésaurus"},
        "P03": {"valide": "oui", "niveau_corrige": "Précaution d'emploi", "commentaire": "p. 31"},
        "P04": {"valide": "", "niveau_corrige": "", "commentaire": ""},
    }
    gardees, compte = appliquer(paires, lignes)
    assert [p["id"] for p in gardees] == ["P01", "P03", "P04"]          # P02 retirée
    assert gardees[1]["niveau"] == "précaution d'emploi" and gardees[1]["niveau_initial"] == "déconseillée"
    assert gardees[1]["commentaire"] == "p. 31"
    assert (compte["validees"], compte["corrigees"], compte["retirees"], compte["a_valider"]) == (2, 1, 1, 1)


def test_import_niveau_inconnu_signale():
    _, compte = appliquer([_paire(1)], {"P01": {"valide": "oui", "niveau_corrige": "grave", "commentaire": ""}})
    assert compte["erreurs"] and "grave" in compte["erreurs"][0]


def test_motifs_de_classe():
    import re

    from eval.interactions import en_regex, variantes_classe
    assert variantes_classe("MACROLIDES (SAUF SPIRAMYCINE)") == ["MACROLIDES"]
    assert variantes_classe("INHIBITEURS DE L'HMG-COA REDUCTASE (STATINES)") == [
        "INHIBITEURS DE L'HMG-COA REDUCTASE", "STATINES"]
    assert variantes_classe("DIURETIQUES EPARGNEURS DE POTASSIUM (SEULS OU ASSOCIES)") == [
        "DIURETIQUES EPARGNEURS DE POTASSIUM"]
    oraux = re.compile(en_regex("ANTICOAGULANTS ORAUX"))
    assert oraux.search("LES ANTICOAGULANTS ORAUX") and oraux.search("UN ANTICOAGULANT ORAUX")
    assert re.search(en_regex("STATINES"), "UNE STATINE.")
    assert re.search(en_regex("AINS"), "LES AINS PEUVENT") and not re.search(en_regex("AINS"), "CERTAINS")
