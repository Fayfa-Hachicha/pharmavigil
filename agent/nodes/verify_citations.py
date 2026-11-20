"""verify_citations : chaque [n] doit exister et soutenir réellement la phrase qui le cite.

1. contrôle structurel, sans LLM (rag.citations.controler) : numéros valides, aucune phrase sans citation ;
2. contrôle du contenu par le LLM, seulement si le premier passe.
En cas d'échec, `retour_verification` explique le problème à la génération suivante : generate est relancé
au plus MAX_REGENERATIONS fois, puis l'agent s'abstient (« citations_invalides »).
"""
from pydantic import BaseModel, Field

from agent import prompts
from agent.llm import LLM
from agent.state import EtatAgent
from rag.citations import controler

MAX_REGENERATIONS = 2


def echec(etat: EtatAgent, retour: str) -> EtatAgent:
    if etat.get("tentatives", 1) > MAX_REGENERATIONS:
        return {"retour_verification": retour, "abstention": "citations_invalides"}
    return {"retour_verification": retour}


class Verification(BaseModel):
    affirmations_non_soutenues: list[str] = Field(description="phrases dont la citation ne soutient pas le contenu")
    raisons: list[str] = Field(description="raison de chaque refus, dans le même ordre")


def verify_citations(etat: EtatAgent, llm: LLM) -> EtatAgent:
    reponse, passages = etat["reponse"], etat["passages_retenus"]

    controle = controler(reponse, len(passages))
    if not controle.valide:
        return echec(etat, controle.probleme())

    verification = llm.structurer(prompts.VERIFY, prompts.message_verify(reponse, passages), Verification)
    if verification.affirmations_non_soutenues:
        raisons = verification.raisons + [""] * len(verification.affirmations_non_soutenues)
        lignes = [f"Affirmation non soutenue par sa citation : « {a} »" + (f" ({r})" if r else "")
                  for a, r in zip(verification.affirmations_non_soutenues, raisons)]
        return echec(etat, "\n".join(lignes))

    sources = [passages[n - 1].source_ui(n) for n in sorted(controle.numeros)]
    return {"retour_verification": None, "sources": sources}
