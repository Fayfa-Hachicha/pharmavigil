"""Accès au LLM, par une API compatible OpenAI (Chat Completions).

Les nœuds ne dépendent que du protocole `LLM` (deux méthodes) : dans les tests on passe un faux LLM, et
changer de fournisseur ne touche pas au graphe.

Fournisseurs prévus (choisi par PHARMAVIGIL_FOURNISSEUR, « groq » par défaut) :

| fournisseur | clé (.env)    | API                     | modèle par défaut |
|-------------|---------------|-------------------------|-------------------|
| groq        | GROQ_API_KEY  | https://api.groq.com/openai/v1 | openai/gpt-oss-120b |
| meta        | MODEL_API_KEY | https://api.meta.ai/v1  | muse-spark-1.3    |
| groq        | GROQ_API_KEY  | https://api.groq.com/openai/v1 | openai/gpt-oss-120b |
| xai         | XAI_API_KEY   | https://api.x.ai/v1     | grok-4.7          |

Groq a une offre gratuite mais limitée (pour gpt-oss-120b : 8 000 tokens par minute, 100 requêtes par jour,
d'après les en-têtes x-ratelimit du 15/12/2026) ; d'où des relances automatiques après une erreur 429
(max_retries).

Budget de sortie : une requête dont l'entrée plus le budget de sortie demandé dépasse la limite par minute peut
être refusée (HTTP 413). Quand le fournisseur a une limite (`limite_requete`, ou PHARMAVIGIL_LIMITE_REQUETE ;
« 0 » la désactive), le budget de sortie devient limite - entrée estimée (CARACTERES_PAR_TOKEN), sans
descendre sous BUDGET_SORTIE_MIN ni dépasser le budget demandé. Une réponse coupée par ce budget lève
ErreurLLM avec MARQUE_TRONQUEE dans le message.

PHARMAVIGIL_MODELE remplace le modèle par défaut (ex. « muse-ember-1.0 », moins cher). Les clés sont lues
dans le .env à la racine du projet, jamais commité.
"""
import copy
import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)
ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
BUDGET_SORTIE_MIN = 1000
# Mesuré sur l'essai du 15/12/2026 (prompt de génération, 8 passages) : ~2,97 caractères par token d'entrée
# facturé par Groq ; 2,8 laisse une marge.
CARACTERES_PAR_TOKEN = 2.8
MARQUE_TRONQUEE = "réponse tronquée"


class ErreurLLM(RuntimeError):
    """Le LLM n'a pas pu répondre (refus, réponse tronquée, erreur d'API) : l'agent s'abstient."""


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
    limite_requete: int | None = None              # tokens par minute : entrée + budget de sortie au plus


FOURNISSEURS = {
    "meta": Fournisseur("Meta Model API", "MODEL_API_KEY", "https://api.meta.ai/v1", "muse-spark-1.3"),
    "groq": Fournisseur("Groq", "GROQ_API_KEY", "https://api.groq.com/openai/v1", "openai/gpt-oss-120b",
                        max_retries=6, limite_requete=8000),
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


class LLMCompatibleOpenAI:
    def __init__(self, fournisseur: str | None = None, modele: str | None = None):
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
                                    max_retries=self.fournisseur.max_retries)
        self.modele = modele or os.environ.get("PHARMAVIGIL_MODELE") or self.fournisseur.modele_par_defaut

    def limite_requete(self) -> int | None:
        valeur = os.environ.get("PHARMAVIGIL_LIMITE_REQUETE", "").strip()
        if valeur:
            return int(valeur) or None
        return self.fournisseur.limite_requete

    def budget_sortie(self, demande: int, *textes: str) -> int:
        """Budget de sortie qui tient dans la limite par requête, au moins BUDGET_SORTIE_MIN."""
        limite = self.limite_requete()
        if not limite:
            return demande
        entree = math.ceil(sum(len(t) for t in textes) / CARACTERES_PAR_TOKEN)
        return min(demande, max(BUDGET_SORTIE_MIN, limite - entree))

    def _demander(self, systeme: str, message: str, max_sortie: int, **options) -> str:
        nom = self.fournisseur.nom
        format_reponse = options.get("response_format")
        max_sortie = self.budget_sortie(max_sortie, systeme, message,
                                        json.dumps(format_reponse, ensure_ascii=False) if format_reponse else "")
        try:
            reponse = self.client.chat.completions.create(
                model=self.modele,
                messages=[{"role": "system", "content": systeme}, {"role": "user", "content": message}],
                **{self.fournisseur.parametre_max: max_sortie},
                **options,
            )
        except self._openai.APIError as e:
            # Ne pas exposer le contenu de la requête ni la clé dans le message d'erreur.
            statut = getattr(e, "status_code", None)
            raise ErreurLLM(f"{nom} : requête rejetée ou service indisponible"
                            + (f" (HTTP {statut})" if statut else "") + ".") from e
        if not reponse.choices:
            raise ErreurLLM(f"{nom} : réponse absente.")
        choix = reponse.choices[0]
        if choix.finish_reason == "length":
            raise ErreurLLM(f"{nom} : {MARQUE_TRONQUEE} (budget de sortie de {max_sortie} tokens atteint).")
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


class GrokLLM(LLMCompatibleOpenAI):
    """Raccourci pour Grok (xAI)."""

    def __init__(self, modele: str | None = None):
        super().__init__("xai", modele)


class GroqLLM(LLMCompatibleOpenAI):
    """Raccourci pour Groq."""

    def __init__(self, modele: str | None = None):
        super().__init__("groq", modele)
