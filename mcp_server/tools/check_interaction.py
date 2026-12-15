"""Outil MCP check_interaction : niveau d'interaction entre deux médicaments, thésaurus ANSM d'abord, RCP sinon.

La logique est dans interactions/check.py (indépendante de MCP, évaluée sur les 34 paires validées par
eval/check_interaction.py) ; voir docs/check_interaction.md. Ce module charge ses sources une seule fois
(thésaurus structuré data/processed/thesaurus.json, répertoire des noms, rubriques 4.5 des RCP) et traduit
les erreurs de nom (inconnu, hors périmètre, ambigu) en ErreurParametre, que le serveur MCP et l'API
renvoient comme message d'erreur.
"""
import threading

from interactions.check import ResultatInteraction, SourcesInteractions, charger_sources
from interactions.check import check_interaction as verifier
from interactions.noms import ErreurNom
from mcp_server.tools.search_leaflets import ErreurParametre

__all__ = ["ResultatInteraction", "check_interaction", "definir_sources"]

_sources: SourcesInteractions | None = None
_payloads_sources: list[dict] | None = None
_verrou = threading.Lock()


def definir_sources(sources: SourcesInteractions | None) -> None:
    """Remplace les sources chargées (tests) ; None : rechargement au prochain appel."""
    global _sources, _payloads_sources
    with _verrou:
        _sources, _payloads_sources = sources, (sources.payloads if sources else None)


def obtenir_sources(payloads: list[dict]) -> SourcesInteractions:
    global _sources, _payloads_sources
    with _verrou:
        if _sources is None or _payloads_sources is not payloads:
            _sources, _payloads_sources = charger_sources(payloads=payloads), payloads
        return _sources


def check_interaction(payloads: list[dict], drug_a: str, drug_b: str) -> ResultatInteraction:
    if not drug_a or not drug_a.strip() or not drug_b or not drug_b.strip():
        raise ErreurParametre("drug_a et drug_b sont obligatoires.")
    try:
        return verifier(drug_a.strip(), drug_b.strip(), obtenir_sources(payloads))
    except ErreurNom as e:
        raise ErreurParametre(str(e)) from e
