"""Gravité par le classifieur avec repli sur les règles, sans modèle réel."""
import json

from classifier.predire import ANCIENS_NOMS, charger_classifieur, graduer, modele_utilisable
from mcp_server.tools.extract_side_effects import extract_side_effects


def test_graduer_sans_modele_donne_les_regles():
    effets = [{"effet": "Choc anaphylactique"}, {"effet": "Uvéite"}, {"effet": "Nausées"}]
    assert graduer(effets) == [("grave", "regles"), ("non classé", "regles"), ("bénin", "regles")]


def test_graduer_avec_modele_garde_les_graves_des_regles():
    recus = []

    def faux_modele(effets):
        recus.extend(e["effet"] for e in effets)
        return ["bénin"] * len(effets)

    effets = [{"effet": "Choc anaphylactique"}, {"effet": "Uvéite"}, {"effet": "Urticaire"}]
    assert graduer(effets, faux_modele) == [("grave", "regles"), ("bénin", "classifieur"), ("bénin", "classifieur")]
    assert recus == ["Uvéite", "Urticaire"]                 # le « grave » des règles n'est pas soumis au modèle
    assert graduer([{"effet": "Hémorragie"}], lambda _: 1 / 0) == [("grave", "regles")]   # modèle non appelé


def test_modele_utilisable(tmp_path):
    assert not modele_utilisable(tmp_path, "")                          # dossier vide
    (tmp_path / "config.json").write_text("{}", encoding="utf-8")
    fiche = tmp_path / "metriques.json"
    fiche.write_text(json.dumps({"meta": {"etiquettes": "gravite_llm"}}), encoding="utf-8")
    assert not modele_utilisable(tmp_path, "")                          # modèle d'essai refusé par défaut
    assert modele_utilisable(tmp_path, "essai")
    fiche.write_text(json.dumps({"meta": {"etiquettes": "gravite"}}), encoding="utf-8")
    assert modele_utilisable(tmp_path, "") and not modele_utilisable(tmp_path, "0")
    for nom in ("gravite_llm_ref", *ANCIENS_NOMS):                     # référence actuelle et ancien nom
        fiche.write_text(json.dumps({"meta": {"etiquettes": nom}}), encoding="utf-8")
        assert modele_utilisable(tmp_path, "")
    fiche.write_text("pas du json", encoding="utf-8")
    assert not modele_utilisable(tmp_path, "")
    assert charger_classifieur() is None                                # désactivé dans les tests (conftest)


def test_outil_avec_classifieur():
    texte = "Fréquent : nausées, urticaire, uvéite.\nRare : choc anaphylactique, fatigue."
    payloads = [{"chunk_id": "a" * 16, "text": texte, "drug_name": "TESTAMOL 500 mg", "dci": "PARACETAMOL",
                 "molecules": ["PARACETAMOL"], "source": "ANSM", "doc_type": "rcp", "section_num": "4.8",
                 "section": "4.8. Effets indésirables", "url": "https://exemple.test/x", "position": 0,
                 "doc_id": "ANSM:1:rcp"}]
    sans = extract_side_effects(payloads, "paracétamol")
    avec = extract_side_effects(payloads, "paracétamol", classifieur=lambda effets: ["modéré"] * len(effets))
    assert sans.nb_effets == avec.nb_effets >= 3
    assert {e.gravite_methode for e in sans.effets} == {"regles"}
    par_effet = {e.effet.lower(): e for e in avec.effets}
    assert par_effet["choc anaphylactique"].gravite == "grave" and par_effet["choc anaphylactique"].gravite_methode == "regles"
    assert par_effet["uvéite"].gravite == "modéré" and par_effet["uvéite"].gravite_methode == "classifieur"
    assert avec.effets[0].gravite == "grave"                             # tri par gravité conservé
