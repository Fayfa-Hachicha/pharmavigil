"""grade_evidence : garde les passages pertinents et décide s'il y a assez de preuves pour répondre.

Trois filtres successifs :
1. seuil de score (optionnel) : utile quand le score a une échelle stable, typiquement le score du
   reranker ; avec un score cosinus ou RRF, laisser None et s'en remettre au LLM ;
2. taille : des passages entiers, dans l'ordre du classement, jusqu'à MAX_CARACTERES au total ;
3. jugement du LLM : quels passages parlent vraiment du sujet, et suffisent-ils pour répondre ?
Sinon : abstention.

Question sur deux médicaments dont la paire est dans le thésaurus ANSM : l'entrée officielle répond à la
question, le jugement du LLM est inutile (un appel de moins).
"""
from pydantic import BaseModel, Field

from agent import prompts
from agent.llm import LLM
from agent.state import EtatAgent
from rag.types import Passage

# Les mêmes passages sont envoyés à grade_evidence, generate et verify_citations. ~3,6 caractères par token : sans
# limite, huit rubriques longues dépassaient à elles seules les 8 000 tokens par minute de Groq (HTTP 413).
MAX_CARACTERES = 9000
MAX_CARACTERES_OUTIL = 5000      # un outil (thésaurus, tableau des effets) répond déjà ; les notices complètent


def limiter(passages: list[Passage], max_caracteres: int = MAX_CARACTERES) -> list[Passage]:
    """Passages entiers (jamais coupés : une condition ou une dose peut être à la fin), les mieux classés d'abord.
    Un passage trop long pour la place restante est sauté. Le premier est toujours gardé."""
    gardes, total = [], 0
    for p in passages:
        if not gardes or total + len(p.texte) <= max_caracteres:
            gardes.append(p)
            total += len(p.texte)
    return gardes


def paire_du_thesaurus(etat: EtatAgent, passages: list[Passage]) -> bool:
    return (etat.get("type_question") == "interaction" and len(etat.get("molecules") or []) == 2
            and passages[0].meta.get("doc_type") == "thesaurus")


def niveau_selon_cas(etat: EtatAgent) -> bool:
    """Paire dont le niveau officiel dépend de la dose ou de la situation (aspirine + anticoagulant). Reformulés par le
    LLM, ces cas étaient mélangés sans que la vérification le voie : l'agent donne le texte officiel."""
    passages = etat.get("passages_retenus") or []
    return bool(passages) and paire_du_thesaurus(etat, passages) and bool(passages[0].meta.get("niveau_selon_cas"))


class Evaluation(BaseModel):
    pertinents: list[int] = Field(description="numéros des passages utiles pour répondre")
    suffisant: bool = Field(description="les passages pertinents permettent de répondre au moins en partie")


def grade_evidence(etat: EtatAgent, llm: LLM, seuil_score: float | None = None) -> EtatAgent:
    passages = etat.get("passages") or []
    if seuil_score is not None:
        passages = [p for p in passages if p.score >= seuil_score]
    if not passages:
        return {"passages_retenus": [], "abstention": "aucun_passage"}
    passages = limiter(passages, MAX_CARACTERES_OUTIL if passages[0].meta.get("repli") else MAX_CARACTERES)
    if paire_du_thesaurus(etat, passages):
        return {"passages_retenus": passages, "abstention": None}

    evaluation = llm.structurer(prompts.GRADE, prompts.message_grade(etat["question"], passages), Evaluation)
    numeros = sorted({n for n in evaluation.pertinents if 1 <= n <= len(passages)})
    retenus = [passages[n - 1] for n in numeros]
    if not retenus or not evaluation.suffisant:
        return {"passages_retenus": retenus, "abstention": "preuves_insuffisantes"}
    return {"passages_retenus": retenus, "abstention": None}
