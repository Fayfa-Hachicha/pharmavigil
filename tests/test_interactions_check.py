"""Tests de check_interaction (interactions/check.py) sur de petits extraits, sans Qdrant ni modèle ; plus un test
du repli RCP avec un retriever Qdrant (marqué qdrant)."""
import uuid

import pytest

from ingestion.schema import normaliser_nom
from ingestion.thesaurus import Entree
from interactions.check import AUCUNE, AVERTISSEMENT, SourcesInteractions, check_interaction
from interactions.noms import HorsPerimetre, NomInconnu, Repertoire, Specialite
from interactions.thesaurus import Thesaurus
from rag.types import Passage, correspond

URL = "https://ansm.sante.fr"


def _thesaurus() -> Thesaurus:
    E = Entree
    entrees = [
        E("ANTI-INFLAMMATOIRES NON STÉROÏDIENS", "ANTICOAGULANTS ORAUX", ["déconseillée"], 24,
          mecanisme=["Augmentation du risque hémorragique."], conduite=["Surveillance clinique étroite."]),
        E("ANTICOAGULANTS ORAUX", "ANTI-INFLAMMATOIRES NON STÉROÏDIENS", ["déconseillée"], 21,
          mecanisme=["Augmentation du risque hémorragique."]),
        E("INHIBITEURS DE L'ENZYME DE CONVERSION", "DIURÉTIQUES ÉPARGNEURS DE POTASSIUM", ["déconseillée"], 132,
          mecanisme=["Risque d'hyperkaliémie."]),
        E("INHIBITEURS DE L'ENZYME DE CONVERSION", "SPIRONOLACTONE", ["précaution d'emploi"], 133,
          mecanisme=["Risque d'hyperkaliémie."], conduite=["Contrôle de la kaliémie."]),
        E("ACIDE ACETYLSALICYLIQUE", "ANTICOAGULANTS ORAUX", ["contre-indiquée", "déconseillée", "à prendre en compte"],
          4, mecanisme=["Majoration du risque hémorragique."], conduite=["Contre-indication avec des doses fortes."]),
        E("ANALGÉSIQUES MORPHINIQUES", "ANTITUSSIFS MORPHINIQUES", ["à prendre en compte"], 16,
          mecanisme=["Risque majoré de dépression respiratoire."]),
    ]
    index = {
        "IBUPROFENE": {"propre": False, "classes": ["ANTI-INFLAMMATOIRES NON STEROIDIENS"]},
        "WARFARINE": {"propre": False, "classes": ["ANTICOAGULANTS ORAUX", "ANTIVITAMINES K"]},
        "RAMIPRIL": {"propre": False, "classes": ["INHIBITEURS DE L'ENZYME DE CONVERSION"]},
        "SPIRONOLACTONE": {"propre": True, "classes": ["DIURETIQUES EPARGNEURS DE POTASSIUM"]},
        "ACIDE ACETYLSALICYLIQUE": {"propre": True, "classes": []},
        "CODEINE": {"propre": False, "classes": ["ANTITUSSIFS MORPHINIQUES"]},
        "TRAMADOL": {"propre": False, "classes": ["ANALGESIQUES MORPHINIQUES"]},
        "PARACETAMOL": {"propre": True, "classes": []},
        "FUROSEMIDE": {"propre": False, "classes": ["DIURETIQUES"]},
        "ZOLPIDEM": {"propre": False, "classes": ["HYPNOTIQUES"]},
    }
    return Thesaurus(entrees=entrees, index_substances=index, index_classes={}, classes_des_sujets={}, url=URL)


def _repertoire() -> Repertoire:
    b = "ANSM BDPM"
    return Repertoire([
        Specialite("ADVIL 200 mg, comprimé enrobé", ("IBUPROFENE",), b),
        Specialite("COUMADINE 2 mg, comprimé sécable", ("WARFARINE SODIQUE",), b),
        Specialite("DAFALGAN CODEINE, comprimé", ("PARACETAMOL", "PHOSPHATE DE CODEINE"), b),
        Specialite("SPASFON 80 mg, comprimé", ("PHLOROGLUCINOL",), b),
    ])


def _p(i: int, molecules: list[str], texte: str, niveau: str | None = None, avec: str | None = None,
       drug: str | None = None, section_num: str = "4.5", doc_type: str = "rcp", text_hash: str | None = None) -> dict:
    return {"chunk_id": f"c{i:02d}", "text": texte, "drug_name": drug or f"{molecules[0]} {i} mg",
            "section": f"{section_num}. Interactions", "url": f"https://exemple/{i}", "page": None,
            "molecules": molecules, "section_num": section_num, "doc_type": doc_type, "niveau": niveau,
            "interaction_avec": avec, "interaction_avec_norm": normaliser_nom(avec) if avec else None,
            "text_hash": text_hash or f"h{i}"}


def _payloads() -> list[dict]:
    return [
        _p(1, ["IBUPROFENE"], "+ Anticoagulants oraux\nAugmentation du risque hémorragique.", "déconseillée",
           "Anticoagulants oraux", drug="ADVIL 200 mg"),
        _p(2, ["IBUPROFENE"], "+ Anticoagulants oraux\nAugmentation du risque hémorragique.", "déconseillée",
           "Anticoagulants oraux", drug="IBUPROFENE ARROW", text_hash="h1"),          # doublon de texte
        _p(3, ["IBUPROFENE"], "Les AINS peuvent accroître l'effet de la warfarine.", drug="CETAFEN"),
        _p(4, ["WARFARINE"], "+ AINS pyrazolés : phénylbutazone\nContre-indiqué.", "contre-indiquée",
           "AINS pyrazolés : phénylbutazone", drug="COUMADINE 2 mg"),
        _p(5, ["WARFARINE"], "+ AINS\nRisque hémorragique.", "déconseillée", "AINS", drug="COUMADINE 2 mg"),
        _p(6, ["WARFARINE"], "+ Ibuprofène\nRisque hémorragique.", "déconseillée", "Ibuprofène", drug="COUMADINE 5 mg"),
        _p(7, ["WARFARINE"], "+ AINS\nSurveillance.", "déconseillée", "AINS", drug="WARFARINE X"),
        _p(8, ["WARFARINE"], "+ Ibuprofène\nRisque hémorragique.", "déconseillée", "Ibuprofène", drug="COUMADINE 1 mg",
           section_num="4.4"),                                                                  # pas en 4.5
        _p(9, ["DAPAGLIFLOZINE"], "+ Diurétiques\nMajoration de l'effet diurétique.", "précaution d'emploi",
           "Diurétiques", drug="FORXIGA 10 mg"),
        _p(10, ["CETIRIZINE"], "Prudence avec le zolpidem et les hypnotiques.", drug="ZYRTEC 10 mg"),
        _p(11, ["CODEINE", "PARACETAMOL"], "+ Tramadol\nDépression respiratoire.", "à prendre en compte", "Tramadol",
           drug="DAFALGAN CODEINE"),
        _p(12, ["PARACETAMOL", "IBUPROFENE"], "Contient de l'ibuprofène. + Warfarine", drug="ASSOCIATION"),
    ]


class FauxRetriever:
    def __init__(self, ordre: list[str]):
        self.ordre, self.appels = ordre, []

    def rechercher(self, requete, filtres=None, k=5):
        self.appels.append((requete, filtres))
        par_id = {p["chunk_id"]: p for p in _payloads()}
        return [Passage.depuis_payload(par_id[i], 1.0) for i in self.ordre if correspond(par_id[i], filtres)][:k]


@pytest.fixture
def sources():
    return SourcesInteractions(_thesaurus(), _repertoire(), _payloads())


def test_niveau_du_thesaurus_avec_noms_commerciaux(sources):
    r = check_interaction("Advil", "Coumadine", sources)
    assert (r.molecules_a, r.molecules_b) == (["IBUPROFENE"], ["WARFARINE"])
    assert r.niveau == "association déconseillée" and r.source == "thesaurus" and r.niveaux_possibles == []
    assert r.paire_retenue == ["IBUPROFENE", "WARFARINE"]
    assert r.mecanisme == "Augmentation du risque hémorragique." and r.conduite_a_tenir == "Surveillance clinique étroite."
    assert [(e.page, e.retenue) for e in r.entrees_thesaurus] == [(24, True), (21, False)]
    assert r.url_thesaurus == URL and r.avertissement == AVERTISSEMENT


def test_passages_rcp_joints_au_thesaurus(sources):
    r = check_interaction("ibuprofène", "warfarine", sources)
    cote_a = [p.chunk_id for p in r.passages if p.molecule == "IBUPROFENE"]
    cote_b = [p.chunk_id for p in r.passages if p.molecule == "WARFARINE"]
    # côté A : c12 et c03 nomment la warfarine (d'abord, par nom de spécialité), puis c01 qui cite la classe ;
    # c02 a le même texte que c01 (générique) : écarté
    assert cote_a == ["c12", "c03", "c01"]
    # côté B : c06 nomme l'ibuprofène ; parmi les classes, le niveau du thésaurus (déconseillée) passe avant la
    # contre-indication des AINS pyrazolés (c04) ; c08 (rubrique 4.4) n'est pas lu ; 3 passages au plus
    assert cote_b == ["c06", "c05", "c07"]
    assert [p.nomme_directement for p in r.passages] == [True, True, False, True, False, False]
    assert r.passages[2].niveau == "association déconseillée" and r.passages[2].interaction_avec == "Anticoagulants oraux"


def test_niveaux_possibles_selon_le_contexte(sources):
    r = check_interaction("ramipril", "spironolactone", sources)
    assert r.niveau == "précaution d'emploi"                # entrée la plus spécifique : IEC + spironolactone
    assert r.niveaux_possibles == ["association déconseillée", "précaution d'emploi"]   # en information
    assert {e.page for e in r.entrees_thesaurus} == {132, 133}
    assert [e.page for e in r.entrees_thesaurus if e.retenue] == [133]


def test_entree_a_plusieurs_niveaux(sources):
    r = check_interaction("acide acétylsalicylique", "warfarine", sources)
    assert r.niveau == "contre-indication"
    assert r.niveaux_possibles == ["contre-indication", "association déconseillée", "à prendre en compte"]
    assert r.conduite_a_tenir == "Contre-indication avec des doses fortes."


def test_association_toutes_les_paires(sources):
    r = check_interaction("Dafalgan codéine", "tramadol", sources)
    assert r.molecules_a == ["CODEINE", "PARACETAMOL"]
    assert r.niveau == "à prendre en compte" and r.paire_retenue == ["CODEINE", "TRAMADOL"]
    assert "2 paires" in r.message and "codéine + tramadol" in r.message


def test_repli_rcp_avec_niveau(sources):
    r = check_interaction("dapagliflozine", "furosémide", sources)
    assert r.source == "rcp" and r.niveau == "précaution d'emploi" and r.entrees_thesaurus == []
    assert r.paire_retenue == ["DAPAGLIFLOZINE", "FUROSEMIDE"] and r.passages[0].chunk_id == "c09"
    assert "dapagliflozine" in r.message and "FORXIGA" in r.message


def test_repli_rcp_sans_niveau(sources):
    r = check_interaction("cétirizine", "zolpidem", sources)
    assert r.source == "rcp" and r.niveau == AUCUNE and r.paire_retenue is None
    assert [p.chunk_id for p in r.passages] == ["c10"] and r.passages[0].nomme_directement


def test_aucune_mention(sources):
    r = check_interaction("zolpidem", "furosémide", sources)
    assert (r.source, r.niveau, r.passages) == ("aucune", AUCUNE, [])
    assert "ne prouve pas l'absence" in r.message


def test_meme_substance(sources):
    r = check_interaction("Advil", "ibuprofène", sources)
    assert r.niveau == AUCUNE and "même substance" in r.message


def test_rcp_d_une_association_contenant_b_exclu(sources):
    r = check_interaction("paracétamol", "ibuprofène", sources)
    assert "c12" not in [p.chunk_id for p in r.passages]


@pytest.mark.parametrize("nom, erreur", [("xyzzy", NomInconnu), ("Spasfon", HorsPerimetre)])
def test_noms_non_resolus(sources, nom, erreur):
    with pytest.raises(erreur):
        check_interaction(nom, "warfarine", sources)


def test_molecule_hors_corpus_presente_dans_le_thesaurus():
    t = _thesaurus()
    t.entrees.append(Entree("BÊTA-BLOQUANTS (SAUF ESMOLOL ET SOTALOL)", "AMIODARONE", ["précaution d'emploi"], 39,
                            mecanisme=["Troubles de l'automatisme."], conduite=["Surveillance clinique et ECG."]))
    t.index_substances |= {"ATENOLOL": {"propre": False, "classes": ["BETA-BLOQUANTS (SAUF ESMOLOL ET SOTALOL)"]},
                           "AMIODARONE": {"propre": True, "classes": []}}
    payloads = _payloads() + [_p(20, ["AMIODARONE"], "+ Bêta-bloquants (sauf esmolol et sotalol)\nTroubles.",
                                 "précaution d'emploi", "Bêta-bloquants (sauf esmolol et sotalol)", drug="CORDARONE")]
    repertoire = Repertoire(_repertoire().specialites, index_thesaurus=t.index_substances)
    r = check_interaction("aténolol", "amiodarone", SourcesInteractions(t, repertoire, payloads))
    assert r.molecules_a == ["ATENOLOL"] and r.source == "thesaurus" and r.niveau == "précaution d'emploi"
    assert r.conduite_a_tenir == "Surveillance clinique et ECG."
    assert [p.chunk_id for p in r.passages] == ["c20"]              # seulement le RCP de l'amiodarone
    assert "Hors corpus" in r.message and "aucun RCP indexé" in r.message


def test_retriever_seulement_pour_le_repli():
    retriever = FauxRetriever(["c10"])
    s = SourcesInteractions(_thesaurus(), _repertoire(), _payloads(), retriever)
    check_interaction("Advil", "Coumadine", s)
    assert retriever.appels == []                            # le thésaurus répond : pas de recherche
    check_interaction("cétirizine", "zolpidem", s)
    assert {f["molecules"] for _, f in retriever.appels} == {"CETIRIZINE", "ZOLPIDEM"}
    assert all(f["section_num"] == "4.5" and f["doc_type"] == "rcp" for _, f in retriever.appels)


def test_le_retriever_ordonne_le_repli():
    payloads = _payloads() + [_p(13, ["CETIRIZINE"], "Associer le zolpidem avec prudence.", drug="AERIUS")]
    s = SourcesInteractions(_thesaurus(), _repertoire(), payloads, FauxRetriever(["c13", "c10"]))
    s.retriever.rechercher = lambda requete, filtres=None, k=5: [
        Passage.depuis_payload(p, 1.0) for p in sorted(payloads, key=lambda p: p["chunk_id"] != "c13")
        if correspond(p, filtres)][:k]
    r = check_interaction("cétirizine", "zolpidem", s)
    assert [p.chunk_id for p in r.passages] == ["c13", "c10"]


@pytest.mark.qdrant
def test_repli_rcp_avec_un_retriever_qdrant():
    """Le repli interroge Qdrant avec les filtres molecules / section_num / doc_type (collection temporaire)."""
    from ingestion.build_index import client_qdrant, qdrant_disponible
    if not qdrant_disponible():
        pytest.skip("Qdrant ne répond pas : docker compose up -d qdrant")
    from qdrant_client import models

    from rag.dense import filtre_qdrant

    client, nom = client_qdrant(), f"pharmavigil_test_{uuid.uuid4().hex[:8]}"
    payloads = _payloads() + [_p(13, ["CETIRIZINE"], "Associer le zolpidem avec prudence.", drug="AERIUS")]

    class RetrieverQdrant:
        def rechercher(self, requete, filtres=None, k=5):
            points = client.query_points(nom, query=[1.0, 0.0], query_filter=filtre_qdrant(filtres), limit=k).points
            return [Passage.depuis_payload(p.payload, p.score) for p in points]

    try:
        client.create_collection(nom, vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE))
        for champ in ("molecules", "section_num", "doc_type"):
            client.create_payload_index(nom, champ, field_schema=models.PayloadSchemaType.KEYWORD)
        # c13 plus proche de la requête que c10
        vecteurs = {p["chunk_id"]: ([1.0, 0.0] if p["chunk_id"] == "c13" else [0.0, 1.0]) for p in payloads}
        client.upsert(nom, [models.PointStruct(id=i, vector=vecteurs[p["chunk_id"]], payload=p)
                            for i, p in enumerate(payloads)])
        s = SourcesInteractions(_thesaurus(), _repertoire(), payloads, RetrieverQdrant())
        r = check_interaction("cétirizine", "zolpidem", s)
        assert [p.chunk_id for p in r.passages] == ["c13", "c10"] and r.niveau == AUCUNE
    finally:
        client.delete_collection(nom)
