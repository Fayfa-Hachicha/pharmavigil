"""Pré-annotation de la gravité par un LLM (plan, section 9), dans la colonne `gravite_llm` du jeu d'annotation.

    python -m classifier.preannoter                    # complète classifier/data/effets_a_annoter.csv
    python -m classifier.preannoter --limite 50        # essai sur les 50 premières lignes sans suggestion

Le LLM reçoit les libellés par lots (id, effet, classe d'organe) et répond pour chacun : grave / modéré /
bénin, ou « écarter » si la ligne n'est pas un effet indésirable (fragment de phrase, titre). C'est une
suggestion : chaque annotateur relit ses 500 lignes et remplit la colonne `gravite`, qui seule sert à
l'entraînement. La colonne `gravite_llm` sert aussi de baseline « zero-shot LLM » (classifier/evaluer.py).

Le fichier est réécrit après chaque lot : un lancement interrompu (quota du fournisseur) reprend où il
s'était arrêté, et la colonne `gravite` déjà remplie n'est jamais modifiée. Clés : GROQ_API_KEY, ou
GROQ_API_KEY_1, _2… utilisées à tour de rôle (le quota par minute est par clé).
"""
import argparse
import csv
import itertools
import os
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from classifier.dataset import COLONNES, SORTIE

CLASSES_LLM = ("grave", "modéré", "bénin", "écarter")

SYSTEME = """Tu aides à annoter un jeu de données de pharmacovigilance. On te donne des libellés d'effets \
indésirables extraits automatiquement de notices de médicaments (RCP et notices françaises), avec parfois la \
classe de système d'organes. Classe chaque libellé selon sa gravité clinique intrinsèque, sans tenir compte \
de sa fréquence ni du médicament :

- "grave" : peut engager le pronostic vital, laisser des séquelles, ou impose l'arrêt du traitement ou une \
prise en charge urgente ou une hospitalisation (anaphylaxie, syndrome de Stevens-Johnson, agranulocytose, \
insuffisance hépatique ou rénale, hémorragie, convulsions, torsades de pointes, idées suicidaires…) ;
- "modéré" : demande en général un avis médical ou une surveillance, sans urgence vitale (anomalies \
biologiques, éruption cutanée, urticaire, hypotension, palpitations, confusion, dépression, infection \
localisée…) ;
- "bénin" : gênant mais sans danger, le plus souvent transitoire (nausées, céphalées, somnolence, bouche \
sèche, prurit, constipation, fatigue…) ;
- "écarter" : la ligne n'est pas un effet indésirable (fragment de phrase, titre de rubrique, consigne, \
nom de médicament, texte tronqué incompréhensible).

Un qualificatif explicite (« sévère », « grave », « fatal ») rend l'effet grave. En cas d'hésitation entre \
deux classes, choisis la plus grave. Réponds pour chaque id reçu, une seule fois."""


class Annotation(BaseModel):
    id: str
    gravite: Literal["grave", "modéré", "bénin", "écarter"]


class Annotations(BaseModel):
    annotations: list[Annotation]


def lire(chemin: Path = SORTIE) -> list[dict]:
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        return [{c: ligne.get(c) or "" for c in COLONNES} for ligne in csv.DictReader(f)]


def ecrire(lignes: list[dict], chemin: Path = SORTIE) -> None:
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:
        ecrivain = csv.DictWriter(f, fieldnames=COLONNES)
        ecrivain.writeheader()
        ecrivain.writerows(lignes)


def message_du_lot(lot: list[dict]) -> str:
    return "\n".join(f"{ligne['id']} | {ligne['effet']}" + (f" | {ligne['classe_organe']}" if ligne["classe_organe"] else "")
                     for ligne in lot)


def annoter_lot(llm, lot: list[dict]) -> dict[str, str]:
    """{id: classe} pour les lignes du lot ; un id inconnu ou répété dans la réponse est ignoré."""
    attendus = {ligne["id"] for ligne in lot}
    reponse = llm.structurer(SYSTEME, message_du_lot(lot), Annotations)
    resultat: dict[str, str] = {}
    for a in reponse.annotations:
        if a.id in attendus:
            resultat.setdefault(a.id, a.gravite)
    return resultat


def preannoter(lignes: list[dict], llm, taille_lot: int = 25, limite: int | None = None, apres_lot=None,
               essais: int = 2) -> int:
    """Remplit `gravite_llm` des lignes qui ne l'ont pas ; renvoie le nombre de lignes annotées.

    `apres_lot()` est appelé après chaque lot (sauvegarde). Un lot incomplet est redemandé pour les lignes
    manquantes (`essais` fois au plus)."""
    a_faire = [ligne for ligne in lignes if not ligne["gravite_llm"]][:limite]
    faits = 0
    for debut in range(0, len(a_faire), taille_lot):
        lot = a_faire[debut:debut + taille_lot]
        for _ in range(essais):
            reponses = annoter_lot(llm, lot)
            for ligne in lot:
                if ligne["id"] in reponses:
                    ligne["gravite_llm"] = reponses[ligne["id"]]
                    faits += 1
            lot = [ligne for ligne in lot if not ligne["gravite_llm"]]
            if not lot:
                break
        if apres_lot:
            apres_lot()
    return faits


def brancher_rotation(llm, cles: list[str]) -> None:
    """Change de clé à chaque appel (voir eval.run_latency.Compteur)."""
    tour = itertools.cycle(cles)
    completions = llm.client.chat.completions
    origine = completions.create

    def create(*args, **kwargs):
        llm.client.api_key = next(tour)
        return origine(*args, **kwargs)

    completions.create = create


def main() -> None:
    parser = argparse.ArgumentParser(description="Pré-annoter la gravité des effets avec un LLM")
    parser.add_argument("--fichier", type=Path, default=SORTIE)
    parser.add_argument("--taille-lot", type=int, default=25)
    parser.add_argument("--limite", type=int, default=None, help="nombre maximal de lignes à annoter")
    parser.add_argument("--llm", help="fournisseur (défaut : PHARMAVIGIL_FOURNISSEUR, sinon groq)")
    parser.add_argument("--modele", help="modèle (défaut : PHARMAVIGIL_MODELE, sinon celui du fournisseur)")
    args = parser.parse_args()

    from agent.llm import ErreurLLM, LLMCompatibleOpenAI
    from eval.run_latency import cles_numerotees

    lignes = lire(args.fichier)
    cles = cles_numerotees()
    if cles:
        os.environ.setdefault("GROQ_API_KEY", cles[0])
    llm = LLMCompatibleOpenAI(args.llm, args.modele)
    if cles:
        brancher_rotation(llm, cles)
    restant = sum(not ligne["gravite_llm"] for ligne in lignes)
    print(f"{len(lignes)} lignes, {restant} sans suggestion ; {llm.fournisseur.nom} {llm.modele}, {max(len(cles), 1)} clé(s)")

    debut = time.perf_counter()

    def sauvegarder() -> None:
        ecrire(lignes, args.fichier)
        fait = sum(bool(ligne["gravite_llm"]) for ligne in lignes)
        print(f"  {fait}/{len(lignes)}  ({time.perf_counter() - debut:.0f} s)", flush=True)

    try:
        preannoter(lignes, llm, args.taille_lot, args.limite, sauvegarder)
    except ErreurLLM as e:
        ecrire(lignes, args.fichier)
        raise SystemExit(f"interrompu ({e}) : relancer la commande pour reprendre") from e
    compte = {c: sum(ligne["gravite_llm"] == c for ligne in lignes) for c in CLASSES_LLM}
    print(f"suggestions du LLM : {compte} -> {args.fichier}")


if __name__ == "__main__":
    main()
