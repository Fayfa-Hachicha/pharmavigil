"""grade_evidence : garde les passages pertinents et décide s'il y a assez de preuves pour répondre.

Deux filtres successifs :
1. seuil de score (optionnel) : utile quand le score a une échelle stable, typiquement le score du
   reranker ; avec un score cosinus ou RRF, laisser None et s'en remettre au LLM ;
2. jugement du LLM : quels passages parlent vraiment du sujet, et suffisent-ils pour répondre ?
Sinon : abstention.
"""
from pydantic import BaseModel, Field

from agent import prompts
from agent.llm import LLM
from agent.state import EtatAgent


class Evaluation(BaseModel):
    pertinents: list[int] = Field(description="numéros des passages utiles pour répondre")
    suffisant: bool = Field(description="les passages pertinents permettent de répondre au moins en partie")


def grade_evidence(etat: EtatAgent, llm: LLM, seuil_score: float | None = None) -> EtatAgent:
    passages = etat.get("passages") or []
    if seuil_score is not None:
        passages = [p for p in passages if p.score >= seuil_score]
    if not passages:
        return {"passages_retenus": [], "abstention": "aucun_passage"}

    evaluation = llm.structurer(prompts.GRADE, prompts.message_grade(etat["question"], passages), Evaluation)
    numeros = sorted({n for n in evaluation.pertinents if 1 <= n <= len(passages)})
    retenus = [passages[n - 1] for n in numeros]
    if not retenus or not evaluation.suffisant:
        return {"passages_retenus": retenus, "abstention": "preuves_insuffisantes"}
    return {"passages_retenus": retenus, "abstention": None}
