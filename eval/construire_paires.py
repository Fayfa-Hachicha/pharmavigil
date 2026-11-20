"""
Construit le jeu de paires d'interactions à partir du thésaurus ANSM (graine fixe, reproductible).

    python -m eval.construire_paires
Sorties : eval/interaction_pairs.json et eval/interaction_pairs_a_valider.csv (« ; », UTF-8 avec BOM).

- 30 paires de molécules de DCI_CIBLES ayant une entrée dans le thésaurus : les 6 paires de départ, puis un tirage
  par niveau pour viser 6 contre-indiquées, 8 déconseillées, 8 précautions d'emploi, 8 à prendre en compte.
  Niveau attendu = le plus grave parmi toutes les entrées qui relient la paire (eval.thesaurus.interaction_retenue),
  avec la page et l'extrait de cette entrée ; toutes les entrées sont dans entrees_thesaurus ; surcharges
  manuelles justifiées dans SURCHARGES.
- python -m eval.construire_paires --mettre-a-jour recalcule ces champs pour les paires déjà validées.
- 4 paires sans interaction : les deux molécules figurent dans l'index du thésaurus, aucune entrée ne les relie.
- Répartition : 10 paires de réglage (les 6 de départ + 4 tirées) et 20 paires de test ; les paires sans
  interaction forment un groupe à part (« negatif »).
"""
import csv
import itertools
import json
import random
from pathlib import Path

from eval.thesaurus import (
    NIVEAUX,
    THESAURUS,
    entree_index,
    gravite,
    interaction_retenue,
    lire_index_substances,
    lire_thesaurus,
)
from ingestion.dci_cibles import DCI_CIBLES

ROOT = Path(__file__).resolve().parents[1]
JSON = ROOT / "eval" / "interaction_pairs.json"
CSV = ROOT / "eval" / "interaction_pairs_a_valider.csv"
GRAINE = 20261112
DEPART = [("WARFARINE", "IBUPROFENE"), ("WARFARINE", "ACIDE ACETYLSALICYLIQUE"), ("WARFARINE", "FLUCONAZOLE"),
          ("SIMVASTATINE", "CLARITHROMYCINE"), ("AMIODARONE", "DIGOXINE"), ("SPIRONOLACTONE", "RAMIPRIL")]
CIBLE_PAR_NIVEAU = {"contre-indiquée": 6, "déconseillée": 8, "précaution d'emploi": 8, "à prendre en compte": 8}
N_REGLAGE, N_NEGATIFS = 10, 4
COLONNES = ["id", "molecule_a", "molecule_b", "niveau", "fichier", "page", "extrait", "valide", "niveau_corrige",
            "commentaire"]


# Surcharges manuelles, décidées à la revue, avec leur justification
SURCHARGES = {
    ("RAMIPRIL", "SPIRONOLACTONE"): {
        "niveau": "précaution d'emploi",
        "page": 133,                      # entrée IEC + SPIRONOLACTONE, dont on reprend page et extrait
        "note": "Niveau de l'entrée spécifique IEC + SPIRONOLACTONE (p. 133). L'entrée de classe IEC + "
                "DIURÉTIQUES ÉPARGNEURS DE POTASSIUM (p. 132) donne « déconseillée » hors insuffisance cardiaque.",
    },
}


def extrait(e) -> str:
    mots = f"{e.sujet} + {e.partenaire} : {e.extrait}".split()
    return " ".join(mots[:28]) + (" …" if len(mots) > 28 else "")


def decrire(a: str, b: str, entrees, index) -> dict | None:
    """Niveau attendu = le plus grave parmi toutes les entrées qui relient la paire (voir interaction_retenue),
    avec la page et l'extrait de cette entrée ; toutes les entrées sont listées dans entrees_thesaurus."""
    try:
        e, toutes = interaction_retenue(a, b, entrees, index)
    except ValueError:
        return None
    d = {"niveau": NIVEAUX[gravite(e)], "niveaux_thesaurus": list(e.niveaux), "fichier": THESAURUS.name,
         "page": e.page, "entree": f"{e.sujet} + {e.partenaire}", "extrait": extrait(e),
         "entrees_thesaurus": [{"entree": f"{x.sujet} + {x.partenaire}", "niveaux": x.niveaux, "page": x.page}
                               for x in sorted(toutes, key=lambda x: (gravite(x), x.page))]}
    surcharge = SURCHARGES.get((a, b)) or SURCHARGES.get((b, a))
    if surcharge:
        d["niveau_thesaurus_max"] = d["niveau"]
        d["niveau"] = surcharge["niveau"]
        choisie = next(x for x in toutes if x.page == surcharge["page"])
        d |= {"page": choisie.page, "entree": f"{choisie.sujet} + {choisie.partenaire}", "extrait": extrait(choisie)}
        d["niveaux_thesaurus"] = sorted({*d["niveaux_thesaurus"], surcharge["niveau"]}, key=NIVEAUX.index)
        d["note"] = surcharge["note"]
    return d


def mettre_a_jour() -> None:
    """Recalcule niveau, page, extrait et entrées des paires DÉJÀ validées, sans refaire le tirage ;
    réécrit le CSV en conservant les colonnes de validation (valide, niveau_corrige, commentaire)."""
    entrees, _ = lire_thesaurus()
    index = lire_index_substances()
    donnees = json.loads(JSON.read_text(encoding="utf-8"))
    with open(CSV, encoding="utf-8-sig", newline="") as f:
        validation = {ligne["id"]: ligne for ligne in csv.DictReader(f, delimiter=";")}
    changements = []
    for k, p in enumerate(donnees["paires"]):
        if p["groupe"] == "negatif":
            continue
        d = decrire(p["molecule_a"], p["molecule_b"], entrees, index)
        avant = (p["niveau"], p["page"], p.get("entree"))
        p = {key: v for key, v in p.items() if key not in {"note", "niveau_thesaurus_max"}} | d
        if avant != (p["niveau"], p["page"], p["entree"]):
            changements.append(f"{p['id']} {p['molecule_a']} + {p['molecule_b']} : {avant[0]} p.{avant[1]} "
                               f"-> {p['niveau']} p.{p['page']} ({p['entree']})")
        donnees["paires"][k] = p
    JSON.write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLONNES)
        for p in donnees["paires"]:
            v = validation.get(p["id"], {})
            w.writerow([p["id"], p["molecule_a"], p["molecule_b"], p["niveau"], p["fichier"], p["page"] or "",
                        p["extrait"], v.get("valide", ""), v.get("niveau_corrige", ""), v.get("commentaire", "")])
    print("paires modifiées :" if changements else "aucune paire modifiée")
    for c in changements:
        print("  " + c)


def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="Construction du jeu de paires d'interactions")
    parser.add_argument("--mettre-a-jour", action="store_true",
                        help="recalculer niveau/page/extrait des paires existantes sans refaire le tirage")
    if parser.parse_args().mettre_a_jour:
        mettre_a_jour()
        return
    entrees, _ = lire_thesaurus()
    index = lire_index_substances()
    cibles = [m for m in DCI_CIBLES if entree_index(m, index)]
    candidates = {}
    for a, b in itertools.combinations(cibles, 2):
        d = decrire(a, b, entrees, index)
        if d:
            candidates[(a, b)] = d
    alea = random.Random(GRAINE)

    choisies = list(DEPART)
    for p in DEPART:
        assert p in candidates or p[::-1] in candidates, f"paire de départ absente du thésaurus : {p}"
    choisies = [p if p in candidates else p[::-1] for p in choisies]
    for niveau, cible in CIBLE_PAR_NIVEAU.items():
        deja = sum(candidates[p]["niveau"] == niveau for p in choisies)
        reste = sorted(p for p, d in candidates.items() if d["niveau"] == niveau and p not in choisies)
        choisies += alea.sample(reste, min(max(cible - deja, 0), len(reste)))

    sans = sorted(p for p in itertools.combinations(cibles, 2) if p not in candidates)
    negatifs = alea.sample(sans, N_NEGATIFS)

    depart = choisies[:len(DEPART)]                     # paires de départ, dans l'ordre du thésaurus
    autres = [p for p in choisies if p not in depart]
    alea.shuffle(autres)
    reglage = set(depart) | set(autres[:N_REGLAGE - len(depart)])

    paires = []
    for k, (a, b) in enumerate(choisies + negatifs, start=1):
        d = candidates.get((a, b)) or {"niveau": "aucune", "niveaux_thesaurus": [], "fichier": THESAURUS.name,
                                       "page": None, "entree": None, "extrait": "aucune entrée dans le thésaurus"}
        groupe = "negatif" if (a, b) in negatifs else ("reglage" if (a, b) in reglage else "test")
        paires.append({"id": f"P{k:02d}", "molecule_a": a, "molecule_b": b, "groupe": groupe, **d, "valide": ""})

    JSON.write_text(json.dumps({"graine": GRAINE, "source": THESAURUS.name, "paires": paires}, ensure_ascii=False,
                               indent=1), encoding="utf-8")
    with open(CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(COLONNES)
        for p in paires:
            w.writerow([p["id"], p["molecule_a"], p["molecule_b"], p["niveau"], p["fichier"], p["page"] or "",
                        p["extrait"], "", "", ""])
    print(f"{len(paires)} paires -> {JSON.relative_to(ROOT)} et {CSV.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
