"""router : classe la question et reconnaît les molécules citées."""
from typing import Literal

from pydantic import BaseModel, Field

from agent import prompts
from agent.llm import LLM
from agent.state import EtatAgent
from ingestion.dci_cibles import cibles_de
from ingestion.schema import normaliser_nom

Rubrique = Literal["indications", "posologie", "contre_indications", "mises_en_garde", "interactions",
                   "grossesse_allaitement", "conduite", "effets_indesirables", "surdosage", "composition",
                   "conservation", "autre"]


class Routage(BaseModel):
    type_question: Literal["info_generale", "interaction", "effets_indesirables", "hors_sujet"]
    demande_personnalisee: bool = Field(description="dosage adapté à la personne ou demande de diagnostic")
    dci: list[str] = Field(description="DCI française de chaque médicament cité, en minuscules")
    rubrique: Rubrique = Field(default="autre", description="rubrique de la notice qui contient la réponse")


def molecules_reconnues(question: str, dci: list[str]) -> list[str]:
    """Molécules du corpus citées dans la question ou dans les DCI proposées par le LLM.

    La reconnaissance finale est déterministe (cibles_de, par mot entier) : le LLM sert seulement à passer
    d'un nom commercial à sa DCI, et une DCI hors corpus est simplement ignorée.
    """
    trouvees: list[str] = []
    for texte in [question, *dci]:
        for m in cibles_de(normaliser_nom(texte)):
            if m not in trouvees:
                trouvees.append(m)
    return trouvees


def router(etat: EtatAgent, llm: LLM) -> EtatAgent:
    question = etat["question"]
    routage = llm.structurer(prompts.ROUTER, question, Routage)
    return {
        "type_question": routage.type_question,
        "demande_personnalisee": routage.demande_personnalisee,
        "molecules": molecules_reconnues(question, routage.dci),
        "rubrique": routage.rubrique,
    }
