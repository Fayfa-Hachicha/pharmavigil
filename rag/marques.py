"""Noms commerciaux du corpus : « LIXIANA » -> [« EDOXABAN »], lu dans les notices indexées.

Le LLM peut se tromper de substance pour un nom commercial (Lixiana pris pour du dabigatran : la réponse citait
alors la notice d'un autre médicament). Pour une marque du corpus, la correspondance vient donc des métadonnées.
"""
import re

from ingestion.dci_cibles import cibles_de
from ingestion.schema import normaliser_nom

_MOT = re.compile(r"[A-Z][A-Z-]{3,}")          # au moins 4 lettres : « BI PROFENID » ne donne pas « BI »


def marques_du_corpus(payloads: list[dict]) -> dict[str, list[str]]:
    """Premier mot de chaque spécialité -> molécules communes à toutes les spécialités de ce nom (DAFALGAN et
    DAFALGAN CODEINE -> paracétamol). Les génériques, qui portent le nom d'une substance, sont ignorés."""
    marques: dict[str, set[str]] = {}
    for nom, molecules in {(p["drug_name"], tuple(p.get("molecules") or [])) for p in payloads if p.get("drug_name")}:
        mot = _MOT.match(normaliser_nom(nom))
        # « AMILORIDE HYDROCHLOROTHIAZIDE TEVA » : le premier mot est une autre substance, pas une marque ;
        # « DAFALGAN CODEINE » reste une marque, car la substance nommée s'ajoute à la sienne
        if not mot or cibles_de(mot.group(0)):
            continue
        restantes = set(molecules) - set(cibles_de(normaliser_nom(nom)))
        if not restantes:
            continue
        marques[mot.group(0)] = marques.get(mot.group(0), restantes) & restantes
    return {m: sorted(v) for m, v in sorted(marques.items()) if v}


def marques_citees(question: str, marques: dict[str, list[str]]) -> dict[str, list[str]]:
    """Marques du corpus présentes, en mots entiers, dans la question (ordre de la question)."""
    return {mot: marques[mot] for mot in _MOT.findall(normaliser_nom(question)) if mot in marques}
