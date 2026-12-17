"""Branchement de l'agent sur le serveur MCP : un retriever qui appelle l'outil `search_leaflets`.

`RetrieverMCP` respecte le protocole `Retriever` (rag/types.py) : le graphe ne change pas, seul le
retriever injecté dans `construire_graphe(llm, retriever)` change.

    python -m agent.graph "Posologie du paracétamol ?" --retriever mcp                 # lance le serveur (stdio)
    python -m agent.graph "…" --retriever mcp --mcp-url http://127.0.0.1:8001/mcp      # serveur HTTP déjà lancé

Fonctionnement : le client MCP est asynchrone et les nœuds du graphe sont synchrones. Une boucle asyncio
tourne donc dans un fil d'arrière-plan et garde UNE session ouverte pendant toute la vie du retriever (avec
stdio, rouvrir une session relancerait le serveur et rechargerait le modèle d'embeddings à chaque question).
L'outil est chargé avec langchain-mcp-adapters (`load_mcp_tools`) et renvoie sa sortie structurée.

Traduction des filtres de l'agent vers les paramètres de l'outil :

| filtre de l'agent                        | paramètre de l'outil                                      |
|------------------------------------------|-----------------------------------------------------------|
| molecules = "IBUPROFENE"                 | drug = "IBUPROFENE"                                       |
| doc_type = "rcp" + section_num = ["4.2"] | doc_type = "rcp" + section = "posologie" (même filtre)    |
| section_num = "4.8"                      | section = "4.8"                                           |
| source, lang                             | source, lang                                              |

Différence avec le retriever direct : l'outil met toujours les spécialités à une seule substance devant les
associations quand `drug` est une molécule (l'agent, lui, ne le fait pas pour les questions d'interaction).
"""
import asyncio
import contextlib
import os
import sys
import threading
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Self

from ingestion.schema import empreinte_texte
from mcp_server.tools.check_interaction import ResultatInteraction
from mcp_server.tools.extract_side_effects import ResultatEffets
from rag.rubriques import SECTIONS
from rag.types import Filtres, Passage

RACINE = Path(__file__).resolve().parents[1]
K_MAX = 20                     # limite de l'outil search_leaflets
FILTRES_GERES = {"molecules", "doc_type", "section_num", "source", "lang"}


class ErreurMCP(RuntimeError):
    """Le serveur MCP n'a pas pu être joint ou l'outil a renvoyé une erreur."""


def rubrique_de(doc_type: str | None, sections: list[str]) -> str | None:
    """Rubrique dont les numéros, pour ce type de document, sont exactement `sections` (posologie -> rcp 4.2)."""
    if doc_type is None:
        return None
    return next((r for r, par_type in SECTIONS.items() if par_type.get(doc_type) == sections), None)


def arguments_outil(requete: str, filtres: Filtres | None, k: int) -> list[dict]:
    """Appels de search_leaflets équivalents à `rechercher(requete, filtres, k)` (souvent un seul)."""
    filtres = dict(filtres or {})
    inconnus = set(filtres) - FILTRES_GERES
    if inconnus:
        raise ValueError(f"filtres non gérés par search_leaflets : {sorted(inconnus)}")
    base: dict = {"query": requete, "k": min(k, K_MAX)}
    for champ in ("doc_type", "source", "lang"):
        if filtres.get(champ):
            base[champ] = filtres[champ]

    section_num = filtres.get("section_num")
    if isinstance(section_num, list):
        rubrique = rubrique_de(filtres.get("doc_type"), section_num)
        sections = [rubrique] if rubrique else section_num      # sinon : un appel par numéro de rubrique
    else:
        sections = [section_num]
    molecules = filtres.get("molecules")
    molecules = molecules if isinstance(molecules, list) else [molecules]

    appels = []
    for molecule in molecules:
        for section in sections:
            args = dict(base)
            if molecule:
                args["drug"] = molecule
            if section:
                args["section"] = section
            appels.append(args)
    return appels


def passage_depuis_outil(p: dict) -> Passage:
    """Reconstruit un Passage à partir d'un `PassageTrouve` de l'outil (mêmes métadonnées de citation)."""
    meta = {k: v for k, v in p.items() if k not in ("rang", "score", "texte", "reference")}
    meta["text"] = p["texte"]
    meta["text_hash"] = empreinte_texte(p["texte"])       # sert à dédupliquer les génériques (rag.rubriques.fusionner)
    return Passage(chunk_id=p["chunk_id"], texte=p["texte"], score=float(p["score"]), meta=meta)


@contextlib.asynccontextmanager
async def session_stdio(commande: list[str] | None = None) -> AsyncIterator:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    commande = commande or [sys.executable, "-m", "mcp_server.server"]
    # env complet : par défaut le SDK ne transmet qu'une liste réduite de variables (pas PHARMAVIGIL_*, HF_HOME…)
    parametres = StdioServerParameters(command=commande[0], args=commande[1:], cwd=str(RACINE),
                                       env=dict(os.environ))
    async with stdio_client(parametres) as (lecture, ecriture), ClientSession(lecture, ecriture) as session:
        yield session


@contextlib.asynccontextmanager
async def session_http(url: str) -> AsyncIterator:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    async with streamablehttp_client(url) as (lecture, ecriture, _), ClientSession(lecture, ecriture) as session:
        yield session


class RetrieverMCP:
    """Retriever qui interroge l'outil MCP search_leaflets. À fermer avec `fermer()` (ou `with`)."""

    def __init__(self, url: str | None = None, commande: list[str] | None = None,
                 ouvrir_session: Callable[[], AbstractAsyncContextManager] | None = None,
                 delai_demarrage: float = 180.0, delai_appel: float = 120.0):
        if ouvrir_session is None:
            ouvrir_session = (lambda: session_http(url)) if url else (lambda: session_stdio(commande))
        self._ouvrir_session = ouvrir_session
        self._delai_appel = delai_appel
        self._boucle = asyncio.new_event_loop()
        self._pret = threading.Event()
        self._arret: asyncio.Event | None = None
        self._outils: dict = {}
        self._erreur: BaseException | None = None
        self._fil = threading.Thread(target=self._tourner, name="pharmavigil-mcp", daemon=True)
        self._fil.start()
        if not self._pret.wait(delai_demarrage):
            raise ErreurMCP(f"le serveur MCP n'a pas répondu en {delai_demarrage:.0f} s")
        if self._erreur:
            raise ErreurMCP(f"connexion au serveur MCP impossible : {self._erreur}") from self._erreur

    def _tourner(self) -> None:
        asyncio.set_event_loop(self._boucle)
        try:
            self._boucle.run_until_complete(self._vie())
        except BaseException as e:  # noqa: BLE001 (transmis au fil appelant par self._erreur)
            self._erreur = e
        finally:
            self._pret.set()

    async def _vie(self) -> None:
        """Ouvre la session, charge l'outil, puis attend l'arrêt : la session reste ouverte entre les appels."""
        from langchain_mcp_adapters.tools import load_mcp_tools

        self._arret = asyncio.Event()
        async with self._ouvrir_session() as session:
            await session.initialize()
            outils = {o.name: o for o in await load_mcp_tools(session)}
            if "search_leaflets" not in outils:
                raise ErreurMCP("le serveur MCP n'expose pas l'outil search_leaflets")
            self._outils = outils
            self._pret.set()
            await self._arret.wait()

    async def _invoquer(self, nom: str, args: dict) -> dict:
        message = await self._outils[nom].ainvoke({"type": "tool_call", "id": nom, "name": nom, "args": args})
        if getattr(message, "status", "success") == "error":
            raise ErreurMCP(f"{nom} : {message.content}")
        return (message.artifact or {}).get("structured_content") or {}

    def _appeler(self, nom: str, args: dict) -> dict:
        """Appelle un outil depuis un nœud synchrone et renvoie sa sortie structurée."""
        if not self._outils or not self._fil.is_alive():
            raise ErreurMCP("la session MCP est fermée")
        if nom not in self._outils:
            raise ErreurMCP(f"le serveur MCP n'expose pas l'outil {nom}")
        return asyncio.run_coroutine_threadsafe(self._invoquer(nom, args), self._boucle).result(self._delai_appel)

    def check_interaction(self, drug_a: str, drug_b: str) -> ResultatInteraction:
        """Outil check_interaction par le protocole (nœud check_interaction de l'agent)."""
        return ResultatInteraction.model_validate(
            self._appeler("check_interaction", {"drug_a": drug_a, "drug_b": drug_b}))

    def extract_side_effects(self, drug: str) -> ResultatEffets:
        """Outil extract_side_effects par le protocole (nœud effets_indesirables de l'agent)."""
        return ResultatEffets.model_validate(self._appeler("extract_side_effects", {"drug": drug}))

    def rechercher(self, requete: str, filtres: Filtres | None = None, k: int = 5) -> list[Passage]:
        passages: dict[str, Passage] = {}
        for args in arguments_outil(requete, filtres, k):
            for p in self._appeler("search_leaflets", args).get("passages", []):
                passages.setdefault(p["chunk_id"], passage_depuis_outil(p))
        # un seul appel : l'ordre de l'outil est gardé ; plusieurs : tri stable par score décroissant
        resultat = list(passages.values())
        if len(arguments_outil(requete, filtres, k)) > 1:
            resultat.sort(key=lambda p: p.score, reverse=True)
        return resultat[:k]

    def fermer(self) -> None:
        if self._arret is not None and self._fil.is_alive():
            self._boucle.call_soon_threadsafe(self._arret.set)
            self._fil.join(timeout=15)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_) -> None:
        self.fermer()
