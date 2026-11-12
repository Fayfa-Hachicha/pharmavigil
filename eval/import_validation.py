"""
Relit eval/interaction_pairs_a_valider.csv après vérification manuelle dans le PDF du thésaurus et met à jour
eval/interaction_pairs.json.

    python -m eval.import_validation

- valide = « non » : la paire est retirée ; « oui » : elle est marquée validée ; vide : elle reste à valider.
- niveau_corrige (contre-indiquée, déconseillée, précaution d'emploi, à prendre en compte, aucune) remplace
  le niveau ; le commentaire est conservé.
- Vérifie qu'il reste au moins 8 paires de réglage et 16 paires de test validées ; sinon, propose des
  remplaçantes (même graine, mêmes règles) dans eval/interaction_pairs_remplacantes.csv.
- Après validation de ce fichier : python -m eval.import_validation --ajouter ajoute au jeu (JSON et CSV
  principal) les remplaçantes marquées « oui », avec leur niveau corrigé le cas échéant.
"""
import argparse
import csv
import itertools
import json
import random
from pathlib import Path

from eval.construire_paires import COLONNES, CSV, GRAINE, JSON, decrire
from eval.thesaurus import NIVEAUX, entree_index, lire_index_substances, lire_thesaurus
from ingestion.dci_cibles import DCI_CIBLES

ROOT = Path(__file__).resolve().parents[1]
REMPLACANTES = ROOT / "eval" / "interaction_pairs_remplacantes.csv"
MINIMUM = {"reglage": 8, "test": 16}
VALEURS_NIVEAU = {*NIVEAUX, "aucune"}


def lire_csv(chemin: Path) -> dict[str, dict]:
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        return {ligne["id"].strip(): ligne for ligne in csv.DictReader(f, delimiter=";")}


def appliquer(paires: list[dict], lignes: dict[str, dict]) -> tuple[list[dict], dict]:
    """Paires mises à jour et compteurs (validées, corrigées, retirées, à valider, erreurs)."""
    compte = {"validees": 0, "corrigees": 0, "retirees": 0, "a_valider": 0, "erreurs": []}
    gardees = []
    for p in paires:
        ligne = lignes.get(p["id"])
        if ligne is None:
            compte["erreurs"].append(f"{p['id']} absente du CSV")
            gardees.append(p)
            continue
        valide = (ligne.get("valide") or "").strip().lower()
        if valide == "non":
            compte["retirees"] += 1
            continue
        corrige = (ligne.get("niveau_corrige") or "").strip().lower()
        if corrige:
            if corrige not in VALEURS_NIVEAU:
                compte["erreurs"].append(f"{p['id']} : niveau_corrige « {corrige} » inconnu")
            elif corrige != p["niveau"]:
                p = {**p, "niveau": corrige, "niveau_initial": p["niveau"]}
                compte["corrigees"] += 1
        if (ligne.get("commentaire") or "").strip():
            p = {**p, "commentaire": ligne["commentaire"].strip()}
        if valide == "oui":
            p = {**p, "valide": "oui"}
            compte["validees"] += 1
        else:
            if valide:
                compte["erreurs"].append(f"{p['id']} : valide « {valide} » (attendu oui/non)")
            compte["a_valider"] += 1
        gardees.append(p)
    return gardees, compte


def proposer_remplacantes(paires: list[dict], manque: dict[str, int]) -> list[dict]:
    """Nouvelles paires du thésaurus, absentes du jeu, tirées avec la même graine."""
    entrees, _ = lire_thesaurus()
    index = lire_index_substances()
    cibles = [m for m in DCI_CIBLES if entree_index(m, index)]
    deja = {frozenset((p["molecule_a"], p["molecule_b"])) for p in paires}
    candidates = []
    for a, b in itertools.combinations(cibles, 2):
        if frozenset((a, b)) not in deja and (d := decrire(a, b, entrees, index)):
            candidates.append((a, b, d))
    alea = random.Random(GRAINE + 1)
    alea.shuffle(candidates)
    numero = max(int(p["id"][1:]) for p in paires) + 1
    propositions = []
    for groupe, n in manque.items():
        for a, b, d in candidates[:n]:
            propositions.append({"id": f"P{numero:02d}", "molecule_a": a, "molecule_b": b, "groupe": groupe,
                                 **d, "valide": ""})
            numero += 1
        candidates = candidates[n:]
    return propositions


def ajouter_remplacantes() -> None:
    """Intègre les remplaçantes validées « oui » au JSON et au CSV principal."""
    donnees = json.loads(JSON.read_text(encoding="utf-8"))
    lignes = lire_csv(REMPLACANTES)
    ajoutees = 0
    with open(CSV, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter=";")
        for ligne in lignes.values():
            if (ligne.get("valide") or "").strip().lower() != "oui":
                continue
            niveau = (ligne.get("niveau_corrige") or "").strip().lower() or ligne["niveau"]
            donnees["paires"].append({"id": ligne["id"], "molecule_a": ligne["molecule_a"],
                                      "molecule_b": ligne["molecule_b"], "groupe": ligne["groupe"],
                                      "niveau": niveau, "niveaux_thesaurus": [niveau], "fichier": ligne["fichier"],
                                      "page": int(ligne["page"]) if ligne["page"] else None, "entree": None,
                                      "extrait": ligne["extrait"], "valide": "oui"})
            w.writerow([ligne[c] for c in COLONNES])
            ajoutees += 1
    JSON.write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{ajoutees} remplaçantes validées ajoutées")


def main() -> None:
    parser = argparse.ArgumentParser(description="Import de la validation manuelle des paires")
    parser.add_argument("--ajouter", action="store_true", help="intégrer les remplaçantes validées")
    if parser.parse_args().ajouter:
        ajouter_remplacantes()
        return
    donnees = json.loads(JSON.read_text(encoding="utf-8"))
    paires, compte = appliquer(donnees["paires"], lire_csv(CSV))
    donnees["paires"] = paires
    JSON.write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"validées {compte['validees']} | niveau corrigé {compte['corrigees']} | retirées {compte['retirees']} "
          f"| encore à valider {compte['a_valider']}")
    for erreur in compte["erreurs"]:
        print("ATTENTION :", erreur)
    restantes = {g: sum(p["groupe"] == g and p.get("valide") == "oui" for p in paires) for g in ("reglage", "test", "negatif")}
    print("paires validées par groupe :", restantes)
    manque = {g: MINIMUM[g] - restantes[g] for g in MINIMUM if restantes[g] < MINIMUM[g]}
    if compte["a_valider"]:
        print("validation incomplète : compléter la colonne « valide » puis relancer")
    elif manque:
        propositions = proposer_remplacantes(paires, manque)
        with open(REMPLACANTES, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, delimiter=";")
            w.writerow([*COLONNES, "groupe"])
            for p in propositions:
                w.writerow([p["id"], p["molecule_a"], p["molecule_b"], p["niveau"], p["fichier"], p["page"],
                            p["extrait"], "", "", "", p["groupe"]])
        print(f"pas assez de paires {manque} : {len(propositions)} remplaçantes proposées dans "
              f"{REMPLACANTES.relative_to(ROOT)} : les valider, puis python -m eval.import_validation --ajouter")
        for p in propositions:
            print(f"  {p['id']} {p['groupe']:7} {p['molecule_a']} + {p['molecule_b']} : {p['niveau']} (p. {p['page']})")
    else:
        print("jeu complet : au moins 8 paires de réglage et 16 paires de test validées")


if __name__ == "__main__":
    main()
