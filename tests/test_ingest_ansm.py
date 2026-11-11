"""Tests de l'ingestion ANSM.

- Tests unitaires sur de petits extraits HTML reproduisant la structure réelle des pages /extrait :
  ils ne dépendent d'aucune donnée téléchargée (exécutables en CI).
- Contrôles de qualité sur data/processed/chunks_ansm.jsonl : ignorés si le fichier n'existe pas
  (lancer d'abord `python -m ingestion.ingest_ansm`).
"""
import json
from collections import defaultdict

import pytest
from bs4 import BeautifulSoup

from ingestion.ingest_ansm import (
    PROCESSED,
    decouper_par_sommaire,
    norm,
    pourquoi_pas_de_rcp,
)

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


# ------------------------------------------------------------- contrôles sur les données produites
CHUNKS = PROCESSED / "chunks_ansm.jsonl"
CHAMPS = {"chunk_id", "cis", "drug_name", "dci", "forme", "titulaire", "source", "doc_type",
          "section", "section_num", "revision_date", "lang", "url", "text"}
RCP_ATTENDUES = {"1", "2", "3", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8", "4.9",
                 "5.1", "5.2", "6.1", "6.4"}
NOTICE_ATTENDUES = {"1", "2", "3", "4", "5", "6"}


@pytest.fixture(scope="module")
def chunks():
    if not CHUNKS.exists():
        pytest.skip(f"{CHUNKS} absent : lancer python -m ingestion.ingest_ansm")
    with open(CHUNKS, encoding="utf-8") as f:
        return [json.loads(ligne) for ligne in f]


def test_champs_et_valeurs(chunks):
    assert len(chunks) > 5000
    for c in chunks:
        assert set(c) == CHAMPS, c["chunk_id"]
        assert c["source"] == "ANSM" and c["lang"] == "fr"
        assert c["doc_type"] in {"rcp", "notice"}
        assert c["text"].strip(), c["chunk_id"]
        assert "Redirection vers le haut de page" not in c["text"], c["chunk_id"]


def test_identifiants_uniques(chunks):
    ids = [c["chunk_id"] for c in chunks]
    assert len(ids) == len(set(ids))


def test_pas_de_section_en_double(chunks):
    cles = [(c["cis"], c["doc_type"], c["section"]) for c in chunks]
    assert len(cles) == len(set(cles))


def test_rubriques_completes(chunks):
    rubriques = defaultdict(set)
    for c in chunks:
        if c["section_num"]:
            rubriques[(c["cis"], c["doc_type"])].add(c["section_num"])
    for (cis, doc_type), nums in rubriques.items():
        attendues = RCP_ATTENDUES if doc_type == "rcp" else NOTICE_ATTENDUES
        assert attendues <= nums, (cis, doc_type, sorted(attendues - nums))


def test_nombre_de_passages_par_medicament(chunks):
    par_cis = defaultdict(int)
    for c in chunks:
        par_cis[c["cis"]] += 1
    assert all(20 <= n <= 60 for n in par_cis.values()), min(par_cis.values())


def test_date_de_revision(chunks):
    assert all(c["revision_date"] for c in chunks)
