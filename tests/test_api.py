"""API FastAPI avec un faux graphe et des payloads factices (ni LLM, ni index)."""
import json

import pytest
from fastapi.testclient import TestClient

from api import main
from tests.test_extract_side_effects import PAYLOADS

ETAT_FINAL = {"reponse": "Chez l'adulte, 1 g par prise [1].", "type_question": "info_generale",
              "molecules": ["PARACETAMOL"], "abstention": None,
              "sources": [{"numero": 1, "chunk_id": "a" * 16, "reference": "DOLIPRANE · ANSM RCP · 4.2"}]}


class FauxGraphe:
    def __init__(self, erreur=None):
        self.erreur, self.entrees = erreur, []

    def invoke(self, entree):
        self.entrees.append(entree)
        return {**entree, **ETAT_FINAL}

    def stream(self, entree, stream_mode):
        assert stream_mode == "updates"
        yield {"router": {"type_question": "info_generale", "molecules": ["PARACETAMOL"]}}
        yield {"retrieve": {"passages": []}}
        if self.erreur:
            raise self.erreur
        yield {"finaliser": {"reponse": ETAT_FINAL["reponse"], "sources": ETAT_FINAL["sources"]}}


@pytest.fixture
def client():
    return TestClient(main.creer_app(graphe=FauxGraphe(), payloads=PAYLOADS))


def evenements_sse(texte: str) -> list[tuple[str, dict]]:
    resultat = []
    for bloc in texte.strip().split("\n\n"):
        lignes = dict(ligne.split(": ", 1) for ligne in bloc.splitlines())
        resultat.append((lignes["event"], json.loads(lignes["data"])))
    return resultat


def test_health_et_medicaments(client):
    assert client.get("/api/health").json()["statut"] == "ok"
    medicaments = client.get("/api/drugs").json()
    assert {"cle": "IBUPROFENE", "nom": "ibuprofène"} in medicaments
    assert len(medicaments) == 64


def test_chat(client):
    r = client.post("/api/chat", json={"question": "Posologie du paracétamol chez l'adulte ?"})
    assert r.status_code == 200
    corps = r.json()
    assert corps["reponse"].endswith("[1].") and corps["sources"][0]["numero"] == 1
    assert corps["molecules"] == ["PARACETAMOL"] and corps["duree_ms"] >= 0
    assert client.post("/api/chat", json={"question": ""}).status_code == 422


def test_chat_stream():
    client = TestClient(main.creer_app(graphe=FauxGraphe(), payloads=PAYLOADS))
    r = client.post("/api/chat/stream", json={"question": "Posologie du paracétamol ?"})
    assert r.headers["content-type"].startswith("text/event-stream")
    evts = evenements_sse(r.text)
    assert [e for e, _ in evts] == ["etape", "etape", "etape", "reponse"]
    assert evts[1][1] == {"noeud": "retrieve", "libelle": "Recherche dans les notices"}
    final = evts[-1][1]
    assert final["reponse"] == ETAT_FINAL["reponse"] and final["type_question"] == "info_generale"


def test_chat_stream_premier_chargement(monkeypatch):
    """Agent pas encore chargé : étape « chargement », puis des commentaires SSE tant qu'il se construit."""
    import time

    monkeypatch.setattr(main, "ATTENTE_SSE_S", 0.02)
    app = main.creer_app(payloads=PAYLOADS)
    services = app.state.services

    def charger_lentement():
        if services._graphe is None:
            time.sleep(0.2)
            services._graphe = FauxGraphe()
        return services._graphe

    monkeypatch.setattr(services, "graphe", charger_lentement)
    texte = TestClient(app).post("/api/chat/stream", json={"question": "Posologie du paracétamol ?"}).text
    blocs = texte.strip().split("\n\n")
    assert any(b.startswith(": chargement") for b in blocs)
    evts = evenements_sse("\n\n".join(b for b in blocs if not b.startswith(":")))
    assert evts[0] == ("etape", {"noeud": "chargement", "libelle": "Chargement de l'agent (premier appel)"})
    assert evts[-1][0] == "reponse"
    # deuxième appel : agent déjà chargé, ni étape de chargement ni commentaire
    texte = TestClient(app).post("/api/chat/stream", json={"question": "Posologie du paracétamol ?"}).text
    assert ": chargement" not in texte and "chargement" not in [e[1].get("noeud") for e in evenements_sse(texte)]


def test_chat_stream_erreur():
    client = TestClient(main.creer_app(graphe=FauxGraphe(erreur=RuntimeError("panne")), payloads=PAYLOADS))
    evts = evenements_sse(client.post("/api/chat/stream", json={"question": "Posologie ?"}).text)
    assert evts[-1] == ("erreur", {"detail": "RuntimeError: panne"})


def test_side_effects(client):
    r = client.get("/api/side-effects", params={"drug": "paracétamol"})
    assert r.status_code == 200
    assert [e["effet"] for e in r.json()["effets"]] == ["Choc anaphylactique", "Nausées"]
    assert client.get("/api/side-effects", params={"drug": "Zorglub"}).json()["nb_effets"] == 0
    assert client.get("/api/side-effects", params={"drug": "paracétamol", "tri": "autre"}).status_code == 422


def test_interactions(monkeypatch):
    from mcp_server.tools import check_interaction as ci
    from tests.test_check_interaction import ENTREES, INDEX
    from tests.test_check_interaction import PAYLOADS as PAYLOADS_INTERACTIONS

    monkeypatch.setattr(ci, "thesaurus", lambda: (ENTREES, INDEX))
    client = TestClient(main.creer_app(graphe=FauxGraphe(), payloads=PAYLOADS_INTERACTIONS))
    corps = client.get("/api/interactions", params={"drug_a": "ibuprofène", "drug_b": "warfarine"}).json()
    assert (corps["niveau"], corps["methode"]) == ("déconseillée", "thesaurus") and corps["passages"]
    inconnu = client.get("/api/interactions", params={"drug_a": "Zorglub", "drug_b": "warfarine"}).json()
    assert inconnu["niveau"] == "aucune trouvée" and "Zorglub" in inconnu["message"]
    assert client.get("/api/interactions", params={"drug_a": "a", "drug_b": "warfarine"}).status_code == 422


def test_benchmarks(client, tmp_path, monkeypatch):
    resultat = {"meta": {"date": "2026-11-13T16:33:00", "commit": "bb9ba10"},
                "configs": {"bm25": {"moyennes": {"mrr": 0.5}}, "hybride": {"moyennes": {"mrr": 0.7}}}}
    (tmp_path / "retrieval_20261113-1633_bb9ba10.json").write_text(json.dumps(resultat), encoding="utf-8")
    (tmp_path / "pas_un_resultat.json").write_text("[1, 2]", encoding="utf-8")
    monkeypatch.setattr(main, "RESULTATS", tmp_path)
    liste = client.get("/api/benchmarks").json()
    assert [b["nom"] for b in liste] == ["retrieval_20261113-1633_bb9ba10"]
    assert liste[0]["moyennes"]["hybride"]["mrr"] == 0.7 and liste[0]["type"] == "retrieval"
    assert client.get("/api/benchmarks/retrieval_20261113-1633_bb9ba10").json()["meta"]["commit"] == "bb9ba10"
    assert client.get("/api/benchmarks/inconnu").status_code == 404
    assert client.get("/api/benchmarks/..%2Fsecret").status_code in (400, 404)


def test_etapes_du_graphe_ont_un_libelle():
    """Chaque nœud du graphe, check_interaction compris, a un libellé lisible dans le flux SSE."""
    from agent.graph import construire_graphe
    graphe = construire_graphe(None, None, outil_interaction=lambda a, b: None, outil_effets=lambda m: None)
    assert set(graphe.get_graph().nodes) - {"__start__", "__end__"} <= set(main.LIBELLES_ETAPES)
