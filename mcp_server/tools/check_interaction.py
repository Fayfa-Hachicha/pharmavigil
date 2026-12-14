"""Outil MCP check_interaction : niveau d'une interaction entre deux médicaments, avec ses sources.

Entrée : drug_a, drug_b (substance ou nom commercial).
Sortie : niveau (contre-indiquée, déconseillée, précaution d'emploi, à prendre en compte, aucune trouvée),
mécanisme, conduite à tenir, entrées du Thésaurus ANSM citées (page du PDF) et passages des RCP / notices
des deux médicaments qui parlent de l'autre (rubriques 4.3, 4.4, 4.5), avec leurs métadonnées de citation.

1. Résolution des noms : substance ou spécialité -> molécules du corpus (`filtre_medicament`).
2. Thésaurus des interactions médicamenteuses de l'ANSM (septembre 2023, `eval/thesaurus.py`) : toutes les
   entrées qui relient la paire, directement ou par une classe (« ANTICOAGULANTS ORAUX + ANTI-INFLAMMATOIRES
   NON STÉROÏDIENS »). Niveau retenu : le plus grave (`interaction_retenue`), comme pour le benchmark des
   interactions.
3. Notices (repli RAG, et sources dans tous les cas) : passages des documents de A, rubriques 4.3 / 4.4 /
   4.5, qui nomment B par son nom, une de ses classes du thésaurus ou un sigle usuel (motifs de
   `eval/interactions.py`), et inversement. Pas de similarité vectorielle : la sélection est exacte et
   reproductible. Les passages au texte identique (génériques d'une même molécule) ne sont gardés qu'une fois.
   Quand le thésaurus ne contient pas la paire, le niveau vient des champs `niveau` des passages 4.5 découpés
   par entrée (méthode « notices ») ; sans passage non plus, « aucune trouvée ».

Le thésaurus est un PDF (non versionné, dans data/sources/ansm/interactions/) : il est lu une fois (~1 s).
"""
import re
from functools import cache
from itertools import product
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from ingestion.dci_cibles import DCI_CIBLES, NOMS_FR, cibles_de
from mcp_server.tools.search_leaflets import ErreurParametre, PassageTrouve, filtre_medicament, passage_trouve
from rag.types import Passage

NIVEAUX = ("contre-indiquée", "déconseillée", "précaution d'emploi", "à prendre en compte")
Niveau = Literal["contre-indiquée", "déconseillée", "précaution d'emploi", "à prendre en compte", "aucune trouvée"]
LIBELLES = {
    "contre-indiquée": "Association contre-indiquée",
    "déconseillée": "Association déconseillée",
    "précaution d'emploi": "Précaution d'emploi",
    "à prendre en compte": "À prendre en compte",
    "aucune trouvée": "Aucune interaction trouvée dans les sources",
}
SECTIONS = ("4.5", "4.3", "4.4")       # ordre de préférence des rubriques citées
K_PAR_COTE = 3
URL_THESAURUS = "https://ansm.sante.fr"    # SOURCES.md : Thésaurus des interactions médicamenteuses
AVERTISSEMENT = ("Information issue des sources officielles, pas un avis médical : demandez à un médecin ou à "
                 "un pharmacien avant d'associer ou d'arrêter un médicament.")


class EntreeThesaurus(BaseModel):
    sujet: str = Field(description="substance ou classe, telle qu'écrite dans le thésaurus")
    partenaire: str
    niveaux: list[str] = Field(description="niveau(x) de l'entrée ; plusieurs quand il dépend de la dose")
    conduite: str = Field(description="conduite à tenir (colonne de droite)")
    mecanisme: str = Field(description="mécanisme ou risque (colonne de gauche)")
    page: int = Field(description="page du PDF du thésaurus")
    reference: str


class PassageInteraction(PassageTrouve):
    extrait: str = Field(description="phrase(s) du passage qui nomment l'autre médicament (ou début du passage)")


class ResultatInteraction(BaseModel):
    drug_a: str
    drug_b: str
    molecules_a: list[str] = Field(default_factory=list)
    molecules_b: list[str] = Field(default_factory=list)
    niveau: Niveau
    libelle_niveau: str
    methode: Literal["thesaurus", "notices", "aucune"]
    mecanisme: str | None = Field(default=None, description="mécanisme de l'entrée retenue")
    conduite: str | None = Field(default=None, description="conduite à tenir de l'entrée retenue")
    entrees_thesaurus: list[EntreeThesaurus] = Field(default_factory=list)
    passages: list[PassageInteraction] = Field(default_factory=list,
                                          description="passages des RCP / notices à citer, côté A puis côté B")
    sources: list[str] = Field(default_factory=list, description="références lisibles de toutes les sources")
    avertissement: str = AVERTISSEMENT
    message: str | None = None


# ---------------------------------------------------------------- 1. Noms -> molécules
def molecules_de(nom: str, payloads: list[dict]) -> list[str]:
    """Molécules du corpus pour une substance ou une spécialité ; [] si inconnu."""
    f = filtre_medicament(nom, payloads)
    if f is None:
        return []
    if "molecules" in f:
        m = f["molecules"]
        return [m] if isinstance(m, str) else list(m)
    noms = set(f["drug_name"])
    trouvees = {m for p in payloads if p["drug_name"] in noms for m in (p.get("molecules") or [])}
    return sorted(m for m in trouvees if m in DCI_CIBLES) or sorted(
        {c for p in payloads if p["drug_name"] in noms for c in cibles_de(p.get("dci") or "")})


# ---------------------------------------------------------------- 2. Thésaurus
@cache
def thesaurus():
    """(entrées, index des substances) ; lu une fois. FileNotFoundError si le PDF manque."""
    from eval.thesaurus import THESAURUS, lire_index_substances, lire_thesaurus
    if not Path(THESAURUS).exists():
        raise FileNotFoundError(THESAURUS)
    entrees, _ = lire_thesaurus()
    return entrees, lire_index_substances()


def _gravite(niveaux: list[str]) -> int:
    return min((NIVEAUX.index(n) for n in niveaux if n in NIVEAUX), default=len(NIVEAUX))


def entree_modele(e) -> EntreeThesaurus:
    return EntreeThesaurus(sujet=e.sujet, partenaire=e.partenaire, niveaux=list(e.niveaux),
                           conduite=e.texte_conduite, mecanisme=e.texte_mecanisme, page=e.page,
                           reference=f"Thésaurus des interactions médicamenteuses ANSM (09/2023) · "
                                     f"{e.sujet} + {e.partenaire} · p. {e.page}")


def entree_retenue(a: str, b: str, es: list, index: dict):
    """Entrée qui fixe le niveau de la paire (a, b) : la PLUS SPÉCIFIQUE (substance + substance > substance +
    classe > classe + classe), puis la plus grave, puis la page la plus basse.

    Une entrée spécifique précise une entrée de classe : « IEC + SPIRONOLACTONE » (précaution d'emploi) l'emporte
    sur « IEC + DIURÉTIQUES ÉPARGNEURS DE POTASSIUM » (déconseillée). Sur les 30 paires validées à la main
    (eval/interaction_pairs.json), cette règle donne 30 niveaux justes ; « la plus grave d'abord »
    (eval.thesaurus.interaction_retenue) en donne 29, P06 ramipril + spironolactone ayant demandé une
    correction manuelle."""
    from eval.thesaurus import cle, entree_index, specificite
    substances = {cle(a), cle(b)} | {t[0] for m in (a, b) if (t := entree_index(m, index))}
    return min(es, key=lambda e: (-specificite(e, substances), _gravite(e.niveaux), e.page))


def chercher_thesaurus(mols_a: list[str], mols_b: list[str]):
    """(entrée retenue, toutes les entrées) pour la paire ; (None, []) si le thésaurus ne la contient pas.
    Spécialités à plusieurs molécules : la paire de molécules la plus grave l'emporte."""
    from eval.thesaurus import interactions
    entrees, index = thesaurus()
    toutes, retenues = [], []
    for a, b in product(mols_a, mols_b):
        if a == b:
            continue
        es = interactions(a, b, entrees, index)
        if es:
            retenues.append(entree_retenue(a, b, es, index))
            toutes += [e for e in es if e not in toutes]
    if not retenues:
        return None, []
    retenue = min(retenues, key=lambda e: _gravite(e.niveaux))
    toutes.sort(key=lambda e: (e is not retenue, _gravite(e.niveaux), e.page))
    return retenue, toutes


# ---------------------------------------------------------------- 3. Passages des notices
def _cle(texte: str) -> str:
    from eval.thesaurus import cle
    return cle(texte)


def _motif(molecule: str, partenaire: str) -> re.Pattern:
    """Noms sous lesquels « molecule » peut être citée dans les documents de « partenaire » : son nom (et ses
    synonymes), les classes qui la relient à « partenaire » dans le thésaurus, leurs sigles usuels (AINS,
    AVK, IEC…) et quelques termes de RCP. Même règle que la pertinence du benchmark (eval/interactions.py),
    mais sur le thésaurus chargé ici (remplaçable dans les tests)."""
    from eval.interactions import ABREVIATIONS, TERMES_RCP, en_regex, variantes_classe
    from eval.thesaurus import interactions, sujets_de
    from ingestion.dci_cibles import SYNONYMES
    noms = {_cle(molecule), *(_cle(s) for s in SYNONYMES.get(molecule, [])), *TERMES_RCP.get(molecule, [])}
    try:
        entrees, index = thesaurus()
    except FileNotFoundError:
        entrees, index = [], {}
    if entrees:
        classes = sujets_de(molecule, index)
        for e in interactions(molecule, partenaire, entrees, index):
            for classe in {_cle(e.sujet), _cle(e.partenaire)} & classes:
                noms |= set(variantes_classe(classe))
                noms |= set(ABREVIATIONS.get(re.sub(r"\s*\([^)]*\)", "", classe).strip(), []))
    return re.compile("|".join(en_regex(n) for n in sorted(noms)))


def passages_cote(payloads: list[dict], mols_doc: list[str], mols_cite: list[str], k: int = K_PAR_COTE,
                  niveau_prefere: str | None = None) -> list[tuple[Passage, str]]:
    """Passages des documents de mols_doc (rubriques 4.3 / 4.4 / 4.5) qui citent une molécule de mols_cite.

    Ordre : entrée 4.5 qui nomme le partenaire, puis du niveau `niveau_prefere` (celui du thésaurus), rubrique
    4.5 > 4.3 > 4.4, RCP avant notice, substance seule avant association, ANSM avant EMA."""
    motifs = [m for c, d in product(mols_cite, mols_doc) if c != d and (m := _motif(c, d))]
    if not motifs:
        return []
    candidats = []
    for p in payloads:
        mols = p.get("molecules") or []
        if p.get("section_num") not in SECTIONS or not any(m in mols for m in mols_doc):
            continue
        avec = _cle(p.get("interaction_avec") or "")
        entree = bool(avec) and any(m.search(avec) for m in motifs)
        if entree or any(m.search(_cle(p["text"])) for m in motifs):
            candidats.append((not entree, bool(niveau_prefere) and p.get("niveau") != niveau_prefere,
                              SECTIONS.index(p["section_num"]), p.get("doc_type") != "rcp",
                              "/" in (p.get("dci") or ""), p.get("source") != "ANSM", p["drug_name"], p))
    candidats.sort(key=lambda c: c[:-1])
    gardes, vus = [], set()
    for *_, p in candidats:
        empreinte = " ".join(p["text"].split()).lower()
        if empreinte in vus:
            continue
        vus.add(empreinte)
        gardes.append((Passage.depuis_payload(p, 1.0), extrait_autour(p["text"], motifs)))
        if len(gardes) == k:
            break
    return gardes


def extrait_autour(texte: str, motifs: list[re.Pattern], longueur: int = 360) -> str:
    """Phrase(s) du passage qui nomment le partenaire, à partir de la première qui le nomme."""
    morceaux = [m for m in re.split(r"(?<=[.;])\s+|\n+", texte) if m.strip()]
    debut = next((i for i, m in enumerate(morceaux) if any(mo.search(_cle(m)) for mo in motifs)), 0)
    extrait = " ".join(" ".join(morceaux[debut:]).split())
    if len(extrait) > longueur:
        extrait = extrait[:longueur].rsplit(" ", 1)[0] + " …"
    return ("… " if debut else "") + extrait


# ---------------------------------------------------------------- outil
def check_interaction(payloads: list[dict], drug_a: str, drug_b: str, k_par_cote: int = K_PAR_COTE
                      ) -> ResultatInteraction:
    if not drug_a or not drug_a.strip() or not drug_b or not drug_b.strip():
        raise ErreurParametre("drug_a et drug_b sont obligatoires.")
    drug_a, drug_b = drug_a.strip(), drug_b.strip()
    mols_a, mols_b = molecules_de(drug_a, payloads), molecules_de(drug_b, payloads)
    inconnus = [d for d, m in ((drug_a, mols_a), (drug_b, mols_b)) if not m]
    base = {"drug_a": drug_a, "drug_b": drug_b, "molecules_a": mols_a, "molecules_b": mols_b}
    if inconnus:
        return ResultatInteraction(**base, niveau="aucune trouvée", libelle_niveau=LIBELLES["aucune trouvée"],
                                   methode="aucune",
                                   message=" ; ".join(f"Médicament « {d} » introuvable dans le corpus (ANSM, "
                                                      "EMA)" for d in inconnus)
                                           + ". Essayez la substance active (DCI) ou un autre nom commercial.")
    if set(mols_a) == set(mols_b):
        return ResultatInteraction(**base, niveau="aucune trouvée", libelle_niveau=LIBELLES["aucune trouvée"],
                                   methode="aucune", message="Les deux noms désignent la même substance.")

    message = None
    try:
        retenue, entrees = chercher_thesaurus(mols_a, mols_b)
    except FileNotFoundError:
        retenue, entrees = None, []
        message = "Thésaurus ANSM absent (data/sources/ansm/interactions/) : niveau lu dans les notices seulement."

    niveau_thesaurus = NIVEAUX[_gravite(retenue.niveaux)] if retenue is not None else None
    passages = (passages_cote(payloads, mols_a, mols_b, k_par_cote, niveau_thesaurus)
                + passages_cote(payloads, mols_b, mols_a, k_par_cote, niveau_thesaurus))
    trouves = [PassageInteraction(**passage_trouve(i + 1, p).model_dump(), extrait=e)
               for i, (p, e) in enumerate(passages)]
    passages = [p for p, _ in passages]

    if retenue is not None:
        niveau = niveau_thesaurus
        methode = "thesaurus"
        mecanisme, conduite = retenue.texte_mecanisme or None, retenue.texte_conduite or None
    else:
        niveaux = [p.meta["niveau"] for p in passages if p.meta.get("niveau") in NIVEAUX]
        niveau = min(niveaux, key=NIVEAUX.index) if niveaux else "aucune trouvée"
        methode = "notices" if passages else "aucune"
        mecanisme = conduite = None
        if not passages:
            noms = " et ".join(NOMS_FR.get(m, m.lower()) for m in (mols_a[0], mols_b[0]))
            message = (message + " " if message else "") + (
                f"Aucune interaction entre {noms} dans le thésaurus ANSM ni dans les rubriques 4.3, 4.4 et 4.5 "
                "des notices du corpus. L'absence d'information n'est pas une preuve d'absence d'interaction.")
        elif niveau == "aucune trouvée":
            message = (message + " " if message else "") + (
                "Le thésaurus ANSM ne contient pas cette paire ; les notices la mentionnent sans niveau "
                "explicite : lisez les passages cités.")

    modeles = [entree_modele(e) for e in entrees]
    sources = [e.reference for e in modeles] + [p.reference for p in trouves]
    return ResultatInteraction(**base, niveau=niveau, libelle_niveau=LIBELLES[niveau], methode=methode,
                               mecanisme=mecanisme, conduite=conduite, entrees_thesaurus=modeles,
                               passages=trouves, sources=sources, message=message)
