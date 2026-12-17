"""repli_officiel : réponse sans LLM, quand un outil a déjà donné l'information officielle.

Utilisé quand le niveau d'une interaction dépend de la dose ou de la situation, et quand la rédaction échoue (citations toujours refusées, LLM indisponible) alors que les passages retenus
contiennent l'entrée du thésaurus ANSM ou le tableau des effets indésirables : il serait dommage, et moins sûr, de
ne rien donner. Le texte est celui de la source, sans reformulation. Ces passages portent une phrase
d'introduction dans `meta["repli"]` (nodes/check_interaction.py, nodes/effets_indesirables.py).
"""
from agent.state import EtatAgent
from rag.types import Passage


def passages_officiels(etat: EtatAgent) -> list[tuple[int, Passage]]:
    """(numéro de citation, passage) des passages retenus qui viennent d'un outil."""
    return [(n, p) for n, p in enumerate(etat.get("passages_retenus") or [], start=1) if p.meta.get("repli")]


def repli_officiel(etat: EtatAgent) -> EtatAgent:
    officiels = passages_officiels(etat)
    blocs: list[str] = []
    for n, p in officiels:
        if p.meta["repli"] not in blocs:
            blocs.append(p.meta["repli"])
        blocs += [f"- {' '.join(ligne.split())} [{n}]" for ligne in p.texte.splitlines()
                  if ligne.strip() and not ligne.rstrip().endswith(":")]
    return {"reponse": "\n".join(blocs), "abstention": None, "retour_verification": None,
            "sources": [p.source_ui(n) for n, p in officiels]}
