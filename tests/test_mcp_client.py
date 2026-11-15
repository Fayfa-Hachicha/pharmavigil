"""Branchement agent ↔ MCP : traduction des filtres et retriever MCP (serveur en mémoire, retriever factice)."""
import pytest

from agent.mcp_client import ErreurMCP, RetrieverMCP, arguments_outil, passage_depuis_outil, rubrique_de
from tests.test_search_leaflets import PAYLOADS, Factice


def test_rubrique_de():
    assert rubrique_de("rcp", ["4.2"]) == "posologie"
    assert rubrique_de("rcp", ["2", "6.1"]) == "composition"
    assert rubrique_de("notice", ["4"]) == "effets_indesirables"
    assert rubrique_de("rcp", ["9.9"]) is None and rubrique_de(None, ["4.2"]) is None


def test_arguments_outil():
    # filtres du nœud retrieve : une recherche par molécule et par type de document
    assert arguments_outil("q", {"molecules": "PARACETAMOL", "doc_type": "rcp", "section_num": ["4.2"]}, 15) == [
        {"query": "q", "k": 15, "doc_type": "rcp", "drug": "PARACETAMOL", "section": "posologie"}]
    assert arguments_outil("q", None, 50) == [{"query": "q", "k": 20}]                 # k plafonné par l'outil
    assert arguments_outil("q", {"section_num": "4.8", "source": "ANSM"}, 5) == [
        {"query": "q", "k": 5, "source": "ANSM", "section": "4.8"}]
    # liste de numéros qui n'est pas une rubrique connue : un appel par numéro
    assert [a["section"] for a in arguments_outil("q", {"doc_type": "rcp", "section_num": ["4.2", "4.3"]}, 5)] == [
        "4.2", "4.3"]
    with pytest.raises(ValueError, match="niveau"):
        arguments_outil("q", {"niveau": "déconseillée"}, 5)


def test_passage_depuis_outil():
    p = passage_depuis_outil({"rang": 1, "chunk_id": "a" * 16, "score": 0.5, "texte": "Texte  cité", "reference": "r",
                              "drug_name": "DOLIPRANE", "dci": "PARACETAMOL", "molecules": ["PARACETAMOL"],
                              "source": "ANSM", "doc_type": "rcp", "section": "4.2. Posologie", "url": "https://x",
                              "page": None})
    assert (p.chunk_id, p.texte, p.score) == ("a" * 16, "Texte  cité", 0.5)
    assert p.meta["text"] == "Texte  cité" and len(p.meta["text_hash"]) == 40
    assert "DOLIPRANE" in p.reference() and "rang" not in p.meta


@pytest.fixture
def retriever_mcp():
    from mcp.shared.memory import create_connected_server_and_client_session

    from mcp_server import server

    factice = Factice()
    server.definir_retriever(factice, PAYLOADS)
    retriever = RetrieverMCP(ouvrir_session=lambda: create_connected_server_and_client_session(server.mcp._mcp_server),
                             delai_demarrage=20, delai_appel=20)
    yield retriever, factice
    retriever.fermer()


def test_retriever_mcp_interroge_l_outil(retriever_mcp):
    retriever, factice = retriever_mcp
    passages = retriever.rechercher("posologie adulte", {"molecules": "PARACETAMOL", "doc_type": "rcp",
                                                         "section_num": ["4.2"]}, k=5)
    # même filtre que le retriever direct, appliqué côté serveur
    assert factice.appels == [{"molecules": "PARACETAMOL", "doc_type": "rcp", "section_num": ["4.2"]}]
    assert [p.chunk_id for p in passages] == ["a" * 16, "c" * 16]          # substance seule avant l'association
    assert passages[0].meta["drug_name"].startswith("DOLIPRANE") and passages[0].meta["url"].startswith("https://")
    assert retriever.rechercher("x", {"molecules": "IBUPROFENE"}, k=1)[0].chunk_id == "d" * 16
    with pytest.raises(ErreurMCP, match="inconnue"):
        retriever.rechercher("x", {"section_num": "chapitre 12"}, k=1)             # erreur de l'outil remontée


def test_agent_complet_par_mcp(retriever_mcp):
    """Le graphe de l'agent fonctionne avec le retriever MCP à la place du retriever direct."""
    from agent.graph import construire_graphe, repondre
    from agent.nodes.grade_evidence import Evaluation
    from agent.nodes.router import Routage
    from agent.nodes.verify_citations import Verification
    from tests.test_agent import FauxLLM

    retriever, _ = retriever_mcp
    llm = FauxLLM(
        structures=[Routage(type_question="info_generale", demande_personnalisee=False, dci=["paracétamol"],
                            rubrique="posologie"),
                    Evaluation(pertinents=[1], suffisant=True),
                    Verification(affirmations_non_soutenues=[], raisons=[])],
        textes=["La posologie figure dans le texte du passage [1]."])
    etat = repondre(construire_graphe(llm, retriever), "Quelle est la posologie du paracétamol ?")
    assert etat["abstention"] is None and "[1]" in etat["reponse"]
    assert etat["sources"][0]["chunk_id"] == "a" * 16


def test_fermeture(retriever_mcp):
    retriever, _ = retriever_mcp
    retriever.fermer()
    with pytest.raises(ErreurMCP, match="fermée"):
        retriever.rechercher("x")
