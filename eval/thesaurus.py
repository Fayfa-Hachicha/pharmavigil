"""
Lecture du Thésaurus des interactions médicamenteuses de l'ANSM (PDF, septembre 2023).

Structure d'une page : un sujet (substance ou classe) en gras corps 10, suivi éventuellement de
« Voir aussi : classe 1 - classe 2 … » (classes auxquelles il appartient), puis des entrées « + PARTENAIRE »
(gras corps 8) avec leur niveau en gras dans la colonne de droite (« CONTRE-INDICATION »,
« Association DECONSEILLEE », « Précaution d'emploi », « A prendre en compte », ou une combinaison
« CI - ASDEC - PE - APEC » quand le niveau dépend de la dose), puis le mécanisme (colonne de gauche).
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from unidecode import unidecode

ROOT = Path(__file__).resolve().parents[1]
THESAURUS = ROOT / "data" / "sources" / "ansm" / "interactions" / "thesaurus_interactions_2023.pdf"
NIVEAUX = ["contre-indiquée", "déconseillée", "précaution d'emploi", "à prendre en compte"]  # du plus grave au moins
ABREVIATIONS = {"CI": "contre-indiquée", "ASDEC": "déconseillée", "PE": "précaution d'emploi",
                "APEC": "à prendre en compte"}


def cle(texte: str) -> str:
    """Majuscules sans accents (« œ » -> « OE »), espaces réduits, sans pied de page « Page n sur m »."""
    t = re.sub(r"page \d+ sur \d+", " ", unidecode(texte), flags=re.IGNORECASE)
    return " ".join(t.upper().split())


def niveaux_de(libelle: str) -> list[str]:
    """« Association DECONSEILLEE » -> [déconseillée] ; « CI - ASDEC - APEC » -> [contre-indiquée, …]."""
    c = cle(libelle)
    if c.startswith("CONTRE-INDICATION"):
        return ["contre-indiquée"]
    if c.startswith("ASSOCIATION DECONSEILLEE"):
        return ["déconseillée"]
    if c.startswith("PRECAUTION D'EMPLOI"):
        return ["précaution d'emploi"]
    if c.startswith("A PRENDRE EN COMPTE"):
        return ["à prendre en compte"]
    morceaux = [m.strip() for m in c.split("-")]
    if morceaux and all(m in ABREVIATIONS for m in morceaux):
        return [ABREVIATIONS[m] for m in morceaux]
    return []


@dataclass
class Entree:
    sujet: str              # substance ou classe (en majuscules, tel qu'écrit)
    partenaire: str
    niveaux: list[str]
    page: int               # numéro de page du PDF (1 = première page)
    texte: list[str] = field(default_factory=list)
    conduite: list[str] = field(default_factory=list)   # colonne de droite : conduite à tenir
    mecanisme: list[str] = field(default_factory=list)  # colonne de gauche : mécanisme, risque

    @property
    def extrait(self) -> str:
        return " ".join(" ".join(self.texte).split())

    @staticmethod
    def _joindre(lignes: list[str]) -> str:
        texte = " ".join(" ".join(lignes).split()).replace(" .", ".")
        return re.sub(r"(\w)- (\w)", r"\g<1>-\g<2>", texte)      # « anti- inflammatoires » coupé en fin de ligne

    @property
    def texte_conduite(self) -> str:
        return self._joindre(self.conduite)

    @property
    def texte_mecanisme(self) -> str:
        return self._joindre(self.mecanisme)


def lire_thesaurus(chemin: Path = THESAURUS) -> tuple[list[Entree], dict[str, list[str]]]:
    """Entrées du thésaurus et classes de chaque sujet (« Voir aussi »)."""
    entrees: list[Entree] = []
    classes: dict[str, list[str]] = {}
    sujet, courante, voir_aussi = None, None, None
    with pymupdf.open(chemin) as pdf:
        for pno, page in enumerate(pdf):
            for bloc in page.get_text("dict")["blocks"]:
                for ligne in bloc.get("lines", []):
                    spans = [s for s in ligne["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    texte = " ".join("".join(s["text"] for s in spans).split())
                    gras = all("Bold" in s["font"] or s["flags"] & 16 for s in spans)
                    taille, x = spans[0]["size"], spans[0]["bbox"][0]
                    if gras and taille >= 9.5 and x < 60:                     # nouveau sujet
                        sujet, courante, voir_aussi = texte, None, None
                        classes.setdefault(cle(sujet), [])
                    elif sujet and texte.startswith("Voir aussi"):
                        voir_aussi = texte.split(":", 1)[1] if ":" in texte else ""
                        classes[cle(sujet)] = [c for c in (cle(x) for x in voir_aussi.split(" - ")) if c]
                    elif voir_aussi is not None and courante is None and not gras and x < 60:
                        voir_aussi += " " + texte                              # suite de « Voir aussi »
                        classes[cle(sujet)] = [c for c in (cle(x) for x in voir_aussi.split(" - ")) if c]
                    elif gras and texte.startswith("+") and sujet:            # nouvelle entrée
                        courante = Entree(sujet, texte.lstrip("+ ").strip(), [], pno + 1)
                        entrees.append(courante)
                        voir_aussi = None
                    elif courante is not None and gras and x > 250 and not courante.niveaux:
                        courante.niveaux = niveaux_de(texte)
                    elif courante is not None and not gras and len(texte) > 1 and not texte.isdigit():
                        courante.texte.append(texte)
                        (courante.conduite if x > 250 else courante.mecanisme).append(texte)
    return entrees, classes


INDEX_SUBSTANCES = THESAURUS.parent / "thesaurus_index_substances_2023-09.pdf"


def lire_index_substances(chemin: Path = INDEX_SUBSTANCES) -> dict[str, dict]:
    """{substance: {"propre": bool, "classes": [...]}} : une substance a des interactions « en propre » (elle
    est un sujet du thésaurus) et/ou via ses classes (« Voir : classe 1 - classe 2 »)."""
    index, courante, texte = {}, None, ""

    def fermer():
        if courante is not None:
            propre = "EN PROPRE" in cle(texte)
            classes = texte.split(":", 1)[1] if ":" in texte else ""
            index[courante] = {"propre": propre, "classes": [c for c in (cle(x) for x in classes.split(" - ")) if c]}

    with pymupdf.open(chemin) as pdf:
        for page in pdf:
            for bloc in page.get_text("dict")["blocks"]:
                for ligne in bloc.get("lines", []):
                    spans = [s for s in ligne["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    t = " ".join("".join(s["text"] for s in spans).split())
                    gras = all("Bold" in s["font"] or s["flags"] & 16 for s in spans)
                    if gras and spans[0]["bbox"][0] < 35:
                        fermer()
                        courante, texte = cle(t), ""
                    elif courante is not None and not t.isdigit():
                        texte += " " + t
    fermer()
    return index


def entree_index(substance: str, index: dict[str, dict]) -> tuple[str, dict] | None:
    """Entrée de l'index pour une molécule cible, synonymes compris (« VALPROATE » -> « valproique (acide) »)."""
    from ingestion.dci_cibles import SYNONYMES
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


def specificite(e: "Entree", noms_substances: set[str]) -> int:
    """2 = substance + substance, 1 = substance + classe, 0 = classe + classe."""
    return (cle(e.sujet) in noms_substances) + (cle(e.partenaire) in noms_substances)


def interactions(a: str, b: str, entrees: list[Entree], index: dict[str, dict]) -> list[Entree]:
    """Entrées du thésaurus qui concernent la paire (a, b), dans un sens ou dans l'autre."""
    sa, sb = sujets_de(a, index), sujets_de(b, index)
    return [e for e in entrees if (cle(e.sujet) in sa and cle(e.partenaire) in sb)
            or (cle(e.sujet) in sb and cle(e.partenaire) in sa)]


def gravite(e: "Entree") -> int:
    """0 = contre-indiquée … 3 = à prendre en compte (niveau le plus grave de l'entrée)."""
    return min(NIVEAUX.index(n) for n in e.niveaux)


def interaction_retenue(a: str, b: str, entrees: list["Entree"], index: dict[str, dict]) -> tuple["Entree", list]:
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
