"""Tests de l'ingestion des PDF de l'EMA.

- Tests unitaires sur un petit PDF construit à la volée (pas besoin des vrais PDF : exécutables en CI).
- Contrôles de qualité sur data/processed/chunks_ema.jsonl : ignorés si le fichier n'existe pas
  (lancer d'abord `python -m ingestion.ingest_ema`).
"""
from collections import defaultdict

import pymupdf
import pytest

from ingestion.dci_cibles import DCI_CIBLES, cibles_de
from ingestion.ingest_ema import (
    NOM_PDF,
    PROCESSED,
    Ligne,
    dci_cible,
    decouper,
    est_souligne,
    lire_lignes,
    sections_utiles,
    texte_de,
    titre_en,
)
from ingestion.schema import assembler, lire_jsonl

# ----------------------------------------------------------------------------- petit PDF de test
# (texte, gras, x) ; une page par liste. « hebo » = Helvetica-Bold, « helv » = Helvetica.
PAGES = [
    [("ANNEXE I", True, 250), ("RÉSUMÉ DES CARACTÉRISTIQUES DU PRODUIT", True, 150)],
    [("1.", True, 71), ("DENOMINATION DU MEDICAMENT", True, 99), ("Testix 5 mg, comprimés", False, 71),
     ("4.2", True, 71), ("Posologie et mode d'administration", True, 99), ("Un comprimé par jour.", False, 71),
     # cellule de tableau en gras : ne doit pas ouvrir une rubrique
     ("1", True, 300), ("mg", True, 330), ("Suite du tableau.", False, 71),
     ("4.8", True, 71), ("Effets indésirables", True, 99), ("Nausées fréquentes.", False, 71)],
    [("1.", True, 71), ("DENOMINATION DU MEDICAMENT", True, 99), ("Testix 10 mg, comprimés", False, 71),
     ("4.8", True, 71), ("Effets indésirables", True, 99), ("Céphalées.", False, 71)],
    [("ANNEXE II", True, 250), ("Conditions de l'autorisation", False, 71)],
    [("ANNEXE III", True, 250), ("A. ÉTIQUETAGE", True, 250), ("1.", True, 71),
     ("DENOMINATION DU MEDICAMENT", True, 99), ("Boîte de 30", False, 71)],
    [("B. NOTICE", True, 250)],
    [("Notice : Information du patient", True, 200), ("Testix 5 mg, comprimés", True, 200),
     ("Que contient cette notice :", True, 71), ("1.", False, 71), ("Qu'est-ce que Testix", False, 99),
     ("1.", True, 71), ("Qu'est-ce que Testix et dans quels cas est-il utilisé", True, 99),
     ("Testix traite la douleur.", False, 71),
     ("2.", True, 71), ("Quelles sont les informations à connaître avant de prendre Testix", True, 99),
     ("Ne prenez jamais Testix", True, 71), ("si vous êtes allergique.", False, 71)],
]


@pytest.fixture(scope="module")
def lignes(tmp_path_factory):
    chemin = tmp_path_factory.mktemp("ema") / "testix-epar-product-information_fr.pdf"
    pdf = pymupdf.open()
    for contenu in PAGES:
        page = pdf.new_page()
        for k, (texte, gras, x) in enumerate(contenu):
            page.insert_text((x, 80 + 30 * k), texte, fontname="hebo" if gras else "helv", fontsize=11)
    pdf.save(chemin)
    with pymupdf.open(chemin) as relu:
        return lire_lignes(relu)


def test_documents_et_rubriques(lignes):
    docs = decouper(lignes)
    assert [d.doc_type for d in docs] == ["rcp", "rcp", "notice"]  # annexes II et IIIA ignorées
    rcp1, rcp2, notice = ([s.num for s, _ in sections_utiles(d)] for d in docs)
    assert rcp1 == ["1", "4.2", "4.8"]  # la cellule « 1 » + « mg » n'est pas une rubrique
    assert rcp2 == ["1", "4.8"]
    assert notice == [None, "1", "2"]   # préambule (avec le sommaire non gras), puis 1 et 2


def test_texte_et_pages(lignes):
    rcp1 = {s.num: (s, t) for s, t in sections_utiles(decouper(lignes)[0])}
    section, texte = rcp1["4.2"]
    assert section.titre == "4.2. Posologie et mode d'administration" and section.page == 2
    assert "Un comprimé par jour." in texte and "Suite du tableau." in texte
    assert "RÉSUMÉ DES CARACTÉRISTIQUES" not in texte


def test_titre_de_notice_avec_sous_titre_en_gras(lignes):
    notice = decouper(lignes)[2]
    rubrique2 = next(s for s in notice.sections if s.num == "2")
    # « Ne prenez jamais Testix » (gras, marge gauche) reste dans le texte, pas dans le titre
    assert rubrique2.titre == "2. Quelles sont les informations à connaître avant de prendre Testix"
    assert "Ne prenez jamais Testix" in texte_de(rubrique2.lignes)


def test_intitule_verifie():
    def ligne(texte, gras=True, x=71):
        return Ligne(1, texte, gras, x, (0, 0))
    assert titre_en([ligne("4.8"), ligne("Effets indésirables", x=99)], 0, "rcp")[:2] == \
        ("4.8", "Effets indésirables")
    assert titre_en([ligne("4.8"), ligne("Undesirable effects", x=99)], 0, "rcp")[0] == "4.8"
    assert titre_en([ligne("4.8"), ligne("Tableau 3", x=99)], 0, "rcp") is None
    assert titre_en([ligne("4.8"), ligne("Effets indésirables", gras=False, x=99)], 0, "rcp") is None
    assert titre_en([ligne("5. Comment conserver Testix")], 0, "notice")[0] == "5"
    assert titre_en([ligne("3. Comment conserver Testix")], 0, "notice") is None


def test_puces_recollees():
    lignes = [Ligne(1, "-", False, 71, (0, 1)), Ligne(1, "Gardez cette notice.", False, 99, (0, 2)),
              Ligne(1, "Autre paragraphe.", False, 71, (0, 3))]
    assert texte_de(lignes) == "- Gardez cette notice.\nAutre paragraphe."


def test_intertitres_isoles_dans_un_bloc():
    def ligne(texte, gras=False, souligne=False):
        return Ligne(11, texte, gras, 57, (10, 1), souligne)
    texte = texte_de([
        ligne("Effets indésirables graves", gras=True),          # intertitre en gras
        ligne("La tolérance a été évaluée dans treize études."),
        ligne("Résumé du profil de sécurité", souligne=True),     # intertitre souligné
        ligne("Diabète de type 2", souligne=True),                # second intertitre court
        ligne("Dans les études cliniques, plus de 15 000 patients ont été traités"),
        ligne("par dapagliflozine."),                             # suite de la phrase
        ligne("Nombre", gras=True), ligne("de", gras=True), ligne("patients*", gras=True),  # en-tête de tableau
    ])
    assert texte.splitlines() == [
        "Effets indésirables graves",
        "La tolérance a été évaluée dans treize études.",
        "Résumé du profil de sécurité",
        "Diabète de type 2",
        "Dans les études cliniques, plus de 15 000 patients ont été traités par dapagliflozine.",
        "Nombre de patients*",
    ]


def test_soulignement():
    traits = [pymupdf.Rect(56.7, 131.4, 183.2, 131.9),     # sous « Résumé du profil de sécurité »
              pymupdf.Rect(57.1, 221.2, 246.0, 221.7)]     # bordure de tableau, plus large que le texte
    assert est_souligne((56.7, 118.7, 185.9, 133.6), traits)
    assert not est_souligne((57.1, 205.0, 120.0, 220.5), traits)
    assert not est_souligne((56.7, 300.0, 185.9, 315.0), traits)


def test_dci_et_nom_de_fichier():
    assert dci_cible("dabigatran etexilate") == "DABIGATRAN"
    assert dci_cible("dapagliflozin") == "DAPAGLIFLOZINE"
    m = NOM_PDF.match("eliquis-epar-product-information_en.pdf")
    assert m and m.group("slug") == "eliquis" and m.group("lang") == "en"


# ------------------------------------------------------------- contrôles sur les données produites
CHUNKS = PROCESSED / "chunks_ema.jsonl"
RCP_PRINCIPALES = {"1", "2", "3", "4.1", "4.2", "4.3", "4.4", "4.5", "4.6", "4.7", "4.8", "4.9",
                   "5.1", "5.2", "6.1", "6.4"}
NOTICE_RUBRIQUES = ["1", "2", "3", "4", "5", "6"]
# molécules attendues dans les PDF de l'EMA (dont les 7 absentes de la base ANSM)
EMA_ATTENDUES = {"APIXABAN", "RIVAROXABAN", "EDOXABAN", "DABIGATRAN", "DAPAGLIFLOZINE", "EMPAGLIFLOZINE",
                 "SEMAGLUTIDE", "SITAGLIPTINE", "DESLORATADINE"}


@pytest.fixture(scope="module")
def chunks():
    if not CHUNKS.exists():
        pytest.skip(f"{CHUNKS} absent : lancer python -m ingestion.ingest_ema")
    return lire_jsonl(CHUNKS)


@pytest.fixture(scope="module")
def par_doc(chunks):
    docs = defaultdict(list)
    for c in chunks:
        docs[c.doc_id].append(c)
    return docs


def test_valeurs(chunks):
    assert len(chunks) >= 500
    for c in chunks:
        assert c.source == "EMA" and c.page is not None and c.position == 0
        assert c.url.startswith("https://www.ema.europa.eu/en/medicines/human/EPAR/")
        assert c.atc_code and len(c.atc_code) == 7, (c.doc_id, c.atc_code)
        assert c.revision_date is not None, c.doc_id  # colonne « Last updated date » du rapport EMA
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_molecules(chunks):
    assert EMA_ATTENDUES <= {c.dci for c in chunks}


def test_toutes_les_molecules_couvertes_ansm_et_ema(chunks):
    """Chaque molécule de DCI_CIBLES a au moins un passage, toutes sources confondues."""
    ansm = PROCESSED / "chunks_ansm.jsonl"
    if not ansm.exists():
        pytest.skip(f"{ansm} absent")
    couvertes = {cle for c in [*chunks, *lire_jsonl(ansm)] for cle in cibles_de(c.dci)}
    assert set(DCI_CIBLES) <= couvertes, sorted(set(DCI_CIBLES) - couvertes)


def test_rubriques(par_doc):
    for doc_id, cs in par_doc.items():
        nums = [c.section_num for c in cs if c.section_num]
        assert len(nums) == len(set(nums)), doc_id
        if ":rcp:" in doc_id:
            assert RCP_PRINCIPALES <= set(nums), (doc_id, sorted(RCP_PRINCIPALES - set(nums)))
        else:
            assert nums == NOTICE_RUBRIQUES, (doc_id, nums)


def test_positions_et_pages(par_doc):
    for doc_id, cs in par_doc.items():
        _, positions = assembler([(c.section, c.text) for c in cs])
        assert [(c.char_start, c.char_end) for c in cs] == positions, doc_id
        pages = [c.page for c in cs]
        assert pages == sorted(pages), doc_id  # les rubriques se suivent dans le PDF
