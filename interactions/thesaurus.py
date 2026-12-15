"""Thésaurus ANSM structuré (data/processed/thesaurus.json) et règle du niveau d'une paire de molécules.

Le JSON est produit par `python -m ingestion.ingest_thesaurus`. Une molécule apparaît dans le thésaurus sous
son nom (sujet « en propre ») et sous ses classes (index des substances : ibuprofène -> anti-inflammatoires
non stéroïdiens). Deux molécules sont reliées par toutes les entrées « sujet + partenaire » dont un côté est la
première (ou une de ses classes) et l'autre côté la seconde (ou une de ses classes).
"""
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from ingestion.dci_cibles import SYNONYMES
from ingestion.thesaurus import NIVEAUX, Entree, cle

ROOT = Path(__file__).resolve().parents[1]
THESAURUS_JSON = ROOT / "data" / "processed" / "thesaurus.json"


@dataclass
class Thesaurus:
    entrees: list[Entree]
    index_substances: dict[str, dict]          # substance -> {"propre": bool, "classes": [...]}
    index_classes: dict[str, list[str]]        # classe -> [substances]
    classes_des_sujets: dict[str, list[str]]   # sujet -> classes (« Voir aussi »)
    fichier: str = ""
    url: str = ""

    @classmethod
    def depuis_dict(cls, d: dict) -> "Thesaurus":
        return cls(entrees=[Entree.depuis_dict(e) for e in d["entrees"]],
                   index_substances=d["index_substances"], index_classes=d["index_classes"],
                   classes_des_sujets=d.get("classes_des_sujets", {}),
                   fichier=d.get("source", {}).get("fichier", ""), url=d.get("source", {}).get("url", ""))


@lru_cache(maxsize=2)
def charger_thesaurus(chemin: Path = THESAURUS_JSON) -> Thesaurus:
    if not chemin.exists():
        raise FileNotFoundError(f"{chemin} absent : lancer `python -m ingestion.ingest_thesaurus`.")
    return Thesaurus.depuis_dict(json.loads(chemin.read_text(encoding="utf-8")))


def entree_index(substance: str, index: dict[str, dict]) -> tuple[str, dict] | None:
    """Entrée de l'index pour une molécule cible, synonymes compris (« VALPROATE » -> « valproique (acide) »)."""
    for nom in [substance, *SYNONYMES.get(substance, [])]:
        c = cle(nom)
        for candidat in (c, " ".join(reversed(c.split(" ", 1))) if " " in c else c):
            for k, infos in index.items():
                if k == candidat or k.replace("(", "").replace(")", "").replace(" DE", "").strip() == candidat:
                    return k, infos
    return None


def sujets_de(substance: str, index: dict[str, dict]) -> set[str]:
    """Noms sous lesquels une substance apparaît dans le thésaurus : elle-même et ses classes."""
    trouve = entree_index(substance, index)
    if trouve is None:
        return {cle(substance)}
    nom, infos = trouve
    return {cle(substance), nom} | set(infos["classes"])


def specificite(e: Entree, noms_substances: set[str]) -> int:
    """2 = substance + substance, 1 = substance + classe, 0 = classe + classe."""
    return (cle(e.sujet) in noms_substances) + (cle(e.partenaire) in noms_substances)


def interactions(a: str, b: str, entrees: list[Entree], index: dict[str, dict]) -> list[Entree]:
    """Entrées du thésaurus qui concernent la paire (a, b), dans un sens ou dans l'autre."""
    sa, sb = sujets_de(a, index), sujets_de(b, index)
    return [e for e in entrees if (cle(e.sujet) in sa and cle(e.partenaire) in sb)
            or (cle(e.sujet) in sb and cle(e.partenaire) in sa)]


def gravite(e: Entree) -> int:
    """0 = contre-indiquée … 3 = à prendre en compte (niveau le plus grave de l'entrée)."""
    return min(NIVEAUX.index(n) for n in e.niveaux)


def interaction_retenue(a: str, b: str, entrees: list[Entree], index: dict[str, dict]) -> tuple[Entree, list]:
    """Entrée qui fixe le niveau d'une paire, et toutes les entrées qui la relient.

    Règle : niveau le plus grave parmi TOUTES les entrées qui relient la paire (directement ou par une classe) ;
    à gravité égale, l'entrée la plus spécifique (substance + substance > substance + classe > classe +
    classe), puis celle dont le sujet est a ou une de ses classes, puis la page la plus basse.
    """
    es = interactions(a, b, entrees, index)
    if not es:
        raise ValueError(f"aucune entrée du thésaurus pour {a} + {b}")
    substances = {cle(a), cle(b)} | {t[0] for m in (a, b) if (t := entree_index(m, index))}
    cote_a = sujets_de(a, index)
    retenue = min(es, key=lambda e: (gravite(e), -specificite(e, substances), cle(e.sujet) not in cote_a, e.page))
    return retenue, es


def entree_retenue(a: str, b: str, entrees: list[Entree], index: dict[str, dict]) -> tuple[Entree, list]:
    """Entrée qui fixe le niveau donné par check_interaction, et toutes les entrées qui relient la paire.

    Règle : l'entrée la plus spécifique d'abord (substance + substance > substance + classe > classe + classe),
    car une entrée nommant la substance précise une entrée de classe (IEC + SPIRONOLACTONE, « précaution
    d'emploi », l'emporte sur IEC + DIURÉTIQUES ÉPARGNEURS DE POTASSIUM, « déconseillée ») ; à spécificité
    égale, la plus grave, puis celle dont le sujet est a ou une de ses classes, puis la page la plus basse.
    Les niveaux des autres entrées restent donnés en information (niveaux_possibles).
    `interaction_retenue` (la plus grave d'abord) reste la règle de construction des paires d'évaluation.
    """
    es = interactions(a, b, entrees, index)
    if not es:
        raise ValueError(f"aucune entrée du thésaurus pour {a} + {b}")
    substances = {cle(a), cle(b)} | {t[0] for m in (a, b) if (t := entree_index(m, index))}
    cote_a = sujets_de(a, index)
    retenue = min(es, key=lambda e: (-specificite(e, substances), gravite(e), cle(e.sujet) not in cote_a, e.page))
    return retenue, es
