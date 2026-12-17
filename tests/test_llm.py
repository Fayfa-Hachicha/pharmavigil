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


def test_effort_de_raisonnement(llm):
    reponse(llm, "texte")
    llm.effort = "low"
    llm.rediger("systeme", "question")                # « modele-test » : le paramètre n'est pas envoyé
    assert "reasoning_effort" not in llm.client.chat.completions.create.call_args.kwargs
    llm.modele = "openai/gpt-oss-120b"
    llm.rediger("systeme", "question")
    assert llm.client.chat.completions.create.call_args.kwargs["reasoning_effort"] == "low"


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


@pytest.mark.parametrize("code, appels", [("json_validate_failed", 2), ("invalid_request", 1)])
def test_json_refuse_par_groq_relance_une_fois(llm, code, appels):
    import httpx
    import openai

    requete = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    erreur = openai.BadRequestError("refus", response=httpx.Response(400, request=requete), body={"code": code})
    reponse(llm, '{"valide": true}')
    bonne = llm.client.chat.completions.create.return_value
    llm.client.chat.completions.create.side_effect = [erreur, bonne]
    if appels == 2:
        assert llm.structurer("systeme", "question", Resultat).valide is True
    else:
        with pytest.raises(ErreurLLM, match="400"):
            llm.structurer("systeme", "question", Resultat)
    assert llm.client.chat.completions.create.call_count == appels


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


def erreur_http(statut, entetes=None):
    import httpx
    import openai

    requete = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    classe = {401: openai.AuthenticationError, 429: openai.RateLimitError, 503: openai.InternalServerError}[statut]
    return classe("refus", response=httpx.Response(statut, request=requete, headers=entetes), body=None)


@pytest.mark.parametrize("statut, entetes, attente", [
    (429, {"retry-after": "312"}, 312.0), (429, None, 60.0), (503, None, 60.0), (401, None, None),
])
def test_attente_apres_saturation(llm, statut, entetes, attente):
    llm.client.chat.completions.create.side_effect = erreur_http(statut, entetes)
    with pytest.raises(ErreurLLM) as e:
        llm.rediger("systeme", "question")
    assert e.value.attente == attente


def test_secours_pendant_l_attente_puis_retour():
    from agent.llm import LLMAvecSecours

    heure = [0.0]
    principal, secours = Mock(), Mock()
    principal.rediger.side_effect = [ErreurLLM("quota", attente=100), "principal"]
    secours.rediger.return_value = "secours"
    llm = LLMAvecSecours(principal, secours, horloge=lambda: heure[0])
    assert llm.rediger("s", "q") == "secours"
    heure[0] = 99
    assert llm.rediger("s", "q") == "secours"
    assert principal.rediger.call_count == 1           # pas d'appel inutile pendant l'attente
    heure[0] = 100
    assert llm.rediger("s", "q") == "principal"


def test_pas_de_secours_pour_une_autre_erreur():
    from agent.llm import LLMAvecSecours

    principal, secours = Mock(), Mock()
    principal.structurer.side_effect = ErreurLLM("sortie invalide")
    with pytest.raises(ErreurLLM, match="invalide"):
        LLMAvecSecours(principal, secours).structurer("s", "q", Resultat)
    secours.structurer.assert_not_called()


@pytest.mark.parametrize("reglage, secours", [
    (None, "openai/gpt-oss-20b"), ("autre-modele", "autre-modele"), ("aucun", None), ("openai/gpt-oss-120b", None),
])
def test_modele_de_secours_du_chat(monkeypatch, tmp_path, reglage, secours):
    import openai

    import agent.llm

    monkeypatch.setattr(agent.llm, "ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(openai, "OpenAI", Mock())
    monkeypatch.setenv("GROQ_API_KEY", "cle-fictive")
    for var in ("PHARMAVIGIL_FOURNISSEUR", "PHARMAVIGIL_MODELE", "PHARMAVIGIL_MODELE_SECOURS"):
        monkeypatch.delenv(var, raising=False)
    if reglage:
        monkeypatch.setenv("PHARMAVIGIL_MODELE_SECOURS", reglage)
    llm = agent.llm.creer_llm_chat()
    if secours:
        assert (llm.principal.modele, llm.secours.modele) == ("openai/gpt-oss-120b", secours)
    else:
        assert llm.modele == "openai/gpt-oss-120b"
