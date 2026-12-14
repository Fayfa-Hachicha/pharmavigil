"""Outil extract_side_effects et règles de gravité (sans index ni modèle)."""
import pytest
from bs4 import BeautifulSoup

from classifier.regles import gravite_par_regles
from mcp_server.tools.extract_side_effects import (
    ErreurParametre,
    effets_html,
    effets_tableau,
    effets_texte,
    extract_side_effects,
    frequence_de,
    libelles,
    passages_effets,
)
from rag.types import Passage

# Tableau 4.8 au format réel du RCP de DOLIPRANE (CIS 60234100) : une colonne par fréquence, appels de note
TABLEAU = """
<table>
<tr><td><p>Classe de système d’organes</p></td>
    <td><p><b>Rare </b></p><p><b>(³ 1/10 000 à </b></p><p>&lt; 1/1 000)</p></td>
    <td><p><b>Très rare </b></p><p>(&lt; 1/10 000)</p></td>
    <td><p>Fréquence indéterminée</p></td></tr>
<tr><td><p>Affections hématologiques et du système lymphatique</p></td><td></td>
    <td><p>Thrombopénie, Leucopénie, </p><p>Neutropénie</p></td><td></td></tr>
<tr><td><p>Affections du système immunitaire</p></td><td><p>Réactions d’hypersensibilité<sup>1</sup></p></td><td></td>
    <td><p>Réaction anaphylactique (dont hypotension)<sup>1</sup>, Choc anaphylactique<sup>1</sup>,
    Angioedème (œdème de Quincke)<sup>1</sup></p></td></tr>
<tr><td><p>Affections gastro-intestinales</p></td><td><p>Diarrhées,</p><p>Douleurs abdominales.</p></td><td></td><td></td></tr>
<tr><td colspan="4"><p>1 Leur survenue impose l’arrêt immédiat et définitif de ce médicament.</p></td></tr>
</table>"""

PAGE = f"""<div id="tabpanel-rcp-panel"><div id="contenu">
<p class="AmmAnnexeTitre2">4.7. Effets sur l'aptitude à conduire</p><p>Sans objet.</p>
<table><tr><td>Rare</td><td>Très rare</td></tr><tr><td>Hors rubrique</td><td>ignoré</td></tr></table>
<p class="AmmAnnexeTitre2">4.8. Effets indésirables</p>
<p>Les effets indésirables sont classés par système-organe.</p>
{TABLEAU}
<p class="AmmAnnexeTitre2">4.9. Surdosage</p>
<table><tr><td>Rare</td><td>Très rare</td></tr><tr><td>Affections</td><td>Après la rubrique</td></tr></table>
</div></div>"""

NOTICE = """Comme tous les médicaments, ce médicament peut provoquer des effets indésirables, mais ils ne surviennent pas systématiquement chez tout le monde.
Effets indésirables rares : peuvent affecter jusqu'à 1 personne sur 1 000
· rougeur de la peau, éruption cutanée, urticaire. Il faut immédiatement arrêter le traitement, avertir votre médecin.
· diarrhées, douleurs abdominales
Effets indésirables à fréquence indéterminée : la fréquence ne peut pas être estimée à partir des données disponibles
· réaction allergique pouvant se manifester par un brusque gonflement du visage et du cou pouvant entraîner une difficulté à respirer (œdème de Quincke) ou par un malaise brutal (choc anaphylactique). Il faut immédiatement arrêter le traitement.
· anomalie du bilan hépatique."""

LISTE_RCP = """Les fréquences sont définies selon la convention suivante :
Affections gastro-intestinales
Très fréquent : nausées, vomissements, diarrhée
Fréquent : douleurs abdominales
Affections de la peau et du tissu sous-cutané : éruption cutanée
Rare : syndrome de Stevens-Johnson
Déclaration des effets indésirables suspectés
https://signalement.social-sante.gouv.fr/"""

# Tableau linéarisé (texte indexé) : la colonne de chaque effet est perdue
LINEARISE = """Classe de système d’organes
Rare
(³ 1/10 000 à
< 1/1 000)
Très rare
(< 1/10 000)
Fréquence indéterminée
Affections hématologiques et du système lymphatique
Thrombopénie, Leucopénie"""


def passage(texte, chunk_id="a" * 16, doc_id="ANSM:60234100:rcp", doc_type="rcp", section_num="4.8",
            molecules=("PARACETAMOL",), dci="PARACETAMOL", drug_name="DOLIPRANE 1000 mg, comprimé", char_start=0):
    meta = {"chunk_id": chunk_id, "text": texte, "doc_id": doc_id, "doc_type": doc_type, "section_num": section_num,
            "section": "4.8. Effets indésirables", "molecules": list(molecules), "dci": dci, "drug_name": drug_name,
            "source": "ANSM", "url": "https://base-donnees-publique.medicaments.gouv.fr/x", "page": None,
            "char_start": char_start, "revision_date": "2026-08-10", "position": 0}
    return meta


@pytest.mark.parametrize("texte, attendu", [
    ("Rare (³ 1/10 000 à < 1/1 000)", ("rare", "(³ 1/10 000 à < 1/1 000)")),
    ("Très fréquent : nausées", ("très fréquent", ": nausées")),
    ("Peu fréquents", ("peu fréquent", "")),
    ("Effets indésirables très rares : peuvent affecter", ("très rare", ": peuvent affecter")),
    ("Fréquence indéterminée", ("fréquence indéterminée", "")),
    ("Effets indésirables à fréquence indéterminée : la fréquence", ("fréquence indéterminée", ": la fréquence")),
    ("Very common: headache", ("très fréquent", ": headache")),
    ("Rash cutané", (None, "Rash cutané")),
    ("Raréfaction capillaire", (None, "Raréfaction capillaire")),
])
def test_frequence_de(texte, attendu):
    assert frequence_de(texte) == attendu


@pytest.mark.parametrize("texte, attendu", [
    ("Diarrhées, Douleurs abdominales.", ["Diarrhées", "Douleurs abdominales"]),
    ("Réaction anaphylactique (dont hypotension) 1, Choc anaphylactique 1",
     ["Réaction anaphylactique (dont hypotension)", "Choc anaphylactique"]),
    ("rougeur de la peau, éruption cutanée, urticaire. Il faut immédiatement arrêter le traitement.",
     ["Rougeur de la peau", "Éruption cutanée", "Urticaire"]),
    (("réaction allergique pouvant se manifester par un brusque gonflement du visage et du cou pouvant "
      "entraîner une difficulté à respirer (œdème de Quincke) ou par un malaise brutal (choc anaphylactique)."),
     ["Œdème de Quincke", "Choc anaphylactique"]),
    ("Leur survenue impose l’arrêt immédiat", []),
    ("Déclaration des effets indésirables suspectés", []),
    ("1", []),
])
def test_libelles(texte, attendu):
    assert libelles(texte) == attendu


def test_tableau_en_colonnes():
    effets = effets_tableau(BeautifulSoup(TABLEAU, "html.parser").table)
    assert ("Thrombopénie", "très rare", "Affections hématologiques et du système lymphatique") in effets
    assert ("Neutropénie", "très rare", "Affections hématologiques et du système lymphatique") in effets
    assert ("Réactions d’hypersensibilité", "rare", "Affections du système immunitaire") in effets
    assert ("Choc anaphylactique", "fréquence indéterminée", "Affections du système immunitaire") in effets
    assert ("Douleurs abdominales", "rare", "Affections gastro-intestinales") in effets
    assert not any("survenue" in e for e, _, _ in effets)     # ligne de notes sur toute la largeur
    assert len(effets) == 9


def test_tableau_en_lignes():
    html = """<table><tr><td>Classe d'organes</td><td>Fréquence</td><td>Effet</td></tr>
    <tr><td rowspan="2">Affections gastro-intestinales</td><td>Fréquent</td><td>Nausées, vomissements</td></tr>
    <tr><td>Rare</td><td>Pancréatite</td></tr></table>"""
    effets = effets_tableau(BeautifulSoup(html, "html.parser").table)
    assert effets == [("Nausées", "fréquent", "Affections gastro-intestinales"),
                      ("Vomissements", "fréquent", "Affections gastro-intestinales"),
                      ("Pancréatite", "rare", "Affections gastro-intestinales")]


def test_html_seulement_la_rubrique_48():
    effets = effets_html(PAGE)
    assert len(effets) == 9
    assert not any(e in ("Hors rubrique", "Après la rubrique", "Ignoré") for e, _, _ in effets)


def test_texte_notice():
    effets = [(e, f) for e, f, _, _ in effets_texte([Passage.depuis_payload(passage(NOTICE), 1.0)])]
    assert effets == [("Rougeur de la peau", "rare"), ("Éruption cutanée", "rare"), ("Urticaire", "rare"),
                      ("Diarrhées", "rare"), ("Douleurs abdominales", "rare"),
                      ("Œdème de Quincke", "fréquence indéterminée"),
                      ("Choc anaphylactique", "fréquence indéterminée"),
                      ("Anomalie du bilan hépatique", "fréquence indéterminée")]


def test_texte_liste_rcp_avec_classes():
    effets = [(e, f, c) for e, f, c, _ in effets_texte([Passage.depuis_payload(passage(LISTE_RCP), 1.0)])]
    assert effets == [
        ("Nausées", "très fréquent", "Affections gastro-intestinales"),
        ("Vomissements", "très fréquent", "Affections gastro-intestinales"),
        ("Diarrhée", "très fréquent", "Affections gastro-intestinales"),
        ("Douleurs abdominales", "fréquent", "Affections gastro-intestinales"),
        ("Éruption cutanée", "fréquent", "Affections de la peau et du tissu sous-cutané"),
        ("Syndrome de Stevens-Johnson", "rare", "Affections de la peau et du tissu sous-cutané"),
    ]


def test_tableau_linearise_ne_devine_pas_la_frequence():
    effets = [(e, f) for e, f, _, _ in effets_texte([Passage.depuis_payload(passage(LINEARISE), 1.0)])]
    assert effets == [("Thrombopénie", "non précisée"), ("Leucopénie", "non précisée")]


@pytest.mark.parametrize("effet, gravite", [
    ("Choc anaphylactique", "grave"), ("Syndrome de Stevens-Johnson", "grave"), ("Agranulocytose", "grave"),
    ("Réactions cutanées graves", "grave"), ("Angioedème (œdème de Quincke)", "grave"),
    ("Thrombopénie", "modéré"), ("Urticaire", "modéré"), ("Augmentation des enzymes hépatiques", "modéré"),
    ("Nausées", "bénin"), ("Céphalées", "bénin"), ("Douleurs abdominales", "bénin"),
    ("Diarrhée sévère", "grave"), ("Alopécie", "modéré"), ("Xérosis", "non classé"),
])
def test_gravite_par_regles(effet, gravite):
    assert gravite_par_regles(effet) == gravite


PAYLOADS = [
    passage("Rare : purpura", chunk_id="b" * 16, doc_id="ANSM:1:rcp", dci="ACIDE ACETYLSALICYLIQUE / PARACETAMOL",
            molecules=("ACIDE ACETYLSALICYLIQUE", "PARACETAMOL"), drug_name="ACTRON, comprimé"),
    passage("Effets indésirables rares : peuvent affecter\n· urticaire", chunk_id="c" * 16, doc_id="ANSM:2:notice",
            doc_type="notice", section_num="4"),
    passage("Fréquent : nausées", chunk_id="d" * 16, doc_id="ANSM:60234100:rcp", char_start=0),
    passage("Rare : choc anaphylactique", chunk_id="e" * 16, doc_id="ANSM:60234100:rcp", char_start=50),
    passage("Posologie : 1 g", chunk_id="f" * 16, doc_id="ANSM:60234100:rcp", section_num="4.2"),
    passage("Fréquent : céphalées", chunk_id="g" * 16, doc_id="ANSM:3:rcp", dci="IBUPROFENE",
            molecules=("IBUPROFENE",), drug_name="NUROFEN 200 mg"),
]


def test_choix_du_document():
    passages, echec = passages_effets(PAYLOADS, "paracétamol")
    assert echec is None
    # substance seule, RCP (pas la notice ni Actron), rubrique 4.8 seulement, dans l'ordre du texte
    assert [p.chunk_id for p in passages] == ["d" * 16, "e" * 16]
    notice, _ = passages_effets(PAYLOADS, "paracétamol", doc_type="notice")
    assert [p.chunk_id for p in notice] == ["c" * 16]


def test_extract_side_effects_texte_trie_par_gravite(tmp_path):
    res = extract_side_effects(PAYLOADS, "Doliprane", dossier_html=tmp_path)
    assert res.methode == "texte" and res.drug_name.startswith("DOLIPRANE")
    assert [(e.effet, e.frequence, e.gravite) for e in res.effets] == [
        ("Choc anaphylactique", "rare", "grave"), ("Nausées", "fréquent", "bénin")]
    assert res.effets[0].chunk_id == "e" * 16
    assert {s.chunk_id for s in res.sources} == {"d" * 16, "e" * 16}
    par_frequence = extract_side_effects(PAYLOADS, "paracétamol", tri="frequence", dossier_html=tmp_path)
    assert [e.effet for e in par_frequence.effets] == ["Nausées", "Choc anaphylactique"]


def test_extract_side_effects_lit_les_tableaux_html(tmp_path):
    (tmp_path / "60234100.html").write_text(PAGE, encoding="utf-8")
    res = extract_side_effects(PAYLOADS, "paracétamol", dossier_html=tmp_path)
    assert res.methode == "tableaux_html" and res.nb_effets == 9
    assert res.effets[0].gravite == "grave"


def test_medicament_inconnu_et_parametres(tmp_path):
    res = extract_side_effects(PAYLOADS, "Zorglub", dossier_html=tmp_path)
    assert res.nb_effets == 0 and "introuvable" in res.message
    with pytest.raises(ErreurParametre):
        extract_side_effects(PAYLOADS, "  ")


def test_tableau_effet_puis_frequence_par_indication():
    """RCP du losartan : classe seule sur sa ligne, puis « effet | fréquence dans chaque indication »."""
    html = """<table><tr><td>Effet indésirable</td><td>Hypertension</td><td>Insuffisance cardiaque</td></tr>
    <tr><td>Affections du système nerveux</td><td></td><td></td></tr>
    <tr><td>Vertiges</td><td>Fréquent</td><td>Fréquent</td></tr>
    <tr><td>Somnolence</td><td>Peu fréquent</td><td></td></tr>
    <tr><td>Migraine</td><td>Rare</td><td>Peu fréquent</td></tr></table>"""
    effets = effets_tableau(BeautifulSoup(html, "html.parser").table)
    assert effets == [("Vertiges", "fréquent", "Affections du système nerveux"),
                      ("Somnolence", "peu fréquent", "Affections du système nerveux"),
                      ("Migraine", "peu fréquent", "Affections du système nerveux")]   # la fréquence la plus haute


def test_notice_pdf_puces_et_en_tetes_sur_une_ligne():
    texte = ("Très fréquents (pouvant affecter plus de 1 personne sur 10)\n• Nausées – cela disparaît généralement "
             "avec le temps • Diarrhées Fréquents (pouvant affecter jusqu’à 1 personne sur 10) • Vomissement "
             "• Inflammation du pancréas (pancréatite aiguë) qui peut causer une sévère douleur (voir rubrique 4.4).")
    effets = [(e, f) for e, f, _, _ in effets_texte([Passage.depuis_payload(passage(texte), 1.0)])]
    assert effets == [("Nausées", "très fréquent"), ("Diarrhées", "très fréquent"), ("Vomissement", "fréquent"),
                      ("Pancréatite aiguë", "fréquent")]


@pytest.mark.parametrize("texte, attendu", [
    ("Diarrhées et nausées", ["Diarrhées", "Nausées"]),
    ("Dermatite bulleuse et exfoliative", ["Dermatite bulleuse et exfoliative"]),
    ("Prolongation du temps de saignement et du temps de Quick (voir rubrique 4.4)",
     ["Prolongation du temps de saignement et du temps de Quick"]),
    ("Des réactions allergiques sévères, incluant œdème de Quincke", ["Réactions allergiques sévères", "Œdème de Quincke"]),
    ("Très exceptionnelles : thrombopénie", ["Thrombopénie"]),
    ("Fréquent Peu fréquent Fréquent", []),
    ("AVC et de", []),
])
def test_libelles_cas_reels(texte, attendu):
    assert libelles(texte) == attendu
