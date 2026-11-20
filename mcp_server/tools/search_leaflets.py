"""Outil MCP search_leaflets : recherche de passages dans les notices et RCP, avec filtres de métadonnées.

Entrée : query + filtres optionnels (drug, section, source, lang, doc_type) + k.
Sortie : les passages trouvés, chacun avec son texte exact, son score et toutes les métadonnées utiles à une
citation (médicament, rubrique, page, URL…). La logique est ici, sans dépendance au serveur, pour être
testée directement ; mcp_server/server.py ne fait que l'exposer.

drug accepte une substance (« ibuprofène », « chlorhydrate de tramadol ») ou un nom commercial
(« Doliprane ») :
- substance du corpus -> filtre sur `molecules` (toutes les spécialités qui la contiennent) ;
- nom commercial (« Doliprane », « Actron ») -> filtre sur les spécialités de ce nom (`drug_name`) : on
  répond sur ce médicament précis, pas sur un autre générique de la même substance.
section accepte une rubrique (« posologie », « effets_indesirables »… voir rag.rubriques.RUBRIQUES) ou un
numéro de rubrique exact (« 4.8 »).
"""
import re
from typing import Literal

from pydantic import BaseModel, Field

from ingestion.dci_cibles import cibles_de
from ingestion.schema import normaliser_nom
from rag.rubriques import RUBRIQUES, rechercher_par_rubrique
from rag.types import Filtres, Passage, Retriever

K_MAX = 20


class PassageTrouve(BaseModel):
    rang: int
    chunk_id: str
    score: float
    texte: str = Field(description="texte exact du passage, à citer")
    reference: str = Field(description="référence lisible : médicament · source document · rubrique · page")
    drug_name: str
    dci: str
    molecules: list[str]
    atc_code: str | None = None
    source: str
    doc_type: str
    section: str
    section_num: str | None = None
    lang: str
    revision_date: str | None = None
    url: str
    page: int | None = None
    char_start: int
    char_end: int
    niveau: str | None = Field(default=None, description="entrée d'interaction : niveau du thésaurus ANSM")
    interaction_avec: str | None = Field(default=None, description="entrée d'interaction : partenaire")


class ResultatRecherche(BaseModel):
    requete: str
    filtres_appliques: dict[str, str | list[str]]
    nb_resultats: int
    passages: list[PassageTrouve]
    message: str | None = Field(default=None, description="explication quand rien n'a été trouvé")


class ErreurParametre(ValueError):
    """Paramètre invalide : message destiné à l'appelant (LLM ou humain)."""


def passage_trouve(rang: int, p: Passage) -> PassageTrouve:
    m = p.meta
    return PassageTrouve(
        rang=rang, chunk_id=p.chunk_id, score=round(p.score, 6), texte=p.texte, reference=p.reference(),
        drug_name=m["drug_name"], dci=m["dci"], molecules=list(m.get("molecules") or []),
        atc_code=m.get("atc_code"), source=m["source"], doc_type=m["doc_type"], section=m["section"],
        section_num=m.get("section_num"), lang=m["lang"],
        revision_date=str(m["revision_date"]) if m.get("revision_date") else None,
        url=m["url"], page=m.get("page"), char_start=m["char_start"], char_end=m["char_end"],
        niveau=m.get("niveau"), interaction_avec=m.get("interaction_avec"),
    )


def filtre_medicament(nom: str, payloads: list[dict]) -> Filtres | None:
    """Filtre correspondant à un nom de substance ou de spécialité ; None si inconnu du corpus."""
    cle = normaliser_nom(nom)
    if molecules := cibles_de(cle):
        return {"molecules": molecules[0] if len(molecules) == 1 else molecules}
    motif = re.compile(rf"^{re.escape(cle)}\b")     # « DOLIPRANE » : début du nom, mot entier
    specialites = sorted({p["drug_name"] for p in payloads if motif.match(normaliser_nom(p["drug_name"]))})
    return {"drug_name": specialites} if specialites else None


def preparer_filtres(drug: str | None, section: str | None, source: str | None, lang: str | None,
                     payloads: list[dict]) -> tuple[Filtres, str | None, str | None]:
    """(filtres, rubrique, message d'échec)."""
    filtres: Filtres = {}
    if drug:
        f = filtre_medicament(drug, payloads)
        if f is None:
            return {}, None, (f"Médicament « {drug} » introuvable dans le corpus (ANSM, EMA). Essayez la "
                              "substance active (DCI) ou un autre nom commercial.")
        filtres |= f
    rubrique = None
    if section:
        s = section.strip().lower().replace("-", "_").replace(" ", "_")
        if s in RUBRIQUES:
            rubrique = s
        elif re.fullmatch(r"\d{1,2}(\.\d{1,2})?", s):
            filtres["section_num"] = s
        else:
            raise ErreurParametre(f"section « {section} » inconnue : utilisez une rubrique "
                                  f"({', '.join(RUBRIQUES)}) ou un numéro de rubrique comme « 4.8 ».")
    if source:
        filtres["source"] = source
    if lang:
        filtres["lang"] = lang
    return filtres, rubrique, None


def search_leaflets(retriever: Retriever, payloads: list[dict], query: str, drug: str | None = None,
                    section: str | None = None, source: Literal["ANSM", "EMA"] | None = None,
                    lang: Literal["fr", "en"] | None = None, doc_type: Literal["rcp", "notice"] | None = None,
                    k: int = 5) -> ResultatRecherche:
    if not query or not query.strip():
        raise ErreurParametre("query est vide.")
    if not 1 <= k <= K_MAX:
        raise ErreurParametre(f"k doit être entre 1 et {K_MAX}.")

    filtres, rubrique, echec = preparer_filtres(drug, section, source, lang, payloads)
    if echec:
        return ResultatRecherche(requete=query, filtres_appliques={}, nb_resultats=0, passages=[], message=echec)

    passages = rechercher_par_rubrique(retriever, query, filtres, rubrique, k, doc_type=doc_type,
                                       substance_seule="molecules" in filtres)
    appliques = dict(filtres)
    if rubrique:
        appliques["rubrique"] = rubrique
    if doc_type:
        appliques["doc_type"] = doc_type
    message = None if passages else "Aucun passage ne correspond à ces filtres : élargissez-les ou reformulez."
    return ResultatRecherche(requete=query, filtres_appliques=appliques, nb_resultats=len(passages),
                             passages=[passage_trouve(i, p) for i, p in enumerate(passages, start=1)],
                             message=message)
