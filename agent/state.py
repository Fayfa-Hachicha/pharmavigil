"""État partagé par les nœuds du graphe. Chaque nœud lit l'état et renvoie les champs qu'il modifie."""
from typing import Literal, TypedDict

from rag.types import Passage

TypeQuestion = Literal["info_generale", "interaction", "effets_indesirables", "hors_sujet"]

# Pourquoi l'agent s'abstient (le message affiché dépend de la raison, voir nodes/abstain.py)
RaisonAbstention = Literal["hors_sujet", "personnalise", "aucun_passage", "preuves_insuffisantes",
                           "citations_invalides", "erreur_llm"]


class EtatAgent(TypedDict, total=False):
    # entrée
    question: str

    # router
    type_question: TypeQuestion
    demande_personnalisee: bool        # posologie personnalisée, diagnostic : refusé
    molecules: list[str]               # molécules cibles reconnues (ex. ["IBUPROFENE", "WARFARINE"])
    rubrique: str                      # rubrique visée (posologie, contre_indications…), voir nodes/retrieve.py

    # retrieve
    passages: list[Passage]            # candidats, triés par score

    # grade_evidence
    passages_retenus: list[Passage]    # passages jugés pertinents ; la citation [n] renvoie à passages_retenus[n-1]

    # generate / verify_citations
    reponse: str
    tentatives: int                    # nombre de générations déjà faites
    retour_verification: str | None    # problèmes trouvés, transmis à la génération suivante

    # sortie
    abstention: RaisonAbstention | None
    erreur: str | None                 # détail d'une erreur du LLM (abstention « erreur_llm »), pour le débogage
    sources: list[dict]                # sources citées, pour le panneau de l'interface (Passage.source_ui)
