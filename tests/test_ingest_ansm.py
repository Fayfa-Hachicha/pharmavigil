"""Tests de l'ingestion ANSM.

- Tests unitaires sur de petits extraits HTML reproduisant la structure réelle des pages /extrait :
  ils ne dépendent d'aucune donnée téléchargée (exécutables en CI).
- Contrôles de qualité sur data/processed/chunks_ansm.jsonl : ignorés si le fichier n'existe pas
  (lancer d'abord `python -m ingestion.ingest_ansm`).
"""
from collections import defaultdict

import pytest
from bs4 import BeautifulSoup

from ingestion.dci_cibles import DCI_CIBLES, cibles_de
from ingestion.ingest_ansm import (
    PROCESSED,
    decouper_par_sommaire,
    extraire_atc,
    norm,
    normaliser_entete,
    pourquoi_pas_de_rcp,
)
from ingestion.schema import assembler, lire_jsonl

# ----------------------------------------------------------------------------- tests unitaires
PANEL_RCP = """
<div id="tabpanel-rcp-panel">
  <nav class="fr-sidemenu">
    <a class="fr-sidemenu__link" href="#4._DONNEES_CLINIQUES">4. DONNEES CLINIQUES</a>
    <a class="fr-sidemenu__link" href="#4.3._Contre-indications">4.3. Contre-indications</a>
    <a class="fr-sidemenu__link" href="#4.8._Effets_indesirables">4.8. Effets indésirables</a>
  </nav>
  <div id="contenu">
    <p class="DateNotif">ANSM - Mis à jour le : 10/08/2026</p>
    <p class="AmmAnnexeTitre1"><span id="4._DONNEES_CLINIQUES">4. DONNEES CLINIQUES</span>
      <a class="lien-retour-hautdepage" href="#top"></a></p>
    <span class="fr-tooltip">Redirection vers le haut de page</span>
    <p class="AmmAnnexeTitre2"><span id="4.1">4.1. Indications thérapeutiques</span></p>
    <p class="AmmCorpsTexte">Douleur légère.</p>
    <p class="AmmAnnexeTitre2"><span id="4.3._Contre-indications">4.3. Contre-indications</span></p>
    <p class="AmmCorpsTexte">Insuffisance hépatique sévère.</p>
    <p class="AmmCorpsTexte">Voir aussi <span id="4.8._Effets_indesirables">4.8. Effets indésirables</span>.</p>
    <p class="AmmAnnexeTitre2"><span id="4.8._Effets_indesirables">4.8. Effets indésirables</span></p>
    <p class="AmmCorpsTexte">Rares réactions cutanées.</p>
  </div>
</div>
"""


def _panel(html: str):
    return BeautifulSoup(html, "html.parser").find(id="tabpanel-rcp-panel")


def test_decoupage_par_sommaire():
    sections = dict(decouper_par_sommaire(_panel(PANEL_RCP), "rcp"))
    # 4.1 est absent du sommaire mais doit être retrouvé par la regex ;
    # "4. DONNEES CLINIQUES" (titre parent sans texte) est ignoré
    assert list(sections) == ["4.1. Indications thérapeutiques", "4.3. Contre-indications",
                              "4.8. Effets indésirables"]
    # le renvoi "Voir aussi 4.8..." porte le même id que le titre mais reste dans 4.3
    assert "Voir aussi" in sections["4.3. Contre-indications"]
    assert sections["4.8. Effets indésirables"] == "Rares réactions cutanées."
    assert not any("Redirection" in t for t in sections.values())


def test_page_autorisation_europeenne():
    html = """<div id="tabpanel-rcp-et-notice-panel"><a href="https://www.ema.europa.eu/fr/documents/
    product-information/aerius-epar-product-information_fr.pdf">Vers le RCP et la notice</a></div>"""
    motif, lien = pourquoi_pas_de_rcp(BeautifulSoup(html, "html.parser"))
    assert "européenne" in motif and "ema.europa.eu" in lien


def test_page_importation_parallele():
    html = """<div id="tabpanel-fiche-info-panel">consulter la fiche info de la spécialité de
    réfèrence de cette autorisation d'importation paralléle :
    <a href="/medicament/67290596/extrait">NATRIXAM</a></div>"""
    motif, lien = pourquoi_pas_de_rcp(BeautifulSoup(html, "html.parser"))
    assert "importation" in motif and lien.endswith("/medicament/67290596/extrait")


def test_norm_tolere_accents_et_ponctuation():
    assert norm("6.4._Précautions__particulières") == norm("6.4. Precautions particulieres")


@pytest.mark.parametrize(("texte", "attendu"), [
    ("Classe pharmacothérapeutique : antithrombotiques, code ATC B01AC06.", "B01AC06"),
    ("code ATC : NO2B.", "N02B"),
    ("Code ATC: G04B E03", "G04BE03"),
    ("code ATC : B01AC-04", "B01AC04"),
    ("code ATC : N 06 AB 10.", "N06AB10"),
    ("code ATC : (N: système nerveux central)", "N"),
    ("Pas de code ici.", None),
])
def test_extraire_atc(texte, attendu):
    assert extraire_atc([("5.1. Propriétés pharmacodynamiques", texte)]) == attendu


def test_extraire_atc_prefere_le_code_complet():
    sections = [("4.4. Mises en garde", "classe ATC : N02B"),
                ("5.1. Propriétés pharmacodynamiques", "code ATC : N02BE01")]
    assert extraire_atc(sections) == "N02BE01"


# ------------------------------------------------------------- contrôles sur les données produites
CHUNKS = PROCESSED / "chunks_ansm.jsonl"
RCP_ATTENDUES = {"1", "2", "3", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8", "4.9",
                 "5.1", "5.2", "6.1", "6.4"}
NOTICE_ATTENDUES = {"1", "2", "3", "4", "5", "6"}
# Molécules autorisées seulement au niveau européen : pas de RCP/notice sur la base ANSM, couvertes par l'EMA
EMA_SEULEMENT = {"APIXABAN", "RIVAROXABAN", "EDOXABAN", "DAPAGLIFLOZINE", "EMPAGLIFLOZINE", "SEMAGLUTIDE",
                 "DESLORATADINE"}
# Spécialités dont aucun code ATC n'a pu être déterminé (CIS) : aucune à ce jour
SANS_ATC_ACCEPTES: set[str] = set()


@pytest.fixture(scope="module")
def chunks():
    if not CHUNKS.exists():
        pytest.skip(f"{CHUNKS} absent : lancer python -m ingestion.ingest_ansm")
    return lire_jsonl(CHUNKS)  # valide chaque ligne avec le schéma Chunk


def _cis(c):
    return c.doc_id.split(":")[1]


def test_nombre_et_valeurs(chunks):
    assert len(chunks) >= 9000  # 9 388 après retrait des sommaires de notice (novembre 2026)
    for c in chunks:
        assert c.source == "ANSM" and c.lang == "fr" and c.page is None and c.position == 0
        assert c.doc_id == f"ANSM:{_cis(c)}:{c.doc_type}"
        assert c.url.endswith(f"/medicament/{_cis(c)}/extrait#tab-{c.doc_type}")
        assert "Redirection vers le haut de page" not in c.text, c.chunk_id


def test_identifiants_uniques(chunks):
    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids))


def test_preambule_et_pas_de_sommaire(chunks):
    """Aucun passage sans rubrique ; le sommaire de notice est retiré ; un seul préambule, en tête."""
    assert all(c.section_num for c in chunks)
    assert not any(c.section == "Que contient cette notice ?" for c in chunks)
    premiers = {}
    for c in chunks:
        premiers.setdefault(c.doc_id, c)
    for c in chunks:
        if c.section_num == "0":
            assert c.section == "Préambule" and premiers[c.doc_id] is c, c.doc_id
    notices = [c for c in chunks if c.doc_type == "notice" and c.section_num == "0"]
    assert all("Que contient cette notice" not in c.text for c in notices)


def test_normaliser_entete():
    sections = [("Dénomination du médicament", "TESTIX 5 mg"), ("Encadré", "Veuillez lire."),
                ("Que contient cette notice ?", "1. Qu'est-ce que…\n2. Quelles sont…"),
                ("1. QU’EST-CE QUE TESTIX", "Un antalgique.")]
    assert normaliser_entete(sections) == [
        ("Préambule", "Dénomination du médicament\nTESTIX 5 mg\n\nEncadré\nVeuillez lire."),
        ("1. QU’EST-CE QUE TESTIX", "Un antalgique.")]
    assert normaliser_entete([("Préambule", "ATTENTION"), ("Encadré", "Lire.")]) == [
        ("Préambule", "ATTENTION\n\nEncadré\nLire.")]


def test_pas_de_section_en_double(chunks):
    cles = [(c.doc_id, c.section) for c in chunks]
    assert len(cles) == len(set(cles))


def test_positions_dans_le_document(chunks):
    """Les positions correspondent au document reconstitué à partir des sections, dans l'ordre."""
    par_doc = defaultdict(list)
    for c in chunks:
        par_doc[c.doc_id].append(c)
    for doc_id, cs in par_doc.items():
        document, positions = assembler([(c.section, c.text) for c in cs])
        assert [(c.char_start, c.char_end) for c in cs] == positions, doc_id
        assert all(document[c.char_start:c.char_end] == c.text for c in cs), doc_id


def test_rubriques_completes(chunks):
    rubriques = defaultdict(set)
    for c in chunks:
        if c.section_num:
            rubriques[c.doc_id].add(c.section_num)
    for doc_id, nums in rubriques.items():
        attendues = RCP_ATTENDUES if doc_id.endswith(":rcp") else NOTICE_ATTENDUES
        assert attendues <= nums, (doc_id, sorted(attendues - nums))


def test_nombre_de_passages_par_medicament(chunks):
    par_cis = defaultdict(int)
    for c in chunks:
        par_cis[_cis(c)] += 1
    assert all(20 <= n <= 60 for n in par_cis.values()), min(par_cis.values())


def test_date_de_revision(chunks):
    assert all(c.revision_date for c in chunks)


def test_molecules_couvertes(chunks):
    couvertes = {cle for c in chunks for cle in cibles_de(c.dci)}
    attendues = set(DCI_CIBLES) - EMA_SEULEMENT
    assert attendues <= couvertes, sorted(attendues - couvertes)


def test_selection_par_mot_entier(chunks):
    """« ETHYLMORPHINE », « APOMORPHINE », « METHYLPREDNISOLONE »… ne doivent pas être retenues."""
    for c in chunks:
        assert cibles_de(c.dci), (c.drug_name, c.dci)


def test_code_atc(chunks):
    atc = defaultdict(set)
    for c in chunks:
        atc[_cis(c)].add(c.atc_code)
    sans = {cis for cis, codes in atc.items() if None in codes}
    assert sans <= SANS_ATC_ACCEPTES, sorted(sans - SANS_ATC_ACCEPTES)
    # un même médicament a le même code dans son RCP et sa notice
    assert all(len(codes) == 1 for codes in atc.values())
    assert sum(len(next(iter(codes)) or "") == 7 for codes in atc.values()) >= 0.90 * len(atc)
