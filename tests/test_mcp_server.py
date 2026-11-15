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
        assert set(outils) == {"search_leaflets", "extract_side_effects"}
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
