"""check_interaction : niveau d'interaction entre deux médicaments, thésaurus ANSM d'abord, RCP sinon.

1. Les deux noms sont résolus en molécules du corpus (interactions/noms.py) ; un nom inconnu ou hors périmètre
   lève une ErreurNom, jamais de réponse inventée.
2. Thésaurus ANSM : pour chaque paire de molécules (toutes les paires pour une association), entrées qui relient
   les deux molécules, directement ou par leurs classes. Niveau d'une paire = règle `entree_retenue` (l'entrée
   la plus spécifique, puis la plus grave) ; pour une association, la paire la plus grave l'emporte. Les autres
   niveaux donnés par les entrées de cette paire (ou par une entrée à plusieurs niveaux selon la dose) vont dans
   niveaux_possibles, en information. Aucune surcharge manuelle.
3. Passages RCP joints dans tous les cas : rubriques 4.5 des RCP de A qui citent B (son nom, ou une de ses
   classes, sigles compris), et inversement, lus directement dans les payloads ; au plus 3 par sens, ceux qui
   nomment B directement d'abord.
4. Repli quand le thésaurus ne relie aucune paire (ou qu'une molécule n'y figure pas) : le niveau est celui des
   entrées RCP structurées (champ `niveau` d'un passage « + PARTENAIRE ») qui citent l'autre molécule ; sinon
   « aucune trouvée », avec les passages trouvés. Le retriever, s'il est fourni, ne sert qu'à ordonner ces
   passages : la liste des mentions vient de la lecture directe, qui est exhaustive.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import product
from typing import Literal

from pydantic import BaseModel, Field

from ingestion.dci_cibles import NOMS_FR
from ingestion.thesaurus import NIVEAUX, Entree, cle
from interactions.noms import Repertoire, Resolution
from interactions.termes import motif, noms_de_classes, noms_directs
from interactions.thesaurus import (
    Thesaurus,
    entree_index,
    entree_retenue,
    gravite,
    interactions,
    sujets_de,
)
from rag.types import Retriever

LIBELLES = {"contre-indiquée": "contre-indication", "déconseillée": "association déconseillée",
            "précaution d'emploi": "précaution d'emploi", "à prendre en compte": "à prendre en compte"}
AUCUNE = "aucune trouvée"
AVERTISSEMENT = "Information issue des documents officiels, ne remplace pas l'avis d'un professionnel de santé."
MAX_PAR_SENS = 3
LONGUEUR_EXTRAIT = 300
Niveau = Literal["contre-indication", "association déconseillée", "précaution d'emploi", "à prendre en compte",
                 "aucune trouvée"]


class EntreeCitee(BaseModel):
    sujet: str
    partenaire: str
    niveau: str = Field(description="niveau le plus grave de l'entrée")
    niveaux: list[str] = Field(description="tous les niveaux de l'entrée (plusieurs si dépend de la dose)")
    page: int = Field(description="page du PDF du thésaurus")
    molecules: list[str] = Field(description="paire de molécules reliée par cette entrée")
    retenue: bool = Field(default=False, description="entrée qui fixe le niveau")


class PassageCite(BaseModel):
    chunk_id: str
    drug_name: str
    section: str
    url: str
    page: int | None = None
    extrait: str
    molecule: str = Field(description="molécule du médicament dont c'est le RCP")
    cite: str = Field(description="molécule de l'autre médicament, citée dans ce passage")
    nomme_directement: bool = Field(description="vrai si le passage nomme la molécule, faux s'il cite sa classe")
    niveau: str | None = Field(default=None, description="niveau de l'entrée RCP structurée, s'il y en a un")
    interaction_avec: str | None = None


class ResultatInteraction(BaseModel):
    drug_a: str
    drug_b: str
    molecules_a: list[str]
    molecules_b: list[str]
    niveau: Niveau
    niveaux_possibles: list[str] = Field(default_factory=list,
                                         description="niveaux selon la dose ou le contexte, du plus grave au moins")
    mecanisme: str | None = None
    conduite_a_tenir: str | None = None
    source: Literal["thesaurus", "rcp", "aucune"]
    paire_retenue: list[str] | None = Field(default=None, description="paire de molécules qui fixe le niveau")
    entrees_thesaurus: list[EntreeCitee] = Field(default_factory=list)
    passages: list[PassageCite] = Field(default_factory=list)
    url_thesaurus: str
    message: str | None = None
    avertissement: str = AVERTISSEMENT


@dataclass
class Mention:
    payload: dict
    molecule: str                 # RCP de cette molécule
    cite: str                     # molécule citée
    nomme_directement: bool
    structuree: bool              # le partenaire de l'entrée RCP (« + AINS ») correspond
    extrait: str


@dataclass
class SourcesInteractions:
    """Tout ce dont l'outil a besoin, chargé une fois : thésaurus, noms, rubriques 4.5 des RCP, retriever."""
    thesaurus: Thesaurus
    repertoire: Repertoire
    payloads: list[dict]
    retriever: Retriever | None = None
    rcp_45: dict[str, list[dict]] = field(default_factory=dict)

    def __post_init__(self):
        rcp = defaultdict(list)
        for p in self.payloads:
            if p.get("section_num") == "4.5" and p.get("doc_type") == "rcp":
                for m in p.get("molecules") or []:
                    rcp[m].append(p)
        self.rcp_45 = dict(rcp)


def libelle(niveau: str) -> str:
    return LIBELLES[niveau]


def nom_fr(molecule: str) -> str:
    return NOMS_FR.get(molecule, molecule.lower())


def _extrait(texte: str, motif_: re.Pattern) -> str:
    """Ligne du passage qui contient la mention (et la suivante), coupée à LONGUEUR_EXTRAIT caractères."""
    lignes = [ligne.strip() for ligne in texte.splitlines() if ligne.strip()]
    debut = next((i for i, ligne in enumerate(lignes) if motif_.search(cle(ligne))), 0)
    extrait = " ".join(" ".join(lignes[debut:debut + 2]).split())
    if len(extrait) > LONGUEUR_EXTRAIT:
        extrait = extrait[:LONGUEUR_EXTRAIT].rsplit(" ", 1)[0] + " …"
    return extrait


def classes_de(molecule: str, thesaurus: Thesaurus) -> list[str]:
    return sorted(sujets_de(molecule, thesaurus.index_substances) - set(noms_directs(molecule))
                  - {t[0] for t in [entree_index(molecule, thesaurus.index_substances)] if t})


def mentions(a: str, b: str, sources: SourcesInteractions) -> list[Mention]:
    """Passages 4.5 des RCP de a qui citent b (nom, classe, sigle). Les RCP qui contiennent aussi b sont exclus."""
    direct = motif(noms_directs(b))
    classe = motif(noms_de_classes(b, classes_de(b, sources.thesaurus)))
    trouvees = []
    for p in sources.rcp_45.get(a, []):
        if b in (p.get("molecules") or []):
            continue
        avec = cle(p.get("interaction_avec_norm") or "")
        texte = cle(p["text"])
        avec_direct = bool(avec and direct.search(avec))
        avec_classe = bool(avec and classe and classe.search(avec))
        texte_direct = bool(direct.search(texte))
        texte_classe = bool(classe and classe.search(texte))
        if not (avec_direct or avec_classe or texte_direct or texte_classe):
            continue
        nomme = avec_direct or texte_direct
        trouvees.append(Mention(p, a, b, nomme, avec_direct or avec_classe,
                                _extrait(p["text"], direct if nomme else classe)))
    return trouvees


def _ordonner(liste: list[Mention], rangs: dict[str, int], niveau_reference: str | None = None) -> list[Mention]:
    """Nom direct d'abord, puis entrée structurée, niveau égal à celui du thésaurus (s'il répond), niveau le plus
    grave, rang du retriever ; sans doublon de texte (génériques au RCP identique)."""
    def gravite_mention(m: Mention) -> int:
        n = m.payload.get("niveau")
        return NIVEAUX.index(n) if n in NIVEAUX else len(NIVEAUX)

    ordonnees = sorted(liste, key=lambda m: (not m.nomme_directement, not m.structuree,
                                             niveau_reference is not None and m.payload.get("niveau") != niveau_reference,
                                             gravite_mention(m), rangs.get(m.payload["chunk_id"], 10**6),
                                             m.payload["drug_name"]))
    vus, resultat = set(), []
    for m in ordonnees:
        empreinte = m.payload.get("text_hash") or m.payload["chunk_id"]
        if empreinte not in vus:
            vus.add(empreinte)
            resultat.append(m)
    return resultat


def _rangs_retriever(a: str, b: str, sources: SourcesInteractions) -> dict[str, int]:
    if sources.retriever is None:
        return {}
    termes = noms_directs(b)[:1] + noms_de_classes(b, classes_de(b, sources.thesaurus))[:3]
    passages = sources.retriever.rechercher(f"interaction {' '.join(termes).lower()}",
                                            {"molecules": a, "section_num": "4.5", "doc_type": "rcp"}, k=20)
    return {p.chunk_id: i for i, p in enumerate(passages)}


def passage_cite(m: Mention) -> PassageCite:
    p = m.payload
    return PassageCite(chunk_id=p["chunk_id"], drug_name=p["drug_name"], section=p["section"], url=p["url"],
                       page=p.get("page"), extrait=m.extrait, molecule=m.molecule, cite=m.cite,
                       nomme_directement=m.nomme_directement,
                       niveau=libelle(p["niveau"]) if p.get("niveau") in LIBELLES else None,
                       interaction_avec=p.get("interaction_avec"))


def _entree_citee(e: Entree, paire: tuple[str, str], retenue: bool) -> EntreeCitee:
    return EntreeCitee(sujet=e.sujet, partenaire=e.partenaire, niveau=libelle(NIVEAUX[gravite(e)]),
                       niveaux=[libelle(n) for n in e.niveaux], page=e.page, molecules=list(paire), retenue=retenue)


def _niveaux_possibles(retenue: Entree, toutes: list[Entree]) -> list[str]:
    niveaux = set(retenue.niveaux) | {n for e in toutes for n in e.niveaux}
    return [libelle(n) for n in NIVEAUX if n in niveaux] if len(niveaux) > 1 else []


def check_interaction(drug_a: str, drug_b: str, sources: SourcesInteractions) -> ResultatInteraction:
    ra: Resolution = sources.repertoire.resoudre(drug_a)
    rb: Resolution = sources.repertoire.resoudre(drug_b)
    t = sources.thesaurus
    base = {"drug_a": drug_a, "drug_b": drug_b, "molecules_a": ra.molecules, "molecules_b": rb.molecules,
            "url_thesaurus": t.url}
    paires = [(a, b) for a, b in product(ra.molecules, rb.molecules) if a != b]
    if not paires:
        return ResultatInteraction(**base, niveau=AUCUNE, source="aucune",
                                   message=f"« {drug_a} » et « {drug_b} » contiennent la même substance "
                                           f"({', '.join(map(nom_fr, ra.molecules))}) : l'outil ne recherche que les "
                                           "interactions entre substances différentes.")

    # 1. thésaurus
    par_paire = []
    for i, (a, b) in enumerate(paires):
        if interactions(a, b, t.entrees, t.index_substances):
            retenue, toutes = entree_retenue(a, b, t.entrees, t.index_substances)
            par_paire.append((gravite(retenue), i, (a, b), retenue, toutes))

    # 2. passages RCP (deux sens, toutes les paires)
    sens = {"a": [], "b": []}
    rangs = {}
    for a, b in paires:
        sens["a"] += mentions(a, b, sources)
        sens["b"] += mentions(b, a, sources)
        if not par_paire:
            rangs |= _rangs_retriever(a, b, sources) | _rangs_retriever(b, a, sources)
    choix = min(par_paire, key=lambda x: (x[0], x[1])) if par_paire else None
    reference = NIVEAUX[choix[0]] if choix else None
    retenus = {cote: _ordonner(liste, rangs, reference) for cote, liste in sens.items()}
    passages = [passage_cite(m) for cote in ("a", "b") for m in retenus[cote][:MAX_PAR_SENS]]

    absentes = sorted(m for m in {*ra.molecules, *rb.molecules} if entree_index(m, t.index_substances) is None)
    note_absentes = (f" Absente(s) du thésaurus ANSM : {', '.join(map(nom_fr, absentes))}." if absentes else "")
    hors_corpus = sorted({*ra.hors_corpus, *rb.hors_corpus})
    note_hors_corpus = (f" Hors corpus : {', '.join(map(nom_fr, hors_corpus))} (aucun RCP indexé pour cette "
                        "molécule ; seuls le thésaurus et les RCP de l'autre médicament sont consultés)."
                        if hors_corpus else "")

    if choix:
        _, _, paire, retenue, toutes = choix
        reliees = sorted(((e, p) for _, _, p, _, es in par_paire for e in es),
                         key=lambda x: (x[0] is not retenue, gravite(x[0]), x[0].page))
        entrees = [_entree_citee(e, p, e is retenue) for e, p in reliees]
        message = ""
        if len(paires) > 1:
            message = (f"Association : {len(paires)} paires de molécules vérifiées, niveau le plus grave retenu "
                       f"({nom_fr(paire[0])} + {nom_fr(paire[1])}).") + note_absentes
        message = (message + note_hors_corpus).strip() or None
        return ResultatInteraction(
            **base, niveau=libelle(NIVEAUX[gravite(retenue)]), niveaux_possibles=_niveaux_possibles(retenue, toutes),
            mecanisme=retenue.mecanisme_texte or None, conduite_a_tenir=retenue.conduite_texte or None,
            source="thesaurus", paire_retenue=list(paire), entrees_thesaurus=entrees, passages=passages,
            message=message)

    # 3. repli RCP : niveau des entrées structurées qui citent l'autre molécule
    structurees = [m for cote in ("a", "b") for m in retenus[cote] if m.structuree and m.payload.get("niveau")]
    debut = "Le thésaurus ANSM ne relie pas ces molécules." + note_absentes + note_hors_corpus
    if structurees:
        m = min(structurees, key=lambda x: NIVEAUX.index(x.payload["niveau"]))
        if passage_cite(m).chunk_id not in {p.chunk_id for p in passages}:
            passages.insert(0, passage_cite(m))
        return ResultatInteraction(
            **base, niveau=libelle(m.payload["niveau"]), source="rcp", paire_retenue=[m.molecule, m.cite],
            passages=passages,
            message=f"{debut} Niveau tiré de la rubrique 4.5 du RCP de {m.payload['drug_name']} "
                    f"(entrée « {m.payload.get('interaction_avec')} »).")
    if passages:
        return ResultatInteraction(
            **base, niveau=AUCUNE, source="rcp", passages=passages,
            message=f"{debut} Les RCP citent l'autre molécule ou sa classe en rubrique 4.5 sans niveau "
                    "d'interaction : lire les passages joints.")
    return ResultatInteraction(
        **base, niveau=AUCUNE, source="aucune",
        message=f"{debut} Aucune mention dans la rubrique 4.5 des RCP disponibles : aucune interaction trouvée "
                "dans ces documents, ce qui ne prouve pas l'absence d'interaction.")


def charger_sources(mode: str = "section", payloads: list[dict] | None = None,
                    retriever: Retriever | None = None) -> SourcesInteractions:
    """Sources par défaut : thesaurus.json, payloads de l'index `mode`, base publique ANSM et index des substances
    du thésaurus pour les noms."""
    from interactions.noms import charger_repertoire
    from interactions.thesaurus import charger_thesaurus

    if payloads is None:
        from rag.corpus import charger_payloads
        payloads = list(charger_payloads(mode).values())
    thesaurus = charger_thesaurus()
    repertoire = charger_repertoire(payloads, index_thesaurus=thesaurus.index_substances)
    return SourcesInteractions(thesaurus, repertoire, payloads, retriever)
