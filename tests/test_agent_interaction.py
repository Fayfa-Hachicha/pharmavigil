"""Nœud check_interaction de l'agent : thésaurus et passages factices, faux LLM (ni PDF, ni index, ni réseau)."""
import functools

import pytest

from agent.graph import construire_graphe, repondre
from agent.llm import ErreurLLM
from agent.mcp_client import ErreurMCP, RetrieverMCP
from agent.nodes.check_interaction import K_TOTAL, check_interaction
from agent.nodes.grade_evidence import Evaluation
from agent.nodes.router import Routage
from agent.nodes.verify_citations import Verification, niveaux_absents
from agent.prompts import AVERTISSEMENT
from ingestion.dci_cibles import DCI_CIBLES, cibles_de
from ingestion.schema import normaliser_nom
from mcp_server.tools import check_interaction as ci
from rag.citations import controler
from tests.test_agent import OK, FauxLLM, FauxRetriever, passage
from tests.test_check_interaction import ENTREES, INDEX, PAYLOADS

QUESTION = "Puis-je prendre de l'ibuprofène avec de la warfarine ?"
ROUTAGE = Routage(type_question="interaction", demande_personnalisee=False, dci=["ibuprofène", "warfarine"],
                  rubrique="interactions")
REPONSE = "L'association de l'ibuprofène et de la warfarine est déconseillée [1]."


@pytest.fixture(autouse=True)
def thesaurus_factice(monkeypatch):
    monkeypatch.setattr(ci, "thesaurus", lambda: (ENTREES, INDEX))


@pytest.fixture
def outil():
    return functools.partial(ci.check_interaction, PAYLOADS)


def llm_interaction():
    return FauxLLM([ROUTAGE, Evaluation(pertinents=[1], suffisant=True), OK], [REPONSE])


def test_question_d_interaction_cite_le_thesaurus(outil):
    etat = repondre(construire_graphe(llm_interaction(), FauxRetriever([]), outil_interaction=outil), QUESTION)
    assert etat["abstention"] is None and etat["reponse"].startswith(REPONSE)
    [source] = etat["sources"]
    assert (source["doc_type"], source["page"]) == ("thesaurus", 21)
    assert "ANSM Thésaurus" in source["reference"] and "p. 21" in source["reference"]
    # le chat affiche le niveau de la paire à partir de la source citée
    assert (source["niveau"], source["libelle_niveau"]) == ("déconseillée", "Association déconseillée")
    assert set(source["paire"].split(" et ")) == {"ibuprofène", "warfarine"}
    # le passage relie les classes du thésaurus aux deux médicaments demandés
    texte = etat["passages"][0].texte
    assert "ibuprofène et warfarine" in texte or "warfarine et ibuprofène" in texte
    assert "Niveau : déconseillée." in texte and "hémorragique" in texte and "surveillance clinique" in texte


def test_paire_du_thesaurus_sans_jugement_du_llm(outil):
    llm = llm_interaction()
    repondre(construire_graphe(llm, FauxRetriever([]), outil_interaction=outil), QUESTION)
    assert llm.appels == ["Routage", "rediger", "Verification"]


@pytest.mark.parametrize("panne", ["redaction", "verification", "citations refusées"])
def test_repli_sur_le_texte_du_thesaurus(outil, panne):
    refus = Verification(affirmations_non_soutenues=[REPONSE], raisons=["refus"])
    llm = FauxLLM([ROUTAGE, refus, refus, refus], [REPONSE] * 3)
    if panne == "verification":
        llm.structures[Verification] = [ErreurLLM("panne")]
    if panne == "redaction":
        def en_panne(systeme, message):
            raise ErreurLLM("panne")
        llm.rediger = en_panne
    etat = repondre(construire_graphe(llm, FauxRetriever([]), outil_interaction=outil), QUESTION)
    assert etat["abstention"] is None
    assert "Niveau : déconseillée. [1]" in etat["reponse"] and etat["reponse"].endswith(AVERTISSEMENT)
    assert [(s["numero"], s["niveau"]) for s in etat["sources"]] == [(1, "déconseillée")]
    assert controler(etat["reponse"].removesuffix(AVERTISSEMENT), 1).valide


def test_niveau_selon_la_dose_donne_le_texte_officiel():
    """Aspirine + anticoagulant : un cas par dose, repris tel quel, sans rédaction par le LLM."""
    entree = ci.EntreeThesaurus(
        sujet="ACIDE ACETYLSALICYLIQUE", partenaire="ANTICOAGULANTS ORAUX", niveaux=["contre-indiquée", "déconseillée"],
        mecanisme="Majoration du risque hémorragique.", page=4, reference="p. 4",
        conduite="Contre-indication avec : - des doses de 1 g - des doses de 500 mg avec ulcère "
                 "Association déconseillée avec : - des doses de 500 mg sans ulcère")
    r = ci.check_interaction(PAYLOADS, "IBUPROFENE", "WARFARINE").model_copy(update={"entrees_thesaurus": [entree]})
    llm = FauxLLM([ROUTAGE])
    etat = repondre(construire_graphe(llm, FauxRetriever([]), outil_interaction=lambda a, b: r), QUESTION)
    assert llm.appels == ["Routage"] and etat["abstention"] is None
    assert etat["reponse"].startswith("Le niveau dépend de la dose ou de la situation.")
    assert "- Contre-indication avec : des doses de 1 g ; des doses de 500 mg avec ulcère [1]" in etat["reponse"]
    assert "- Association déconseillée avec : des doses de 500 mg sans ulcère [1]" in etat["reponse"]


def test_niveau_officiel_obligatoire(outil):
    """« n'est pas recommandée » affaiblit le niveau officiel : la réponse est refusée avant même le LLM."""
    llm = FauxLLM([ROUTAGE, OK], ["L'association de ces deux médicaments n'est pas recommandée [1].", REPONSE])
    etat = repondre(construire_graphe(llm, FauxRetriever([]), outil_interaction=outil), QUESTION)
    assert etat["reponse"].startswith(REPONSE) and etat["tentatives"] == 2
    assert llm.appels.count("Verification") == 1


def test_niveau_avec_tiret_insecable():
    p = passage("t" * 16, "Niveau : contre-indiquée.")
    p.meta.update(doc_type="thesaurus", niveau="contre-indiquée", paire="a et b")
    etat = {"type_question": "interaction", "passages_retenus": [p]}
    assert niveaux_absents(etat, "Association contre\u2011indiquée [1].") == []
    assert len(niveaux_absents(etat, "Association contre-indiquée.")) == 1      # entrée non citée
    assert niveaux_absents({**etat, "type_question": "info_generale"}, "Rien.") == []


def test_thesaurus_puis_notices_puis_recherche(outil):
    trouve = passage("z" * 16, "Passage de la recherche.", molecule="WARFARINE", section_num="4.5")
    doublon = passage("a" * 16, "Augmentation du risque hémorragique.", molecule="IBUPROFENE")
    etat = check_interaction({"molecules": ["IBUPROFENE", "WARFARINE"], "passages": [doublon, trouve]}, outil)
    ids = [p.chunk_id for p in etat["passages"]]
    assert ids[0].startswith("thesaurus-") and ids[1:] == ["a" * 16, "c" * 16, "z" * 16]
    beaucoup = [passage(f"{i:016d}", f"texte {i}") for i in range(20)]
    etat = check_interaction({"molecules": ["IBUPROFENE", "WARFARINE"], "passages": beaucoup}, outil)
    assert len(etat["passages"]) == K_TOTAL


def test_trois_medicaments_une_entree_par_paire(outil):
    etat = check_interaction({"molecules": ["IBUPROFENE", "WARFARINE", "AMOXICILLINE"], "passages": []}, outil)
    # seule la paire ibuprofène + warfarine est dans le thésaurus factice
    assert [p.meta["doc_type"] for p in etat["passages"]].count("thesaurus") == 1


def test_panne_de_l_outil_garde_la_recherche():
    def en_panne(a, b):
        raise ErreurMCP("serveur arrêté")
    trouve = passage("z" * 16, "Passage de la recherche.")
    etat = check_interaction({"molecules": ["IBUPROFENE", "WARFARINE"], "passages": [trouve]}, en_panne)
    assert etat["passages"] == [trouve]


@pytest.mark.parametrize("routage", [
    Routage(type_question="interaction", demande_personnalisee=False, dci=["paracétamol"]),       # une molécule
    Routage(type_question="info_generale", demande_personnalisee=False, dci=["paracétamol", "ibuprofène"]),
])
def test_outil_non_appele_hors_paire(routage):
    appels = []
    llm = FauxLLM([routage, Evaluation(pertinents=[], suffisant=False)])
    graphe = construire_graphe(llm, FauxRetriever(), outil_interaction=lambda a, b: appels.append((a, b)))
    assert repondre(graphe, "Question ?")["abstention"] == "preuves_insuffisantes"
    assert appels == []


def test_cles_des_molecules_comprises_par_l_outil():
    """Le nœud passe les clés du corpus (« IBUPROFENE ») : l'outil doit les résoudre en elles-mêmes."""
    assert [m for m in DCI_CIBLES if m not in cibles_de(normaliser_nom(m))] == []


def test_agent_et_outil_par_le_protocole_mcp():
    from mcp.shared.memory import create_connected_server_and_client_session

    from mcp_server import server

    server.definir_retriever(FauxRetriever([]), PAYLOADS)
    with RetrieverMCP(ouvrir_session=lambda: create_connected_server_and_client_session(server.mcp._mcp_server),
                      delai_demarrage=20, delai_appel=20) as retriever:
        resultat = retriever.check_interaction("IBUPROFENE", "WARFARINE")
        assert (resultat.niveau, resultat.methode) == ("déconseillée", "thesaurus")
        with pytest.raises(ErreurMCP, match="check_interaction"):
            retriever.check_interaction(" ", "WARFARINE")
        graphe = construire_graphe(llm_interaction(), retriever, outil_interaction=retriever.check_interaction)
        assert repondre(graphe, QUESTION)["sources"][0]["doc_type"] == "thesaurus"
