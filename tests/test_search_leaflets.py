"""Outil MCP search_leaflets : logique (retriever factice) et appel par le protocole MCP (en mémoire)."""
import pytest

from mcp_server.tools.search_leaflets import ErreurParametre, filtre_medicament, search_leaflets
from rag.types import Passage, correspond


def payload(chunk_id, drug_name, dci, molecules, doc_type="rcp", section_num="4.2", text_hash=None):
    return {"chunk_id": chunk_id, "text": f"texte {chunk_id}", "drug_name": drug_name, "dci": dci,
            "molecules": molecules, "atc_code": "N02BE01", "source": "ANSM", "doc_type": doc_type,
            "section": f"{section_num}. Rubrique", "section_num": section_num, "lang": "fr",
            "revision_date": "2026-08-10", "url": "https://base-donnees-publique.medicaments.gouv.fr/x",
            "page": None, "char_start": 0, "char_end": 10, "text_hash": text_hash or chunk_id}


PAYLOADS = [
    payload("a" * 16, "DOLIPRANE 1000 mg, comprimé", "PARACETAMOL", ["PARACETAMOL"]),
    payload("b" * 16, "DOLIPRANE 1000 mg, comprimé", "PARACETAMOL", ["PARACETAMOL"], "notice", "3"),
    payload("c" * 16, "ACTRON, comprimé effervescent", "ACIDE ACETYLSALICYLIQUE / CAFEINE / PARACETAMOL",
            ["ACIDE ACETYLSALICYLIQUE", "PARACETAMOL"]),
    payload("d" * 16, "NUROFEN 200 mg, comprimé", "IBUPROFENE", ["IBUPROFENE"], section_num="4.8"),
]


class Factice:
    def __init__(self, payloads=PAYLOADS):
        self.payloads, self.appels = payloads, []

    def rechercher(self, requete, filtres=None, k=5):
        self.appels.append(filtres)
        return [Passage.depuis_payload(p, 1.0 - i / 100) for i, p in enumerate(self.payloads)
                if correspond(p, filtres)][:k]


@pytest.mark.parametrize("nom, attendu", [
    ("ibuprofène", {"molecules": "IBUPROFENE"}),
    ("Doliprane", {"drug_name": ["DOLIPRANE 1000 mg, comprimé"]}),      # nom commercial : ce médicament
    ("Actron", {"drug_name": ["ACTRON, comprimé effervescent"]}),
    ("Médicament inconnu", None),
])
def test_filtre_medicament(nom, attendu):
    assert filtre_medicament(nom, PAYLOADS) == attendu


def test_recherche_avec_rubrique():
    r = Factice()
    res = search_leaflets(r, PAYLOADS, "posologie adulte", drug="paracétamol", section="posologie", k=5)
    assert res.nb_resultats == 3
    assert res.filtres_appliques == {"molecules": "PARACETAMOL", "rubrique": "posologie"}
    # une recherche par type de document, avec ses numéros de rubrique
    assert r.appels == [{"molecules": "PARACETAMOL", "doc_type": "rcp", "section_num": ["4.2"]},
                        {"molecules": "PARACETAMOL", "doc_type": "notice", "section_num": ["3"]}]
    # substance seule d'abord : Actron (association) en dernier
    assert [p.drug_name for p in res.passages][-1].startswith("ACTRON")
    p = res.passages[0]
    assert (p.rang, p.chunk_id, p.url) == (1, "a" * 16, PAYLOADS[0]["url"])
    assert "DOLIPRANE" in p.reference


def test_numero_de_rubrique_et_filtres_simples():
    r = Factice()
    res = search_leaflets(r, PAYLOADS, "effets", section="4.8", source="ANSM", lang="fr", doc_type="rcp")
    assert [p.chunk_id for p in res.passages] == ["d" * 16]
    assert r.appels == [{"section_num": "4.8", "source": "ANSM", "lang": "fr", "doc_type": "rcp"}]


def test_medicament_inconnu_donne_un_message():
    r = Factice()
    res = search_leaflets(r, PAYLOADS, "posologie", drug="Zorglub")
    assert res.nb_resultats == 0 and "introuvable" in res.message
    assert r.appels == []


@pytest.mark.parametrize("args", [{"query": " "}, {"query": "x", "k": 0}, {"query": "x", "section": "chapitre 12"}])
def test_parametres_invalides(args):
    with pytest.raises(ErreurParametre):
        search_leaflets(Factice(), PAYLOADS, **args)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_appel_par_le_protocole_mcp():
    """Client MCP ↔ serveur en mémoire : liste des outils, schéma et sortie structurée."""
    from mcp.shared.memory import create_connected_server_and_client_session

    from mcp_server import server

    server.definir_retriever(Factice(), PAYLOADS)
    async with create_connected_server_and_client_session(server.mcp._mcp_server) as client:
        outils = {o.name: o for o in (await client.list_tools()).tools}
        assert "search_leaflets" in outils
        assert outils["search_leaflets"].outputSchema is not None
        assert set(outils["search_leaflets"].inputSchema["properties"]) >= {"query", "drug", "section", "source", "k"}

        resultat = await client.call_tool("search_leaflets", {"query": "posologie", "drug": "paracétamol",
                                                              "section": "posologie", "k": 2})
        assert not resultat.isError
        assert resultat.structuredContent["nb_resultats"] == 2
        assert resultat.structuredContent["passages"][0]["chunk_id"] == "a" * 16

        # cases laissées vides par un client : "" = pas de filtre
        vides = await client.call_tool("search_leaflets", {"query": "posologie", "drug": "", "section": "",
                                                           "source": "", "lang": "", "doc_type": ""})
        assert not vides.isError and vides.structuredContent["filtres_appliques"] == {}

        erreur = await client.call_tool("search_leaflets", {"query": "x", "section": "chapitre 12"})
        assert erreur.isError and "inconnue" in erreur.content[0].text
