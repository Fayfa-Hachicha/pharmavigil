"""LLM local (Ollama) pour le benchmark « LLM par API contre LLM local » (plan, section 8).

    ollama pull qwen2.5:3b
    ollama create pharmavigil-qwen2.5-3b -f eval/Modelfile.qwen2.5-3b
    python -m eval.run_latency --llm ollama --mode 512 --n 8 --configs bm25 hybride

Ollama expose une API compatible OpenAI (Chat Completions, sorties structurées par `response_format`) :
la classe réutilise `agent.llm.LLMCompatibleOpenAI` (mêmes prompts, mêmes contrôles, mêmes abstentions
`erreur_llm`) et ne change que le client : pas de clé, délai long, une seule relance. Le module de l'agent
n'est pas modifié.

Variables : OLLAMA_BASE_URL (défaut http://localhost:11434/v1), OLLAMA_MODELE (défaut
pharmavigil-qwen2.5-3b).
"""
import os

from agent.llm import Fournisseur, LLMCompatibleOpenAI

URL_DEFAUT = "http://localhost:11434/v1"
MODELE_DEFAUT = "pharmavigil-qwen2.5-3b"
OLLAMA = Fournisseur("Ollama (local)", "", URL_DEFAUT, MODELE_DEFAUT, parametre_max="max_tokens", max_retries=1)


class LLMOllama(LLMCompatibleOpenAI):
    def __init__(self, modele: str | None = None, base_url: str | None = None, timeout_s: float = 600.0):
        import openai

        self.fournisseur = OLLAMA
        self._openai = openai
        url = base_url or os.environ.get("OLLAMA_BASE_URL", "").strip() or URL_DEFAUT
        # Le client openai exige une clé ; le serveur local l'ignore.
        self.client = openai.OpenAI(api_key="local", base_url=url, timeout=timeout_s,
                                    max_retries=OLLAMA.max_retries)
        self.modele = modele or os.environ.get("OLLAMA_MODELE", "").strip() or MODELE_DEFAUT
