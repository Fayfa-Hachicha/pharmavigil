"""Noms sous lesquels une molécule est citée dans un RCP : son nom, ses synonymes et les noms de ses classes.

Partagé par l'outil check_interaction (repérage des mentions dans les rubriques 4.5) et par l'évaluation
de la récupération (eval/interactions.py). Les noms sont normalisés comme `cle` (majuscules sans accents) et
transformés en motifs tolérants (pluriel facultatif, espaces ou tirets) par `en_regex`.
"""
import re

from ingestion.dci_cibles import DCI_CIBLES, NOMS_FR, SYNONYMES
from ingestion.thesaurus import cle

# Sigles usuels des classes du thésaurus (hors thésaurus, écrits tels quels dans les RCP)
SIGLES_CLASSES = {
    "ANTI-INFLAMMATOIRES NON STEROIDIENS": ["AINS"],
    "ANTIVITAMINES K": ["AVK"],
    "INHIBITEURS DE L'ENZYME DE CONVERSION": ["IEC"],
    "INHIBITEURS SELECTIFS DE LA RECAPTURE DE LA SEROTONINE": ["ISRS"],
    "ANTAGONISTES DES RECEPTEURS DE L'ANGIOTENSINE II": ["ARA II"],
}
# Termes de RCP demandés à la revue, qui ne sont pas des noms de classe du thésaurus
TERMES_RCP = {
    "SPIRONOLACTONE": ["ANTAGONISTES DE L'ALDOSTERONE"],
    "DIGOXINE": ["DIGITALIQUES"],
    "FLUCONAZOLE": ["AZOLES", "ANTIFONGIQUES AZOLES"],
}


def variantes_classe(nom: str) -> list[str]:
    """« MACROLIDES (SAUF SPIRAMYCINE) » -> [MACROLIDES] ; « … REDUCTASE (STATINES) » -> [… REDUCTASE, STATINES]."""
    parenthese = re.search(r"\(([^)]*)\)", nom)
    base = re.sub(r"\s*\([^)]*\)", "", nom).strip()
    noms = [base]
    if parenthese and not re.match(r"(SAUF|Y COMPRIS|ET|SEULS|VOIE|VOIES)\b", parenthese.group(1)):
        noms.append(parenthese.group(1).strip())
    return [n for n in noms if n]


def en_regex(nom: str) -> str:
    """Nom normalisé (cle) -> motif : pluriel facultatif, espaces souples."""
    mots = []
    for mot in nom.split():
        echappe = re.escape(mot)
        if mot.endswith("X"):                   # « ORAUX » : pluriel en -X, gardé tel quel
            mots.append(echappe)
        elif len(mot) > 3 and mot.endswith("S"):
            mots.append(echappe[:-1] + "S?")
        else:
            mots.append(echappe + "S?")
    return r"\b" + r"[\s-]+".join(mots) + r"\b"


def noms_directs(molecule: str) -> list[str]:
    """La molécule elle-même : clé, synonymes, nom français et nom anglais (RCP de l'EMA)."""
    noms = [molecule, *SYNONYMES.get(molecule, []), NOMS_FR.get(molecule, molecule), DCI_CIBLES.get(molecule, "")]
    return sorted({cle(n) for n in noms if n})


def noms_de_classes(molecule: str, classes: list[str]) -> list[str]:
    """Les classes de la molécule (index du thésaurus), leurs variantes, sigles et termes de RCP."""
    noms = set()
    for classe in classes:
        noms |= set(variantes_classe(classe))
        noms |= set(SIGLES_CLASSES.get(re.sub(r"\s*\([^)]*\)", "", classe).strip(), []))
    noms |= set(TERMES_RCP.get(molecule, []))
    return sorted(noms - set(noms_directs(molecule)))


def motif(noms: list[str]) -> re.Pattern | None:
    return re.compile("|".join(en_regex(n) for n in noms)) if noms else None
