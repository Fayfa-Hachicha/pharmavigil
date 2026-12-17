"""generate : rédige la réponse citée [n] à partir des passages retenus.

Après un refus de verify_citations, le LLM reçoit aussi sa réponse précédente et ne corrige que les phrases en
cause : la réécrire entièrement risquait d'introduire de nouvelles erreurs."""
import re

from agent import prompts
from agent.llm import LLM
from agent.state import EtatAgent


def generate(etat: EtatAgent, llm: LLM) -> EtatAgent:
    message = prompts.message_generate(etat["question"], etat["passages_retenus"], etat.get("retour_verification"),
                                       etat.get("reponse"))
    texte = re.sub(r"【(\d+)[^】]*】", r"[\1]", llm.rediger(prompts.GENERATE, message))    # citations propres à gpt-oss
    return {"reponse": texte, "tentatives": etat.get("tentatives", 0) + 1}
