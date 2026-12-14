"""LLM local du benchmark (eval/llm_local.py), testé sans serveur Ollama."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import BaseModel

from agent.llm import ErreurLLM


class Resultat(BaseModel):
    valide: bool


@pytest.fixture
def constructeur(monkeypatch):
    import openai

    for var in ("OLLAMA_BASE_URL", "OLLAMA_MODELE"):
        monkeypatch.delenv(var, raising=False)
    mock = Mock(side_effect=lambda **_: Mock())
    monkeypatch.setattr(openai, "OpenAI", mock)
    return mock


def repondre(llm, texte, fin="stop"):
    llm.client.chat.completions.create.return_value = SimpleNamespace(choices=[
        SimpleNamespace(finish_reason=fin, message=SimpleNamespace(content=texte, refusal=None))
    ])


def test_client_sans_cle(constructeur):
    from eval.llm_local import LLMOllama

    llm = LLMOllama()
    options = constructeur.call_args.kwargs
    assert options["base_url"] == "http://localhost:11434/v1"
    assert options["api_key"] and options["max_retries"] == 1
    assert llm.modele == "pharmavigil-qwen2.5-3b"
    repondre(llm, " texte ")
    assert llm.rediger("systeme", "question") == "texte"
    assert llm.client.chat.completions.create.call_args.kwargs["max_tokens"] == 8000


def test_sortie_structuree_et_erreurs(constructeur):
    from eval.llm_local import LLMOllama

    llm = LLMOllama()
    repondre(llm, '{"valide": true}')
    assert llm.structurer("systeme", "question", Resultat).valide is True
    assert llm.client.chat.completions.create.call_args.kwargs["response_format"]["type"] == "json_schema"
    repondre(llm, "texte", fin="length")
    with pytest.raises(ErreurLLM, match="Ollama"):
        llm.rediger("systeme", "question")


def test_variables(constructeur, monkeypatch):
    from eval.llm_local import LLMOllama

    monkeypatch.setenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434/v1")
    monkeypatch.setenv("OLLAMA_MODELE", "qwen2.5:7b")
    llm = LLMOllama()
    assert constructeur.call_args.kwargs["base_url"] == "http://host.docker.internal:11434/v1"
    assert llm.modele == "qwen2.5:7b"
