"""Accès au LLM, par une API compatible OpenAI (Chat Completions).

Les nœuds ne dépendent que du protocole `LLM` (deux méthodes) : dans les tests on passe un faux LLM, et
changer de fournisseur ne touche pas au graphe.

Fournisseurs prévus (choisi par PHARMAVIGIL_FOURNISSEUR, « groq » par défaut) :

| fournisseur | clé (.env)    | API                     | modèle par défaut |
|-------------|---------------|-------------------------|-------------------|
| groq        | GROQ_API_KEY  | https://api.groq.com/openai/v1 | openai/gpt-oss-120b |
| meta        | MODEL_API_KEY | https://api.meta.ai/v1  | muse-spark-1.3    |
| xai         | XAI_API_KEY   | https://api.x.ai/v1     | grok-4.7          |

Groq a une offre gratuite mais limitée (pour gpt-oss-120b : 8 000 tokens/minute, 200 000/jour et 100
requêtes/jour), d'où des relances automatiques après une erreur 429 (max_retries). Une requête qui dépasse à
elle seule la limite par minute est refusée (HTTP 413), sans relance possible : voir MAX_CARACTERES dans
nodes/grade_evidence.py.

`effort` (low, medium, high) règle la longueur du raisonnement des modèles gpt-oss ; sans valeur, le réglage
du fournisseur s'applique (medium). L'agent utilise EFFORT_AGENT.

PHARMAVIGIL_MODELE remplace le modèle par défaut (ex. « muse-ember-1.0 », moins cher). Les clés sont lues
dans le .env à la racine du projet, jamais commité.

Le chat utilise `creer_llm_chat` : quand le quota du modèle principal est épuisé, un modèle de secours du même
fournisseur, qui a son propre quota, prend le relais (PHARMAVIGIL_MODELE_SECOURS, « aucun » pour le désactiver). Les
benchmarks gardent un seul modèle, pour que leurs mesures restent comparables.
"""
import copy
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)
ENV_PATH = Path(__file__).resolve().parents[1] / ".env"

EFFORT_AGENT = "low"
journal = logging.getLogger("pharmavigil.agent")


class ErreurLLM(RuntimeError):
    """Le LLM n'a pas pu répondre (refus, réponse tronquée, erreur d'API) : l'agent s'abstient.

    `attente` : secondes avant un nouvel essai quand le modèle est saturé (quota, panne du service), sinon None."""

    def __init__(self, message: str, attente: float | None = None):
        super().__init__(message)
        self.attente = attente


class LLM(Protocol):
    def structurer(self, systeme: str, message: str, schema: type[T]) -> T:
        """Réponse validée par un schéma Pydantic (routage, évaluation des passages, vérification)."""
        ...

    def rediger(self, systeme: str, message: str) -> str:
        """Réponse en texte libre (génération de la réponse citée)."""
        ...


@dataclass(frozen=True)
class Fournisseur:
    nom: str
    variable_cle: str
    base_url: str
    modele_par_defaut: str
    parametre_max: str = "max_completion_tokens"   # max_tokens est un alias déprécié chez Meta
    max_retries: int = 2                           # relances du client openai (429, 5xx), avec attente
    modele_secours: str | None = None              # chat seulement : quota distinct de celui du modèle principal


FOURNISSEURS = {
    "meta": Fournisseur("Meta Model API", "MODEL_API_KEY", "https://api.meta.ai/v1", "muse-spark-1.3"),
    "groq": Fournisseur("Groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1", "openai/gpt-oss-120b",
                        max_retries=6, modele_secours="openai/gpt-oss-20b"),
    "xai": Fournisseur("Grok (xAI)", "XAI_API_KEY", "https://api.x.ai/v1", "grok-4.7", parametre_max="max_tokens"),
}


def schema_strict(schema: type[BaseModel]) -> dict:
    """Schéma JSON du modèle Pydantic, adapté au mode strict : chaque objet a additionalProperties: false
    et liste toutes ses propriétés dans required."""
    resultat = copy.deepcopy(schema.model_json_schema())

    def adapter(noeud):
        if isinstance(noeud, dict):
            if noeud.get("type") == "object" and "properties" in noeud:
                noeud["additionalProperties"] = False
                noeud["required"] = list(noeud["properties"])
            for valeur in noeud.values():
                adapter(valeur)
        elif isinstance(noeud, list):
            for valeur in noeud:
                adapter(valeur)

    adapter(resultat)
    return resultat


ATTENTE_PAR_DEFAUT = 60.0


def _attente(erreur: Exception) -> float | None:
    """Délai annoncé par le fournisseur (en-tête retry-after) après un 429 ou une panne (5xx)."""
    statut = getattr(erreur, "status_code", None)
    if statut != 429 and not (statut and statut >= 500):
        return None
    try:
        return float(erreur.response.headers["retry-after"])
    except (KeyError, ValueError):
        return ATTENTE_PAR_DEFAUT


class LLMCompatibleOpenAI:
    effort: str | None = None

    def __init__(self, fournisseur: str | None = None, modele: str | None = None, effort: str | None = None,
                 relances: int | None = None):
        import openai
        from dotenv import dotenv_values

        # Les valeurs non vides du .env du projet passent avant les variables du terminal (un ancien export ne
        # doit pas masquer la clé) ; une ligne vide « GROQ_API_KEY= » ne masque pas une clé exportée.
        for nom, valeur in dotenv_values(ENV_PATH).items():
            if valeur and valeur.strip():
                os.environ[nom] = valeur.strip()
        cle_fournisseur = (fournisseur or os.environ.get("PHARMAVIGIL_FOURNISSEUR") or "groq").strip().lower()
        if cle_fournisseur not in FOURNISSEURS:
            raise ErreurLLM(f"Fournisseur inconnu « {cle_fournisseur} » (choix : {', '.join(FOURNISSEURS)}).")
        self.fournisseur = FOURNISSEURS[cle_fournisseur]
        cle = os.environ.get(self.fournisseur.variable_cle, "").strip()
        if not cle:
            raise ErreurLLM(f"Ajoutez {self.fournisseur.variable_cle} dans le fichier .env à la racine du projet.")
        self._openai = openai
        self.client = openai.OpenAI(api_key=cle, base_url=self.fournisseur.base_url, timeout=120.0,
                                    max_retries=self.fournisseur.max_retries if relances is None else relances)
        self.modele = modele or os.environ.get("PHARMAVIGIL_MODELE") or self.fournisseur.modele_par_defaut
        self.effort = effort

    def _creer(self, **requete):
        """Groq répond parfois 400 « json_validate_failed » : le modèle a écrit un JSON non conforme au schéma.
        L'erreur vient du tirage, pas de la requête : un second essai suffit en général."""
        try:
            return self.client.chat.completions.create(**requete)
        except self._openai.BadRequestError as e:
            if e.code != "json_validate_failed":
                raise
            return self.client.chat.completions.create(**requete)

    def _demander(self, systeme: str, message: str, max_sortie: int, **options) -> str:
        nom = self.fournisseur.nom
        if self.effort and "gpt-oss" in self.modele:       # paramètre refusé par les autres modèles
            options["reasoning_effort"] = self.effort
        try:
            reponse = self._creer(
                model=self.modele,
                messages=[{"role": "system", "content": systeme}, {"role": "user", "content": message}],
                **{self.fournisseur.parametre_max: max_sortie},
                **options,
            )
        except self._openai.APIError as e:
            # Ne pas exposer le contenu de la requête ni la clé dans le message d'erreur.
            statut = getattr(e, "status_code", None)
            raise ErreurLLM(f"{nom} : requête rejetée ou service indisponible"
                            + (f" (HTTP {statut})" if statut else "") + ".", attente=_attente(e)) from e
        if not reponse.choices:
            raise ErreurLLM(f"{nom} : réponse absente.")
        choix = reponse.choices[0]
        if choix.finish_reason != "stop" or getattr(choix.message, "refusal", None):
            raise ErreurLLM(f"{nom} : réponse refusée ou incomplète (finish_reason={choix.finish_reason}).")
        texte = choix.message.content
        if not texte or not texte.strip():
            raise ErreurLLM(f"{nom} : réponse vide.")
        return texte.strip()

    def structurer(self, systeme: str, message: str, schema: type[T]) -> T:
        texte = self._demander(
            systeme, message, 4000,
            response_format={"type": "json_schema", "json_schema": {
                "name": schema.__name__, "strict": True, "schema": schema_strict(schema),
            }},
        )
        try:
            return schema.model_validate_json(texte)
        except ValidationError as e:
            raise ErreurLLM(f"{self.fournisseur.nom} : sortie structurée invalide.") from e

    def rediger(self, systeme: str, message: str) -> str:
        return self._demander(systeme, message, 8000)


class LLMAvecSecours:
    """Passe au modèle de secours quand le principal est saturé, puis revient au principal après le délai annoncé.
    Les autres erreurs (clé refusée, réponse inutilisable) ne changent pas de modèle."""

    def __init__(self, principal: LLM, secours: LLM, horloge=time.monotonic):
        self.principal, self.secours, self._horloge = principal, secours, horloge
        self._reprise = 0.0

    def _appeler(self, methode: str, *args):
        if self._horloge() >= self._reprise:
            try:
                return getattr(self.principal, methode)(*args)
            except ErreurLLM as e:
                if e.attente is None:
                    raise
                self._reprise = self._horloge() + e.attente
                journal.warning("modèle principal saturé, modèle de secours pendant %.0f s", e.attente)
        return getattr(self.secours, methode)(*args)

    def structurer(self, systeme: str, message: str, schema: type[T]) -> T:
        return self._appeler("structurer", systeme, message, schema)

    def rediger(self, systeme: str, message: str) -> str:
        return self._appeler("rediger", systeme, message)


def creer_llm_chat() -> LLM:
    """LLM du chat : modèle principal sans relance, pour passer tout de suite au secours s'il est saturé."""
    principal = LLMCompatibleOpenAI(effort=EFFORT_AGENT, relances=0)      # lit aussi le .env
    nom = os.environ.get("PHARMAVIGIL_MODELE_SECOURS") or principal.fournisseur.modele_secours
    if not nom or nom.strip().lower() == "aucun" or nom == principal.modele:
        return LLMCompatibleOpenAI(effort=EFFORT_AGENT)
    return LLMAvecSecours(principal, LLMCompatibleOpenAI(modele=nom, effort=EFFORT_AGENT))


class GrokLLM(LLMCompatibleOpenAI):
    """Raccourci pour Grok (xAI)."""

    def __init__(self, modele: str | None = None):
        super().__init__("xai", modele)


class GroqLLM(LLMCompatibleOpenAI):
    """Raccourci pour Groq."""

    def __init__(self, modele: str | None = None):
        super().__init__("groq", modele)
