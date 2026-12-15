"""Serveur MCP PharmaVigil (FastMCP, SDK officiel `mcp` v1 : langchain-mcp-adapters demande mcp < 2).

Squelette commun : un seul serveur expose tous les outils ; la logique de chaque outil est dans
mcp_server/tools/ (testable sans serveur), ce fichier ne fait que les déclarer et gérer l'état partagé
(retriever et payloads, chargés une fois).

| outil                  | entrée                                   | logique                                   |
|------------------------|------------------------------------------|-------------------------------------------|
| search_leaflets        | query + filtres (drug, section…) + k     | tools/search_leaflets.py (retriever)      |
| extract_side_effects   | drug + filtres (source, doc_type) + tri  | tools/extract_side_effects.py (payloads)  |
| check_interaction      | drug_a, drug_b                           | interactions/check.py (thésaurus ANSM + RCP)  |

Transports :

    python -m mcp_server.server                                  # stdio (Claude Desktop, MCP Inspector, agent)
    python -m mcp_server.server --transport streamable-http      # HTTP sur http://127.0.0.1:8001/mcp
    npx @modelcontextprotocol/inspector .venv/bin/python -m mcp_server.server

Variables : PHARMAVIGIL_RETRIEVER = hybride (défaut) | bm25 | dense ; PHARMAVIGIL_DENSE = local | qdrant ;
PHARMAVIGIL_MODE = section (défaut) | 512 | 1024 ; PHARMAVIGIL_MCP_HOTES = en-têtes Host acceptés en HTTP
(défaut du SDK : localhost seulement ; Docker : « mcp:*,localhost:*,127.0.0.1:* »). Le retriever est chargé au démarrage (modèle bge-m3 :
~10 s), pour que le premier appel ne fasse pas attendre le client ; --sans-prechargement le charge au
premier appel de search_leaflets (extract_side_effects n'a besoin que des payloads, chargés en ~2 s).

Attention au transport stdio : stdout transporte le protocole, aucun print ne doit y aller (les messages
de chargement sont redirigés vers stderr).
"""
import argparse
import contextlib
import logging
import os
import sys
import threading
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BeforeValidator, Field

from classifier.predire import charger_classifieur
from mcp_server.tools import check_interaction as outil_interaction
from mcp_server.tools import extract_side_effects as outil_effets
from mcp_server.tools import search_leaflets as outil_recherche
from rag.rubriques import RUBRIQUES
from rag.types import Retriever

journal = logging.getLogger("pharmavigil.mcp")

INSTRUCTIONS = (
    "Recherche dans les notices et RCP officiels de médicaments (ANSM, EMA). Chaque passage ou effet renvoyé "
    "contient sa référence (médicament, rubrique, page, URL) : citez-la. Outil d'information, pas un "
    "dispositif médical : pas de posologie personnalisée ni de diagnostic."
)

mcp = FastMCP("PharmaVigil", instructions=INSTRUCTIONS)


class Etat:
    """Retriever et payloads partagés par les outils, chargés une seule fois (thread-safe)."""

    def __init__(self):
        self.retriever: Retriever | None = None
        self.payloads: list[dict] | None = None
        self._verrou = threading.Lock()

    @staticmethod
    def mode() -> str:
        return os.environ.get("PHARMAVIGIL_MODE", "section")

    def definir(self, retriever: Retriever | None, payloads: list[dict]) -> None:
        self.retriever, self.payloads = retriever, payloads

    def obtenir_payloads(self) -> list[dict]:
        with self._verrou:
            if self.payloads is None:
                from rag.corpus import charger_payloads
                self.payloads = list(charger_payloads(self.mode()).values())
            return self.payloads

    def obtenir_retriever(self) -> Retriever:
        with self._verrou:
            if self.retriever is None:
                from rag.hybride import creer_retriever
                with contextlib.redirect_stdout(sys.stderr):
                    self.retriever = creer_retriever(os.environ.get("PHARMAVIGIL_RETRIEVER", "hybride"),
                                                     self.mode(), os.environ.get("PHARMAVIGIL_DENSE", "local"))
        return self.retriever


etat = Etat()


def definir_retriever(retriever: Retriever, payloads: list[dict]) -> None:
    """Injecte un retriever et ses payloads (tests, ou API qui partage les siens)."""
    etat.definir(retriever, payloads)


def charger() -> None:
    """Précharge le retriever, les payloads et le classifieur de gravité.

    Le classifieur doit être chargé ici, dans le thread principal : chargé paresseusement au premier appel
    d'extract_side_effects (dans un thread de travail du serveur, transport stdio), l'import de torch bloquait
    l'appel indéfiniment sous Windows.
    """
    etat.obtenir_payloads()
    etat.obtenir_retriever()
    with contextlib.redirect_stdout(sys.stderr):   # stdio : stdout porte le protocole
        charger_classifieur()


def _vide_vers_none(valeur):
    """Les clients (MCP Inspector…) envoient parfois "" pour une case laissée vide : c'est « pas de filtre »."""
    return None if isinstance(valeur, str) and not valeur.strip() else valeur


Optionnel = BeforeValidator(_vide_vers_none)
Source = Annotated[Literal["ANSM", "EMA"] | None, Optionnel, Field(description="source des documents")]
TypeDocument = Annotated[Literal["rcp", "notice"] | None, Optionnel,
                         Field(description="rcp (professionnels) ou notice (patients)")]


@mcp.tool(title="Rechercher dans les notices de médicaments")
def search_leaflets(
    query: Annotated[str, Field(description="question ou mots-clés, en français de préférence")],
    drug: Annotated[str | None, Optionnel, Field(description="substance (« ibuprofène ») ou nom commercial (« Doliprane »)")] = None,
    section: Annotated[str | None, Optionnel, Field(description=f"rubrique ({', '.join(RUBRIQUES)}) ou numéro (« 4.8 »)")] = None,
    source: Source = None,
    lang: Annotated[Literal["fr", "en"] | None, Optionnel, Field(description="langue des documents")] = None,
    doc_type: TypeDocument = None,
    k: Annotated[int, Field(ge=1, le=outil_recherche.K_MAX, description="nombre de passages à renvoyer")] = 5,
) -> outil_recherche.ResultatRecherche:
    """Recherche des passages de notices et de RCP officiels (ANSM, EMA) qui répondent à la requête.

    Renvoie au plus k passages, triés par pertinence, avec leur texte exact et leurs métadonnées de citation
    (médicament, DCI, source, type de document, rubrique, page, URL, date de révision).
    """
    try:
        return outil_recherche.search_leaflets(etat.obtenir_retriever(), etat.obtenir_payloads(), query,
                                               drug=drug, section=section, source=source, lang=lang,
                                               doc_type=doc_type, k=k)
    except outil_recherche.ErreurParametre as e:
        raise ToolError(str(e)) from e


@mcp.tool(title="Extraire les effets indésirables d'un médicament")
def extract_side_effects(
    drug: Annotated[str, Field(description="substance (« amoxicilline ») ou nom commercial (« Doliprane »)")],
    source: Source = None,
    doc_type: TypeDocument = None,
    tri: Annotated[Literal["gravite", "frequence"], Field(
        description="ordre des effets : gravité (grave d'abord) ou fréquence (très fréquent d'abord)")] = "gravite",
) -> outil_effets.ResultatEffets:
    """Liste structurée des effets indésirables d'un médicament, lue dans la rubrique « effets indésirables »
    de sa notice officielle (RCP 4.8 de préférence, sinon notice rubrique 4).

    Chaque effet a : libellé, fréquence (très fréquent, fréquent, peu fréquent, rare, très rare, fréquence
    indéterminée, ou non précisée), classe de système d'organes, gravité (grave / modéré / bénin / non classé,
    estimée par un classifieur fine-tuné s'il est installé, sinon par règles : voir gravite_methode) et le
    passage source à citer (chunk_id, référence, URL).
    """
    try:
        return outil_effets.extract_side_effects(etat.obtenir_payloads(), drug, source=source, doc_type=doc_type,
                                                 tri=tri, classifieur=charger_classifieur())
    except outil_recherche.ErreurParametre as e:
        raise ToolError(str(e)) from e


@mcp.tool(title="Vérifier une interaction entre deux médicaments")
def check_interaction(
    drug_a: Annotated[str, Field(description="premier médicament : substance (« warfarine ») ou nom commercial")],
    drug_b: Annotated[str, Field(description="second médicament : substance (« ibuprofène ») ou nom commercial")],
) -> outil_interaction.ResultatInteraction:
    """Niveau d'interaction entre deux médicaments selon le Thésaurus des interactions médicamenteuses de
    l'ANSM (septembre 2023), complété par la rubrique 4.5 de leurs RCP ; repli sur les RCP quand le thésaurus
    ne relie pas les deux substances.

    Renvoie : niveau (contre-indication, association déconseillée, précaution d'emploi, à prendre en compte,
    ou aucune trouvée), niveaux possibles selon la dose, mécanisme, conduite à tenir, source du niveau
    (thesaurus, rcp, aucune), entrées du thésaurus (page du PDF) et passages des RCP à citer (URL). Un nom
    inconnu, ambigu ou hors du périmètre du corpus renvoie une erreur explicite. « aucune trouvée » n'est pas
    une preuve d'absence d'interaction.
    """
    try:
        return outil_interaction.check_interaction(etat.obtenir_payloads(), drug_a, drug_b)
    except outil_recherche.ErreurParametre as e:
        raise ToolError(str(e)) from e


def securite_transport(hotes: str) -> TransportSecuritySettings | None:
    """Hôtes acceptés par le transport HTTP, depuis PHARMAVIGIL_MCP_HOTES (« mcp:*,localhost:* »).

    Le SDK protège contre le DNS rebinding en n'acceptant que l'en-tête Host localhost / 127.0.0.1 ; dans
    Docker, l'API appelle le serveur par le nom du service (« mcp:8001 ») et serait refusée. None : garder la
    règle du SDK.
    """
    liste = [h.strip() for h in hotes.split(",") if h.strip()]
    if not liste:
        return None
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=liste,
        allowed_origins=[f"http://{h}" for h in liste],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Serveur MCP PharmaVigil")
    parser.add_argument("--transport", default="stdio", choices=["stdio", "streamable-http", "sse"])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--sans-prechargement", action="store_true",
                        help="charger le retriever au premier appel plutôt qu'au démarrage")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    if not args.sans_prechargement:
        journal.info("chargement du retriever…")
        charger()
    if args.transport == "stdio":
        journal.info("serveur MCP prêt (stdio)")
    else:
        mcp.settings.host, mcp.settings.port = args.host, args.port
        securite = securite_transport(os.environ.get("PHARMAVIGIL_MCP_HOTES", ""))
        if securite:
            mcp.settings.transport_security = securite
        journal.info("serveur MCP prêt (%s) sur http://%s:%d", args.transport, args.host, args.port)
    mcp.run(transport=args.transport)


if __name__ == "__main__":
    main()
