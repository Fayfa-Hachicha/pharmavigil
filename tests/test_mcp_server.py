"""Squelette du serveur MCP : outils déclarés et appel de extract_side_effects par le protocole (en mémoire)."""
import pytest

from tests.test_extract_side_effects import PAYLOADS
from tests.test_search_leaflets import Factice


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_outils_declares_et_extract_side_effects():
    from mcp.shared.memory import create_connected_server_and_client_session

    from mcp_server import server

    server.definir_retriever(Factice(PAYLOADS), PAYLOADS)
    async with create_connected_server_and_client_session(server.mcp._mcp_server) as client:
        outils = {o.name: o for o in (await client.list_tools()).tools}
        assert set(outils) == {"search_leaflets", "extract_side_effects", "check_interaction"}
        assert set(outils["check_interaction"].inputSchema["required"]) == {"drug_a", "drug_b"}
        assert outils["extract_side_effects"].outputSchema is not None
        assert set(outils["extract_side_effects"].inputSchema["properties"]) == {"drug", "source", "doc_type", "tri"}

        resultat = await client.call_tool("extract_side_effects", {"drug": "paracétamol", "source": "", "doc_type": ""})
        assert not resultat.isError
        effets = resultat.structuredContent["effets"]
        assert (effets[0]["effet"], effets[0]["gravite"]) == ("Choc anaphylactique", "grave")
        assert effets[0]["chunk_id"] == "e" * 16

        inconnu = await client.call_tool("extract_side_effects", {"drug": "Zorglub"})
        assert not inconnu.isError and "introuvable" in inconnu.structuredContent["message"]

        erreur = await client.call_tool("extract_side_effects", {"drug": " "})
        assert erreur.isError


@pytest.mark.anyio
async def test_check_interaction_par_le_protocole():
    from mcp.shared.memory import create_connected_server_and_client_session

    from interactions.check import SourcesInteractions
    from mcp_server import server
    from mcp_server.tools import check_interaction as ci
    from tests.test_interactions_check import _payloads, _repertoire, _thesaurus

    payloads = _payloads()
    ci.definir_sources(SourcesInteractions(_thesaurus(), _repertoire(), payloads))
    server.definir_retriever(Factice(payloads), payloads)
    try:
        async with create_connected_server_and_client_session(server.mcp._mcp_server) as client:
            r = await client.call_tool("check_interaction", {"drug_a": "ibuprofène", "drug_b": "warfarine"})
            assert not r.isError and r.structuredContent["niveau"] == "association déconseillée"
            assert (await client.call_tool("check_interaction", {"drug_a": "", "drug_b": "warfarine"})).isError
            assert (await client.call_tool("check_interaction", {"drug_a": "Zorglub", "drug_b": "warfarine"})).isError
    finally:
        ci.definir_sources(None)


def test_hotes_http_pour_docker():
    from mcp.server.transport_security import TransportSecurityMiddleware

    from mcp_server.server import securite_transport

    assert securite_transport("") is None and securite_transport(" , ") is None
    reglage = securite_transport("mcp:*, localhost:*")
    assert reglage.allowed_hosts == ["mcp:*", "localhost:*"]
    garde = TransportSecurityMiddleware(reglage)
    assert garde._validate_host("mcp:8001") and garde._validate_host("localhost:8001")
    assert not garde._validate_host("attaquant.example:8001")
    assert garde._validate_origin("http://localhost:8001") and not garde._validate_origin("http://attaquant.example")


def test_charger_precharge_le_classifieur(monkeypatch):
    """Le classifieur est chargé au démarrage : chargé au premier appel (thread de travail, stdio), torch bloquait."""
    from mcp_server import server

    appels = []
    monkeypatch.setattr(server, "charger_classifieur", lambda: appels.append(1))
    server.definir_retriever(Factice(PAYLOADS), PAYLOADS)
    server.charger()
    assert appels == [1]
