"""router : classe la question et reconnaît les molécules citées."""
from typing import Literal

from pydantic import BaseModel, Field

from agent import prompts
from agent.llm import LLM
from agent.state import EtatAgent
from ingestion.dci_cibles import NOMS_FR, cibles_de
from ingestion.schema import normaliser_nom
from rag.marques import marques_citees

Rubrique = Literal["indications", "posologie", "contre_indications", "mises_en_garde", "interactions",
                   "grossesse_allaitement", "conduite", "effets_indesirables", "surdosage", "composition",
                   "conservation", "autre"]


class Routage(BaseModel):
    type_question: Literal["info_generale", "interaction", "effets_indesirables", "hors_sujet"]
    demande_personnalisee: bool = Field(description="dosage adapté à la personne ou demande de diagnostic")
    dci: list[str] = Field(description="DCI française de chaque médicament cité, en minuscules")
    rubrique: Rubrique = Field(default="autre", description="rubrique de la notice qui contient la réponse")


def molecules_reconnues(question: str, dci: list[str], marques: dict[str, list[str]] | None = None) -> list[str]:
    """Molécules du corpus citées dans la question ou dans les DCI proposées par le LLM.

    La reconnaissance est déterministe pour une DCI (cibles_de, par mot entier) et pour un nom commercial du corpus
    (rag/marques.py). Le LLM sert aux autres noms commerciaux ; une DCI hors corpus est simplement ignorée. Quand
    des marques sont reconnues, ses propositions ne comptent que s'il a vu plus de médicaments que nous.
    """
    trouvees: list[str] = []

    def ajouter(molecules: list[str]) -> None:
        trouvees.extend(m for m in molecules if m not in trouvees)

    citees = marques_citees(question, marques or {})
    ajouter(cibles_de(normaliser_nom(question)))
    for molecules in citees.values():
        ajouter(molecules)
    if not citees or len(dci) > len(trouvees):
        for nom in dci:
            ajouter(cibles_de(normaliser_nom(nom)))
    return trouvees


def message_router(question: str, marques: dict[str, list[str]] | None) -> str:
    """Question, avec la substance des noms commerciaux connus : le LLM n'a pas à la deviner."""
    citees = marques_citees(question, marques or {})
    if not citees:
        return question
    noms = " ; ".join(f"{m.capitalize()} = {' + '.join(NOMS_FR.get(x, x.lower()) for x in molecules)}"
                      for m, molecules in citees.items())
    return f"{question}\n\n(Noms commerciaux, d'après les notices : {noms})"


def router(etat: EtatAgent, llm: LLM, marques: dict[str, list[str]] | None = None) -> EtatAgent:
    question = etat["question"]
    routage = llm.structurer(prompts.ROUTER, message_router(question, marques), Routage)
    return {
        "type_question": routage.type_question,
        "demande_personnalisee": routage.demande_personnalisee,
        "molecules": molecules_reconnues(question, routage.dci, marques),
        "rubrique": routage.rubrique,
    }
