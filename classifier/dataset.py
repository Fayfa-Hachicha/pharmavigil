"""Jeu d'annotation du classifieur de gravité (plan, section 9).

    python -m classifier.dataset                 # -> classifier/data/effets_a_annoter.csv

Source : les effets extraits des notices par extract_side_effects, pour toutes les molécules du corpus.
Un libellé identique (sans accents ni casse) n'est gardé qu'une fois. On tire N libellés (1 500 par défaut),
en gardant les proportions des classes données par les règles, puis on les répartit en trois lots égaux
(yosra, fayfa, anas). Le tirage est déterministe (graine fixe) : relancer le script redonne le même fichier.

Colonnes : id, effet, classe_organe, frequence, molecule, gravite_regles (règles de mots-clés,
classifier/regles.py ; « non classé » = aucune règle), gravite_llm (suggestion d'un LLM, remplie ensuite par
classifier/preannoter.py), gravite (à remplir à la main : grave / modéré / bénin), annotateur.
L'extraction est heuristique : une ligne qui n'est pas un effet indésirable (fragment de phrase, titre)
s'annote « écarter » et sera retirée avant l'entraînement.
"""
import argparse
import csv
import random
from collections import defaultdict
from pathlib import Path

from classifier.regles import GRAVITES, normaliser

SORTIE = Path(__file__).resolve().parent / "data" / "effets_a_annoter.csv"
ANNOTATEURS = ("yosra", "fayfa", "anas")
# gravite_llm_ref_1er_passage / gravite_llm_ref : annotation automatique par un modèle de langage (passage à
# l'aveugle, puis arbitrage des désaccords sur « grave »), voir docs/classifier.md ; `gravite` reste la colonne
# des humains.
COLONNES = ["id", "effet", "classe_organe", "frequence", "molecule", "gravite_regles", "gravite_llm",
            "gravite_llm_ref_1er_passage", "gravite_llm_ref", "gravite", "annotateur"]


def effets_uniques(resultats: dict[str, list]) -> list[dict]:
    """Un exemple par libellé distinct ; `resultats` = {molécule: effets (EffetIndesirable)}."""
    vus, exemples = set(), []
    for molecule, effets in resultats.items():
        for e in effets:
            cle = normaliser(e.effet)
            if cle in vus:
                continue
            vus.add(cle)
            exemples.append({"effet": e.effet, "classe_organe": e.classe_organe or "", "frequence": e.frequence,
                             "molecule": molecule, "gravite_regles": e.gravite})
    return exemples


def echantillonner(exemples: list[dict], n: int, graine: int = 0) -> list[dict]:
    """n exemples, répartis entre les classes des règles comme dans l'ensemble, mélangés."""
    alea = random.Random(graine)
    if n >= len(exemples):
        choisis = list(exemples)
    else:
        par_classe = defaultdict(list)
        for ex in exemples:
            par_classe[ex["gravite_regles"]].append(ex)
        choisis = []
        for classe in GRAVITES:
            groupe = par_classe.get(classe, [])
            choisis += alea.sample(groupe, min(len(groupe), round(n * len(groupe) / len(exemples))))
        restants = [ex for ex in exemples if ex not in choisis]
        choisis += alea.sample(restants, max(0, n - len(choisis)))
        choisis = choisis[:n]
    alea.shuffle(choisis)
    return choisis


def repartir(exemples: list[dict], annotateurs: tuple[str, ...] = ANNOTATEURS) -> list[dict]:
    """Ajoute id, annotateur (à tour de rôle : lots égaux, mêmes proportions) et la colonne à remplir."""
    return [{**ex, "id": f"G-{i:04d}", "gravite_llm": "", "gravite": "", "annotateur": annotateurs[(i - 1) % len(annotateurs)]}
            for i, ex in enumerate(exemples, start=1)]


def ecrire(lignes: list[dict], chemin: Path = SORTIE) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with open(chemin, "w", encoding="utf-8-sig", newline="") as f:     # BOM : accents lisibles dans Excel
        ecrivain = csv.DictWriter(f, fieldnames=COLONNES)
        ecrivain.writeheader()
        ecrivain.writerows(lignes)


def main() -> None:
    parser = argparse.ArgumentParser(description="Construire le jeu d'annotation du classifieur de gravité")
    parser.add_argument("--n", type=int, default=1500)
    parser.add_argument("--mode", default="section", choices=["section", "512", "1024"])
    parser.add_argument("--sortie", type=Path, default=SORTIE)
    args = parser.parse_args()

    from ingestion.dci_cibles import DCI_CIBLES, NOMS_FR
    from mcp_server.tools.extract_side_effects import extract_side_effects
    from rag.corpus import charger_payloads

    payloads = list(charger_payloads(args.mode).values())
    resultats = {cle: extract_side_effects(payloads, NOMS_FR[cle]).effets for cle in DCI_CIBLES}
    uniques = effets_uniques(resultats)
    lignes = repartir(echantillonner(uniques, args.n))
    ecrire(lignes, args.sortie)
    par_classe = defaultdict(int)
    for ligne in lignes:
        par_classe[ligne["gravite_regles"]] += 1
    print(f"{len(uniques)} libellés distincts, {len(lignes)} gardés -> {args.sortie}")
    print("pré-annotation par règles :", dict(par_classe))


if __name__ == "__main__":
    main()
