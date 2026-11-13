"""generate : rédige la réponse citée [n] à partir des passages retenus."""
from agent import prompts
from agent.llm import LLM
from agent.state import EtatAgent


def generate(etat: EtatAgent, llm: LLM) -> EtatAgent:
    message = prompts.message_generate(etat["question"], etat["passages_retenus"], etat.get("retour_verification"))
    return {"reponse": llm.rediger(prompts.GENERATE, message), "tentatives": etat.get("tentatives", 0) + 1}
