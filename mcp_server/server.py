"""Serveur MCP PharmaVigil (FastMCP, SDK officiel `mcp` v1 : langchain-mcp-adapters demande mcp < 2).

Serveur minimal pour tester search_leaflets ; le squelette commun (transport, autres outils, tests) est
la partie d'Anas et pourra remplacer ce fichier : l'outil lui-même est dans mcp_server/tools/.

    python -m mcp_server.server                     # transport stdio (Claude Desktop, MCP Inspector, agent)
    npx @modelcontextprotocol/inspector .venv/bin/python -m mcp_server.server

Retriever : PHARMAVIGIL_RETRIEVER = hybride (défaut) | bm25 | dense ; PHARMAVIGIL_DENSE = local | qdrant.
Il est chargé au démarrage (modèle bge-m3 : ~10 s), pour que le premier appel ne fasse pas attendre le client.

Attention au transport stdio : stdout transporte le protocole, aucun print ne doit y aller (les messages
de chargement sont redirigés vers stderr).
"""
import contextlib
import logging
import os
import sys
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BeforeValidator, Field

from mcp_server.tools import search_leaflets as outil
from rag.rubriques import RUBRIQUES
from rag.types import Retriever

journal = logging.getLogger("pharmavigil.mcp")

mcp = FastMCP(
    "PharmaVigil",
    instructions=("Recherche dans les notices et RCP officiels de médicaments (ANSM, EMA). Chaque passage "
                  "renvoyé contient son texte exact et sa référence (médicament, rubrique, page, URL) : citez-les. "
                  "Outil d'information, pas un dispositif médical."),
)

_etat: dict = {"retriever": None, "payloads": None}


def _vide_vers_none(valeur):
    """Les clients (MCP Inspector…) envoient parfois "" pour une case laissée vide : c'est « pas de filtre »."""
    return None if isinstance(valeur, str) and not valeur.strip() else valeur


Optionnel = BeforeValidator(_vide_vers_none)


def definir_retriever(retriever: Retriever, payloads: list[dict]) -> None:
    """Injecte un retriever (tests, ou serveur qui partage le sien)."""
    _etat["retriever"], _etat["payloads"] = retriever, payloads


def charger(mode: str = "section") -> None:
    from rag.corpus import charger_payloads
    from rag.hybride import creer_retriever

    with contextlib.redirect_stdout(sys.stderr):
        retriever = creer_retriever(os.environ.get("PHARMAVIGIL_RETRIEVER", "hybride"), mode,
                                    os.environ.get("PHARMAVIGIL_DENSE", "local"))
    definir_retriever(retriever, list(charger_payloads(mode).values()))


@mcp.tool(title="Rechercher dans les notices de médicaments")
def search_leaflets(
    query: Annotated[str, Field(description="question ou mots-clés, en français de préférence")],
    drug: Annotated[str | None, Optionnel, Field(description="substance (« ibuprofène ») ou nom commercial (« Doliprane »)")] = None,
    section: Annotated[str | None, Optionnel, Field(description=f"rubrique ({', '.join(RUBRIQUES)}) ou numéro (« 4.8 »)")] = None,
    source: Annotated[Literal["ANSM", "EMA"] | None, Optionnel, Field(description="source des documents")] = None,
    lang: Annotated[Literal["fr", "en"] | None, Optionnel, Field(description="langue des documents")] = None,
    doc_type: Annotated[Literal["rcp", "notice"] | None, Optionnel,
                        Field(description="rcp (professionnels) ou notice (patients)")] = None,
    k: Annotated[int, Field(ge=1, le=outil.K_MAX, description="nombre de passages à renvoyer")] = 5,
) -> outil.ResultatRecherche:
    """Recherche des passages de notices et de RCP officiels (ANSM, EMA) qui répondent à la requête.

    Renvoie au plus k passages, triés par pertinence, avec leur texte exact et leurs métadonnées de citation
    (médicament, DCI, source, type de document, rubrique, page, URL, date de révision).
    """
    if _etat["retriever"] is None:
        charger()
    try:
        return outil.search_leaflets(_etat["retriever"], _etat["payloads"], query, drug=drug, section=section,
                                     source=source, lang=lang, doc_type=doc_type, k=k)
    except outil.ErreurParametre as e:
        raise ToolError(str(e)) from e


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    journal.info("chargement du retriever…")
    charger()
    journal.info("serveur MCP prêt (stdio)")
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
