"""Contrat Groq testé sans réseau ni clé réelle."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import BaseModel

from agent.llm import ErreurLLM, GroqLLM


class Resultat(BaseModel):
    valide: bool


@pytest.fixture
def llm(monkeypatch, tmp_path):
    import openai

    import agent.llm

    monkeypatch.setattr(agent.llm, "ENV_PATH", tmp_path / ".env")
    (tmp_path / ".env").write_text("GROQ_API_KEY=cle-fictive\n")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    client = Mock()
    constructeur = Mock(return_value=client)
    monkeypatch.setattr(openai, "OpenAI", constructeur)
    instance = GroqLLM(modele="modele-test")
    assert constructeur.call_args.kwargs["base_url"] == "https://api.groq.com/openai/v1"
    assert constructeur.call_args.kwargs["api_key"] == "cle-fictive"
    return instance


def reponse(llm, texte, fin="stop", refus=None):
    llm.client.chat.completions.create.return_value = SimpleNamespace(choices=[
        SimpleNamespace(finish_reason=fin, message=SimpleNamespace(content=texte, refusal=refus))
    ])


def test_structure(llm):
    reponse(llm, '{"valide": true}')
    assert llm.structurer("systeme", "question", Resultat).valide is True
    options = llm.client.chat.completions.create.call_args.kwargs
    assert options["response_format"]["type"] == "json_schema"
    assert options["model"] == "modele-test"
    schema = options["response_format"]["json_schema"]["schema"]
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["valide"]


def test_redaction(llm):
    reponse(llm, " texte ")
    assert llm.rediger("systeme", "question") == "texte"


@pytest.mark.parametrize("texte,fin,refus", [
    ("texte", "length", None), ("texte", "stop", "refus"), ("", "stop", None),
])
def test_reponse_inutilisable(llm, texte, fin, refus):
    reponse(llm, texte, fin, refus)
    with pytest.raises(ErreurLLM):
        llm.rediger("systeme", "question")


def test_json_invalide(llm):
    reponse(llm, '{"valide": []}')
    with pytest.raises(ErreurLLM, match="invalide"):
        llm.structurer("systeme", "question", Resultat)


def test_erreur_api(llm):
    import httpx
    import openai

    llm.client.chat.completions.create.side_effect = openai.APIConnectionError(
        request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    )
    with pytest.raises(ErreurLLM):
        llm.rediger("systeme", "question")


def test_cle_absente(monkeypatch, tmp_path):
    import agent.llm

    monkeypatch.setattr(agent.llm, "ENV_PATH", tmp_path / ".env")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(ErreurLLM, match="GROQ_API_KEY"):
        GroqLLM()


def test_meta_explicite(monkeypatch, tmp_path):
    import openai

    import agent.llm

    monkeypatch.setattr(agent.llm, "ENV_PATH", tmp_path / ".env")
    (tmp_path / ".env").write_text("MODEL_API_KEY=cle-fictive\n")
    for var in ("MODEL_API_KEY", "PHARMAVIGIL_FOURNISSEUR", "PHARMAVIGIL_MODELE"):
        monkeypatch.delenv(var, raising=False)
    constructeur = Mock(return_value=Mock())
    monkeypatch.setattr(openai, "OpenAI", constructeur)
    instance = agent.llm.LLMCompatibleOpenAI("meta")
    assert constructeur.call_args.kwargs["base_url"] == "https://api.meta.ai/v1"
    assert instance.modele == "muse-spark-1.3"
    reponse(instance, "texte")
    instance.rediger("systeme", "question")
    options = instance.client.chat.completions.create.call_args.kwargs
    assert options["max_completion_tokens"] == 8000 and "max_tokens" not in options


def test_schema_strict():
    from agent.llm import schema_strict
    from agent.nodes.router import Routage

    schema = schema_strict(Routage)
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"])


def test_groq(monkeypatch, tmp_path):
    import openai

    import agent.llm

    monkeypatch.setattr(agent.llm, "ENV_PATH", tmp_path / ".env")
    (tmp_path / ".env").write_text("GROQ_API_KEY=cle-fictive\n")
    for var in ("GROQ_API_KEY", "PHARMAVIGIL_MODELE"):
        monkeypatch.delenv(var, raising=False)
    constructeur = Mock(return_value=Mock())
    monkeypatch.setattr(openai, "OpenAI", constructeur)
    instance = agent.llm.LLMCompatibleOpenAI("groq")
    assert constructeur.call_args.kwargs["base_url"] == "https://api.groq.com/openai/v1"
    assert constructeur.call_args.kwargs["max_retries"] == 6
    assert instance.modele == "openai/gpt-oss-120b"


def test_reponse_tronquee(llm):
    from agent.llm import MARQUE_TRONQUEE
    reponse(llm, "début", fin="length")
    with pytest.raises(ErreurLLM, match=MARQUE_TRONQUEE):
        llm.rediger("systeme", "question")


def test_budget_de_sortie(llm, monkeypatch):
    from agent.llm import BUDGET_SORTIE_MIN, CARACTERES_PAR_TOKEN
    monkeypatch.delenv("PHARMAVIGIL_LIMITE_REQUETE", raising=False)
    reponse(llm, "texte")
    llm.rediger("systeme", "question")                                     # petite entrée : la limite moins l'entrée
    assert llm.client.chat.completions.create.call_args.kwargs["max_completion_tokens"] == 8000 - 6   # 15 car.
    long = "x" * int(6000 * CARACTERES_PAR_TOKEN)                          # ~6 000 tokens d'entrée
    llm.rediger("", long)
    assert llm.client.chat.completions.create.call_args.kwargs["max_completion_tokens"] == 2000
    llm.rediger("", long * 2)                                              # au-delà de la limite : minimum
    assert llm.client.chat.completions.create.call_args.kwargs["max_completion_tokens"] == BUDGET_SORTIE_MIN
    assert llm.budget_sortie(500, long) == 500                             # jamais plus que demandé
    monkeypatch.setenv("PHARMAVIGIL_LIMITE_REQUETE", "0")                  # limite désactivée
    assert llm.budget_sortie(8000, long * 2) == 8000
