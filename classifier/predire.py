"""Gravité d'une liste d'effets : modèle fine-tuné quand il existe, règles de mots-clés sinon.

Utilisé par extract_side_effects (outil MCP et API) :

    classifieur = charger_classifieur()                 # None tant qu'aucun modèle valable n'est entraîné
    gravites = graduer(effets, classifieur)             # [(gravité, "regles" | "classifieur"), …]

Quel modèle est accepté : classifier/model/ doit contenir metriques.json avec `etiquettes` = « gravite »
(annotation humaine) ou « gravite_llm_ref » (annotation automatique par un modèle de langage, documentée
dans docs/classifier.md, en attendant la relecture humaine). Un modèle entraîné avant le renommage de cette
colonne (ancien nom dans ANCIENS_NOMS) reste accepté. Un modèle d'essai entraîné sur les suggestions du LLM
(`--etiquettes gravite_llm`) est refusé, sauf avec PHARMAVIGIL_CLASSIFIEUR=essai. PHARMAVIGIL_CLASSIFIEUR=0
désactive le modèle ; PHARMAVIGIL_CLASSIFIEUR_DOSSIER change le dossier.

Combinaison avec les règles : un effet que les règles disent « grave » le reste (elles sont précises sur
cette classe, et se tromper vers « bénin » sur un effet grave est l'erreur la plus coûteuse) ; pour tout le
reste, y compris les « non classé », c'est le modèle qui décide.
"""
import json
import os
import sys
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from classifier.regles import Gravite, gravite_par_regles

DOSSIER = Path(__file__).resolve().parent / "model"
# [{"effet": …, "classe_organe": …}, …] -> une classe par effet
Predicteur = Callable[[list[dict]], list[str]]
ETIQUETTES_REFERENCE = ("gravite", "gravite_llm_ref")
# ancien nom de la colonne de référence -> nom actuel : metriques.json d'un modèle déjà entraîné garde l'ancien
ANCIENS_NOMS = {"gravite_claude": "gravite_llm_ref"}


def modele_utilisable(dossier: Path = DOSSIER, mode: str | None = None) -> bool:
    mode = (mode if mode is not None else os.environ.get("PHARMAVIGIL_CLASSIFIEUR", "")).strip().lower()
    if mode in ("0", "non", "off"):
        return False
    fiche = dossier / "metriques.json"
    if not fiche.is_file() or not (dossier / "config.json").is_file():
        return False
    try:
        etiquettes = json.loads(fiche.read_text(encoding="utf-8")).get("meta", {}).get("etiquettes")
    except (OSError, ValueError):
        return False
    etiquettes = ANCIENS_NOMS.get(etiquettes, etiquettes)
    return etiquettes in ETIQUETTES_REFERENCE or (mode == "essai" and etiquettes == "gravite_llm")


@lru_cache(maxsize=1)
def charger_classifieur() -> Predicteur | None:
    """Le modèle fine-tuné (chargé une seule fois), ou None s'il est absent, refusé ou illisible."""
    dossier = Path(os.environ.get("PHARMAVIGIL_CLASSIFIEUR_DOSSIER", DOSSIER))
    if not modele_utilisable(dossier):
        return None
    try:
        from classifier.train import Classifieur
        return Classifieur(dossier).predire
    except (ImportError, OSError, ValueError, RuntimeError) as e:   # torch absent, poids corrompus…
        # stderr : sur le transport stdio du serveur MCP, stdout porte le protocole
        print(f"classifieur de gravité indisponible ({type(e).__name__}) : règles de mots-clés utilisées",
              file=sys.stderr)
        return None


def graduer(effets: list[dict], classifieur: Predicteur | None = None) -> list[tuple[Gravite, str]]:
    """(gravité, méthode) pour chaque effet ({"effet", "classe_organe"}), dans l'ordre."""
    regles = [gravite_par_regles(e["effet"]) for e in effets]
    if classifieur is None:
        return [(g, "regles") for g in regles]
    a_predire = [i for i, g in enumerate(regles) if g != "grave"]
    predits = classifieur([effets[i] for i in a_predire]) if a_predire else []
    resultat: list[tuple[Gravite, str]] = [(g, "regles") for g in regles]
    for i, classe in zip(a_predire, predits, strict=True):
        resultat[i] = (classe, "classifieur")
    return resultat
