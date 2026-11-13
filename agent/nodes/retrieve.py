"""retrieve : interroge le retriever avec des filtres de métadonnées adaptés à la question.

1. Rubrique visée (donnée par le router, ou déduite du type de question) : RCP et notice n'ont pas la même
   numérotation, donc une recherche par type de document, avec ses propres numéros de rubrique :

   | rubrique             | RCP (section_num) | notice                                  |
   |----------------------|-------------------|-----------------------------------------|
   | posologie            | 4.2               | 3 « Comment prendre … »                 |
   | contre-indications   | 4.3               | 2 « Avant de prendre … »                |
   | effets indésirables  | 4.8               | 4 « Quels sont les effets indésirables »|
   | …                    | …                 | …                                       |

   Sans rubrique précise (« autre »), une seule recherche, sans filtre de rubrique.
2. Une recherche par molécule reconnue (filtre `molecules`), pour qu'une question sur deux médicaments
   ramène des passages des deux.
3. Hors interactions, les spécialités à une seule substance passent devant les associations (« posologie
   du paracétamol » : Doliprane avant Actron = aspirine + paracétamol + caféine) ; l'association reste
   dans les résultats si la place le permet.
4. Fusion alternée des listes, puis déduplication par chunk_id et par text_hash (les génériques ont souvent
   des rubriques mot pour mot identiques ; on garde le mieux classé).
"""
from agent.state import EtatAgent
from ingestion.dci_cibles import NOMS_FR
from rag.rubriques import SECTIONS, filtres_par_document, fusionner, substance_seule_d_abord
from rag.types import Filtres, Retriever

K_PAR_RECHERCHE = 15   # large : laisse de la place au tri « substance seule » et à la déduplication des génériques
K_TOTAL = 8

RUBRIQUE_PAR_TYPE = {"effets_indesirables": "effets_indesirables", "interaction": "interactions"}


def rubrique_visee(etat: EtatAgent) -> str | None:
    """Le type de question l'emporte (une question d'interaction cherche toujours en 4.5)."""
    rubrique = RUBRIQUE_PAR_TYPE.get(etat.get("type_question", "")) or etat.get("rubrique")
    return rubrique if rubrique in SECTIONS else None


def requete_pour(etat: EtatAgent, molecule: str | None) -> str:
    question, molecules = etat["question"], etat.get("molecules") or []
    if etat.get("type_question") == "interaction" and molecule:
        # la requête nomme les autres molécules : l'entrée « + AINS » ou « + WARFARINE » doit remonter
        autres = [NOMS_FR.get(x, x.lower()) for x in molecules if x != molecule]
        if autres:
            return f"{question} (interaction {NOMS_FR.get(molecule, molecule.lower())} avec {', '.join(autres)})"
    return question


def recherches(etat: EtatAgent) -> list[tuple[str, Filtres]]:
    """Liste des (requête, filtres) à lancer pour cette question : une par molécule et par type de document."""
    par_document = filtres_par_document(rubrique_visee(etat))
    liste = []
    for molecule in etat.get("molecules") or [None]:
        for f in par_document:
            filtres: Filtres = {"molecules": molecule} if molecule else {}
            liste.append((requete_pour(etat, molecule), {**filtres, **f}))
    return liste


def retrieve(etat: EtatAgent, retriever: Retriever) -> EtatAgent:
    listes = [retriever.rechercher(requete, filtres, k=K_PAR_RECHERCHE) for requete, filtres in recherches(etat)]
    if etat.get("type_question") != "interaction":
        listes = [substance_seule_d_abord(liste) for liste in listes]
    return {"passages": fusionner(listes, K_TOTAL)}
