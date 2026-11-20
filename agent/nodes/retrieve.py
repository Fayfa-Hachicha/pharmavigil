"""retrieve : interroge le retriever avec des filtres de métadonnées adaptés au type de question.

Une recherche par molécule reconnue (filtre `molecules`), pour qu'une question sur deux médicaments
ramène des passages des deux. Les résultats sont fusionnés, puis dédupliqués : par chunk_id, et par
text_hash (les génériques ont souvent des rubriques mot pour mot identiques ; on garde le mieux classé).

Rubriques (section_num, voir docs/index.md) :
- effets indésirables : 4.8 dans un RCP, 4 dans une notice ;
- interactions : 4.5 dans un RCP, 2 dans une notice (« Autres médicaments et … »).
"""
from agent.state import EtatAgent
from ingestion.dci_cibles import NOMS_FR
from rag.types import Filtres, Passage, Retriever

K_PAR_RECHERCHE = 6
K_TOTAL = 8

SECTIONS = {
    "effets_indesirables": ["4.8", "4"],
    "interaction": ["4.5", "2"],
}


def recherches(etat: EtatAgent) -> list[tuple[str, Filtres]]:
    """Liste des (requête, filtres) à lancer pour cette question."""
    question = etat["question"]
    molecules = etat.get("molecules") or []
    sections = SECTIONS.get(etat.get("type_question", ""))

    if not molecules:
        return [(question, {"section_num": sections} if sections else {})]

    liste = []
    for m in molecules:
        filtres: Filtres = {"molecules": m}
        if sections:
            filtres["section_num"] = sections
        requete = question
        if etat.get("type_question") == "interaction":
            # la requête nomme les autres molécules : l'entrée « + AINS » ou « + WARFARINE » doit remonter
            autres = [NOMS_FR.get(x, x.lower()) for x in molecules if x != m]
            requete = f"{question} (interaction {NOMS_FR.get(m, m.lower())} avec {', '.join(autres)})" if autres \
                else question
        liste.append((requete, filtres))
    return liste


def fusionner(listes: list[list[Passage]], k: int = K_TOTAL) -> list[Passage]:
    """Alterne les listes (1er de chaque, puis 2e…) pour que chaque molécule soit représentée, sans doublon."""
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
    return {"passages": fusionner(listes)}
