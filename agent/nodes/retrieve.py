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
from rag.types import Filtres, Passage, Retriever

K_PAR_RECHERCHE = 15   # large : laisse de la place au tri « substance seule » et à la déduplication des génériques
K_TOTAL = 8

# rubrique -> {doc_type: numéros de rubrique (section_num)}
SECTIONS: dict[str, dict[str, list[str]]] = {
    "indications": {"rcp": ["4.1"], "notice": ["1"]},
    "posologie": {"rcp": ["4.2"], "notice": ["3"]},
    "contre_indications": {"rcp": ["4.3"], "notice": ["2"]},
    "mises_en_garde": {"rcp": ["4.4"], "notice": ["2"]},
    "interactions": {"rcp": ["4.5"], "notice": ["2"]},
    "grossesse_allaitement": {"rcp": ["4.6"], "notice": ["2"]},
    "conduite": {"rcp": ["4.7"], "notice": ["2"]},
    "effets_indesirables": {"rcp": ["4.8"], "notice": ["4"]},
    "surdosage": {"rcp": ["4.9"], "notice": ["3"]},
    "composition": {"rcp": ["2", "6.1"], "notice": ["6"]},
    "conservation": {"rcp": ["6.3", "6.4"], "notice": ["5"]},
}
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
    """Liste des (requête, filtres) à lancer pour cette question."""
    rubrique = rubrique_visee(etat)
    par_document = SECTIONS[rubrique].items() if rubrique else [(None, None)]
    liste = []
    for molecule in etat.get("molecules") or [None]:
        for doc_type, sections in par_document:
            filtres: Filtres = {}
            if molecule:
                filtres["molecules"] = molecule
            if doc_type:
                filtres["doc_type"] = doc_type
                filtres["section_num"] = sections
            liste.append((requete_pour(etat, molecule), filtres))
    return liste


def est_association(p: Passage) -> bool:
    """Spécialité à plusieurs substances actives (la DCI les sépare par « / »)."""
    return "/" in (p.meta.get("dci") or "")


def substance_seule_d_abord(passages: list[Passage]) -> list[Passage]:
    return sorted(passages, key=est_association)   # tri stable : l'ordre du retriever est gardé dans chaque groupe


def fusionner(listes: list[list[Passage]], k: int = K_TOTAL) -> list[Passage]:
    """Alterne les listes (1er de chaque, puis 2e…) pour que chacune soit représentée, sans doublon."""
    vus_id, vus_texte, resultat = set(), set(), []
    for rang in range(max((len(liste) for liste in listes), default=0)):
        for liste in listes:
            if rang >= len(liste):
                continue
            p = liste[rang]
            empreinte = p.meta.get("text_hash")
            if p.chunk_id in vus_id or (empreinte and empreinte in vus_texte):
                continue
            vus_id.add(p.chunk_id)
            if empreinte:
                vus_texte.add(empreinte)
            resultat.append(p)
    return resultat[:k]


def retrieve(etat: EtatAgent, retriever: Retriever) -> EtatAgent:
    listes = [retriever.rechercher(requete, filtres, k=K_PAR_RECHERCHE) for requete, filtres in recherches(etat)]
    if etat.get("type_question") != "interaction":
        listes = [substance_seule_d_abord(liste) for liste in listes]
    return {"passages": fusionner(listes)}
