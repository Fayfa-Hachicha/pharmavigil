"""API FastAPI de PharmaVigil.

    uvicorn api.main:app --reload --port 8000          # docs OpenAPI : http://localhost:8000/docs

| méthode | route                      | rôle                                                                 |
|---------|----------------------------|----------------------------------------------------------------------|
| GET     | /api/health                | état du service (ce qui est chargé)                                  |
| GET     | /api/drugs                 | molécules du corpus (listes déroulantes du frontend)                 |
| POST    | /api/chat                  | question -> réponse citée de l'agent LangGraph (JSON)                |
| POST    | /api/chat/stream           | idem en SSE : un événement par étape du graphe, puis la réponse      |
| GET     | /api/side-effects?drug=…   | effets indésirables structurés (même logique que l'outil MCP)        |
| GET     | /api/interactions?drug_a=…&drug_b=… | niveau d'interaction (même logique que l'outil MCP check_interaction) |
| GET     | /api/benchmarks            | résumé des résultats versionnés dans eval/results/                   |
| GET     | /api/benchmarks/{nom}      | un fichier de résultats complet                                      |

Le retriever et les payloads sont ceux du serveur MCP (mcp_server.server.etat) : chargés une seule fois,
au premier appel qui en a besoin. Le graphe (LLM + retriever) est créé au premier appel du chat. Pour les
tests, `creer_app(graphe=…, payloads=…)` injecte des faux.

Format SSE de /api/chat/stream (text/event-stream) :
    event: etape     data: {"noeud": "retrieve", "libelle": "Recherche dans les notices"}
    : chargement en cours                  (commentaire toutes les 10 s pendant le premier chargement)
    event: reponse   data: {ReponseChat}
    event: erreur    data: {"detail": "…"}
"""
import json
import os
import re
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from classifier.predire import charger_classifieur
from ingestion.dci_cibles import DCI_CIBLES, NOMS_FR
from mcp_server.tools.check_interaction import ResultatInteraction, check_interaction
from mcp_server.tools.extract_side_effects import ResultatEffets, extract_side_effects
from mcp_server.tools.search_leaflets import ErreurParametre

RACINE = Path(__file__).resolve().parents[1]
RESULTATS = RACINE / "eval" / "results"
VERSION = "0.1.0"

ATTENTE_SSE_S = 10.0          # intervalle des commentaires SSE pendant le chargement de l'agent
LIBELLES_ETAPES = {
    "chargement": "Chargement de l'agent (premier appel)",
    "router": "Analyse de la question",
    "retrieve": "Recherche dans les notices",
    "check_interaction": "Vérification de l'interaction (thésaurus ANSM)",
    "effets_indesirables": "Lecture des effets indésirables par fréquence",
    "grade_evidence": "Évaluation des passages",
    "generate": "Rédaction de la réponse citée",
    "verify_citations": "Vérification des citations",
    "repli_officiel": "Reprise du texte officiel",
    "abstain": "Abstention",
    "finaliser": "Finalisation",
}


class QuestionChat(BaseModel):
    question: str = Field(min_length=3, max_length=1000, examples=["Quelle est la posologie du paracétamol chez l'adulte ?"])


class ReponseChat(BaseModel):
    question: str
    reponse: str
    sources: list[dict] = Field(default_factory=list, description="citations [n] : extrait, page, lien")
    abstention: str | None = None
    type_question: str | None = None
    molecules: list[str] = Field(default_factory=list)
    duree_ms: int


class Medicament(BaseModel):
    cle: str = Field(description="clé de la molécule (filtre `molecules`), ex. « IBUPROFENE »")
    nom: str = Field(description="nom français, ex. « ibuprofène »")


class ResumeBenchmark(BaseModel):
    nom: str
    type: str
    date: str | None = None
    commit: str | None = None
    meta: dict
    moyennes: dict[str, dict[str, float]]


def _sse(evenement: str, donnees: Any) -> str:
    return f"event: {evenement}\ndata: {json.dumps(donnees, ensure_ascii=False)}\n\n"


def reponse_depuis_etat(question: str, etat: dict, debut: float) -> ReponseChat:
    return ReponseChat(question=question, reponse=etat.get("reponse", ""), sources=etat.get("sources") or [],
                       abstention=etat.get("abstention"), type_question=etat.get("type_question"),
                       molecules=etat.get("molecules") or [], duree_ms=round((time.perf_counter() - debut) * 1000))


class Services:
    """Dépendances lourdes, créées à la demande et partagées entre les requêtes."""

    def __init__(self, graphe=None, payloads: list[dict] | None = None):
        self._graphe, self._payloads = graphe, payloads
        self._verrou = threading.Lock()

    def payloads(self) -> list[dict]:
        if self._payloads is None:
            from mcp_server.server import etat
            self._payloads = etat.obtenir_payloads()
        return self._payloads

    def graphe(self):
        with self._verrou:
            if self._graphe is None:
                from agent.graph import construire_graphe
                from agent.llm import EFFORT_AGENT, LLMCompatibleOpenAI
                from mcp_server.server import etat
                from rag.marques import marques_du_corpus
                retriever = self._retriever_agent(etat)
                # agent branché sur le serveur MCP : l'outil passe par la même session ; sinon, appel direct
                outil = getattr(retriever, "check_interaction", None) or (
                    lambda a, b: check_interaction(self.payloads(), a, b))
                outil_effets = getattr(retriever, "extract_side_effects", None) or (
                    lambda molecule: extract_side_effects(self.payloads(), molecule))
                self._graphe = construire_graphe(LLMCompatibleOpenAI(effort=EFFORT_AGENT), retriever,
                                                 outil_interaction=outil, outil_effets=outil_effets,
                                                 marques=marques_du_corpus(self.payloads()))
        return self._graphe

    @staticmethod
    def _retriever_agent(etat):
        """PHARMAVIGIL_AGENT_RETRIEVER=mcp : l'agent passe par l'outil MCP search_leaflets (serveur HTTP donné
        par PHARMAVIGIL_MCP_URL, sinon lancé en stdio) ; par défaut, le retriever chargé dans ce processus."""
        if os.environ.get("PHARMAVIGIL_AGENT_RETRIEVER", "direct").lower() == "mcp":
            from agent.mcp_client import RetrieverMCP
            return RetrieverMCP(url=os.environ.get("PHARMAVIGIL_MCP_URL") or None)
        return etat.obtenir_retriever()

    def graphe_pret(self) -> bool:
        return self._graphe is not None

    def etat(self) -> dict[str, bool]:
        return {"payloads": self._payloads is not None, "agent": self._graphe is not None}


def avec_battements(fonction):
    """Exécute `fonction` dans un fil et, tant qu'elle n'a pas fini, émet un commentaire SSE (« : … ») toutes
    les ATTENTE_SSE_S secondes ; renvoie son résultat (`x = yield from avec_battements(f)`).

    Le premier appel du chat charge le retriever et le modèle d'embeddings (plusieurs minutes sur CPU avec une
    connexion lente) : sans octet envoyé, nginx coupe le flux au bout de proxy_read_timeout. Les clients SSE
    ignorent les commentaires.
    """
    with ThreadPoolExecutor(max_workers=1) as pool:
        futur = pool.submit(fonction)
        while True:
            try:
                return futur.result(timeout=ATTENTE_SSE_S)
            except TimeoutError:
                yield ": chargement en cours\n\n"


def entree_agent(question: str) -> dict:
    return {"question": question, "tentatives": 0, "abstention": None}


def lire_benchmark(chemin: Path) -> ResumeBenchmark:
    with open(chemin, encoding="utf-8") as f:
        contenu = json.load(f)
    meta = contenu.get("meta", {})
    return ResumeBenchmark(
        nom=chemin.stem, type=chemin.stem.split("_", 1)[0], date=meta.get("date"), commit=meta.get("commit"),
        meta=meta,
        moyennes={nom: r.get("moyennes", {}) for nom, r in contenu.get("configs", {}).items()},
    )


def creer_app(graphe=None, payloads: list[dict] | None = None,
              origines: list[str] | None = None) -> FastAPI:
    services = Services(graphe, payloads)
    app = FastAPI(title="PharmaVigil API", version=VERSION,
                  description="Assistant de pharmacovigilance fondé sur les notices officielles (ANSM, EMA). "
                              "Outil d'information, pas un dispositif médical.")
    origines = origines or os.environ.get("PHARMAVIGIL_CORS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    app.add_middleware(CORSMiddleware, allow_origins=origines, allow_methods=["GET", "POST"], allow_headers=["*"])
    app.state.services = services

    @app.get("/api/health")
    def health() -> dict:
        return {"statut": "ok", "version": VERSION, "charge": services.etat()}

    @app.get("/api/drugs")
    def drugs() -> list[Medicament]:
        return sorted((Medicament(cle=cle, nom=NOMS_FR.get(cle, cle.lower())) for cle in DCI_CIBLES),
                      key=lambda m: m.nom)

    @app.post("/api/chat")
    def chat(entree: QuestionChat) -> ReponseChat:
        debut = time.perf_counter()
        etat = services.graphe().invoke(entree_agent(entree.question))
        return reponse_depuis_etat(entree.question, etat, debut)

    @app.post("/api/chat/stream")
    def chat_stream(entree: QuestionChat) -> StreamingResponse:
        def evenements() -> Iterator[str]:
            debut, etat = time.perf_counter(), entree_agent(entree.question)
            try:
                if not services.graphe_pret():
                    yield _sse("etape", {"noeud": "chargement", "libelle": LIBELLES_ETAPES["chargement"]})
                graphe = yield from avec_battements(services.graphe)
                for maj in graphe.stream(etat, stream_mode="updates"):
                    for noeud, champs in maj.items():
                        etat.update(champs or {})
                        yield _sse("etape", {"noeud": noeud, "libelle": LIBELLES_ETAPES.get(noeud, noeud)})
                yield _sse("reponse", reponse_depuis_etat(entree.question, etat, debut).model_dump())
            except Exception as e:  # noqa: BLE001 (flux déjà ouvert : toute erreur passe par un événement)
                yield _sse("erreur", {"detail": f"{type(e).__name__}: {e}"})

        return StreamingResponse(evenements(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/side-effects")
    def side_effects(drug: str = Query(min_length=2, description="substance ou nom commercial"),
                     source: Literal["ANSM", "EMA"] | None = None,
                     doc_type: Literal["rcp", "notice"] | None = None,
                     tri: Literal["gravite", "frequence"] = "gravite") -> ResultatEffets:
        try:
            return extract_side_effects(services.payloads(), drug, source=source, doc_type=doc_type, tri=tri,
                                        classifieur=charger_classifieur())
        except ErreurParametre as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    @app.get("/api/interactions")
    def interactions(drug_a: str = Query(min_length=2, description="premier médicament (substance ou nom commercial)"),
                     drug_b: str = Query(min_length=2, description="second médicament")) -> ResultatInteraction:
        try:
            return check_interaction(services.payloads(), drug_a, drug_b)
        except ErreurParametre as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    @app.get("/api/benchmarks")
    def benchmarks() -> list[ResumeBenchmark]:
        fichiers = sorted(RESULTATS.glob("*.json"), reverse=True) if RESULTATS.exists() else []
        resumes = []
        for chemin in fichiers:
            try:
                resumes.append(lire_benchmark(chemin))
            except (OSError, ValueError, AttributeError):
                continue      # fichier qui n'est pas un résultat de benchmark (ex. paires d'interactions)
        return resumes

    @app.get("/api/benchmarks/{nom}")
    def benchmark(nom: str) -> dict:
        if not re.fullmatch(r"[\w.\-]+", nom):
            raise HTTPException(status_code=400, detail="nom de fichier invalide")
        chemin = RESULTATS / f"{nom}.json"
        if not chemin.is_file():
            raise HTTPException(status_code=404, detail=f"résultat « {nom} » introuvable")
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)

    return app


app = creer_app()
