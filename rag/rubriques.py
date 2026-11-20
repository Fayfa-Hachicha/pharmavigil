"""Rubriques des notices et RCP, et recherche ciblée sur une rubrique.

Partagé par l'agent (nœud retrieve) et l'outil MCP search_leaflets, pour que les deux cherchent pareil.

RCP et notice n'ont pas la même numérotation : une rubrique correspond à des numéros différents selon le
type de document (posologie = RCP 4.2, notice 3). On lance donc une recherche par type de document, puis
on fusionne les listes.
"""
from rag.types import Filtres, Passage, Retriever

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
RUBRIQUES = tuple(SECTIONS)


def filtres_par_document(rubrique: str | None, doc_type: str | None = None) -> list[Filtres]:
    """Un jeu de filtres par type de document pour cette rubrique ; [{}] sans rubrique."""
    if rubrique is None:
        return [{"doc_type": doc_type}] if doc_type else [{}]
    return [{"doc_type": dt, "section_num": sections} for dt, sections in SECTIONS[rubrique].items()
            if doc_type in (None, dt)]


def est_association(p: Passage) -> bool:
    """Spécialité à plusieurs substances actives (la DCI les sépare par « / »)."""
    return "/" in (p.meta.get("dci") or "")


def substance_seule_d_abord(passages: list[Passage]) -> list[Passage]:
    return sorted(passages, key=est_association)   # tri stable : l'ordre du retriever est gardé dans chaque groupe


def fusionner(listes: list[list[Passage]], k: int) -> list[Passage]:
    """Alterne les listes (1er de chaque, puis 2e…) pour que chacune soit représentée, sans doublon :
    ni même chunk_id, ni même text_hash (rubriques mot pour mot identiques entre génériques)."""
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


def rechercher_par_rubrique(retriever: Retriever, requete: str, filtres: Filtres, rubrique: str | None,
                            k: int, doc_type: str | None = None, k_candidats: int = 15,
                            substance_seule: bool = True) -> list[Passage]:
    """Recherche avec les filtres donnés, restreinte à une rubrique (une recherche par type de document)."""
    listes = [retriever.rechercher(requete, {**filtres, **f}, k=max(k, k_candidats))
              for f in filtres_par_document(rubrique, doc_type)]
    if substance_seule:
        listes = [substance_seule_d_abord(liste) for liste in listes]
    return fusionner(listes, k)
