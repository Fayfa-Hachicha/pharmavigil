"""
Évaluation de check_interaction sur les paires validées (eval/interaction_pairs.json).

    python -m eval.check_interaction [--avec-test]

Mesures, par groupe (réglage, test, négatif, noms commerciaux) :
- niveau strict : niveau renvoyé = niveau attendu ;
- niveau compatible : niveau attendu = niveau renvoyé ou l'un des niveaux_possibles ;
- citation : page de l'entrée retenue = page attendue, et page attendue parmi les entrées citées ;
- paires négatives : « aucune trouvée » attendu ;
- cas d'erreur : nom inconnu, hors périmètre, ambigu, même substance, molécule hors corpus.

ATTENTION, mesure non indépendante : le niveau attendu des paires a été construit avec une règle voisine de
celle de l'outil (interaction_retenue, le plus grave de toutes les entrées qui relient la paire), puis validé à
la main dans le PDF, avec une surcharge (P06, eval/construire_paires.SURCHARGES : entrée spécifique IEC +
spironolactone). L'outil applique la règle « entrée la plus spécifique d'abord » (entree_retenue), qui retrouve
cette surcharge. Le score mesure donc surtout la lecture du thésaurus, la résolution des noms et
l'orchestration, pas la justesse de la règle elle-même.

Sortie : résumé dans le terminal (détail des paires de réglage, des noms commerciaux, des négatifs et des cas
d'erreur ; les paires de test seulement avec --avec-test) et eval/results/check_interaction_<date>_<commit>.json.
"""
import argparse
import json
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

from ingestion.dci_cibles import NOMS_FR
from interactions.check import AUCUNE, LIBELLES, ResultatInteraction, charger_sources, check_interaction
from interactions.noms import ErreurNom

RACINE = Path(__file__).resolve().parents[1]
PAIRES = RACINE / "eval" / "interaction_pairs.json"
RESULTATS = RACINE / "eval" / "results"

# Noms commerciaux (base publique ANSM) -> paire validée dont ils reprennent les molécules et le niveau attendu
REQUETES_MARQUES = [
    ("Advil", "Coumadine", "P01"), ("Kardégic", "Coumadine", "P02"), ("Triflucan", "Coumadine", "P03"),
    ("Zeclar", "Zocor", "P04"), ("Cordarone", "Hemigoxine", "P05"), ("Triatec", "Aldactone", "P06"),
    ("Zoloft", "Tégrétol", "P12"), ("Xarelto", "Zeclar", "P15"), ("Lévothyrox", "Tégrétol", "P18"),
    ("Diamicron", "Ventoline", "P19"), ("Plavix", "Deroxat", "P23"), ("Topalgic", "Prozac", "P17"),
    ("Coversyl", "Inipomp", "P31"), ("Motilium", "Stilnox", "P32"), ("Stilnox", "Dépakine", "P33"),
    ("Zithromax", "Ventoline", "P34"),
]
# Cas d'erreur et cas particuliers : (drug_a, drug_b, résultat attendu)
CAS = [
    ("xyzzy", "warfarine", "NomInconnu"),
    ("", "warfarine", "NomInconnu"),
    ("Spasfon", "Coumadine", "HorsPerimetre"),
    ("acide", "warfarine", "NomAmbigu"),
    ("Advil", "ibuprofène", "meme_substance"),
    ("aténolol", "Cordarone", "hors_corpus"),          # aténolol : thésaurus oui, corpus non
    ("Cortancyl", "Advil", "hors_corpus"),             # prednisone : thésaurus oui, corpus non
]


def commit_courant() -> tuple[str, bool]:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                                cwd=RACINE, check=True).stdout.strip()
        modifie = bool(subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], capture_output=True,
                                      text=True, cwd=RACINE, check=True).stdout.strip())
        return commit, modifie
    except (OSError, subprocess.CalledProcessError):
        return "inconnu", False


def attendu(paire: dict) -> str:
    return AUCUNE if paire["niveau"] == "aucune" else LIBELLES[paire["niveau"]]


def ligne(groupe: str, ident: str, a: str, b: str, paire: dict, r: ResultatInteraction) -> dict:
    retenue = next((e for e in r.entrees_thesaurus if e.retenue), None)
    voulu = attendu(paire)
    return {
        "groupe": groupe, "id": ident, "drug_a": a, "drug_b": b, "paire": paire["id"],
        "molecules": [paire["molecule_a"], paire["molecule_b"]], "molecules_a": r.molecules_a,
        "molecules_b": r.molecules_b, "attendu": voulu, "niveau": r.niveau, "niveaux_possibles": r.niveaux_possibles,
        "strict": r.niveau == voulu, "compatible": voulu == r.niveau or voulu in r.niveaux_possibles,
        "source": r.source, "paire_retenue": r.paire_retenue,
        "page_attendue": paire.get("page"), "page_retenue": retenue.page if retenue else None,
        "pages_citees": sorted({e.page for e in r.entrees_thesaurus}),
        "nb_passages": len(r.passages), "message": r.message,
    }


def evaluer_paires(paires: list[dict], sources) -> list[dict]:
    lignes = []
    for p in paires:
        a, b = NOMS_FR[p["molecule_a"]], NOMS_FR[p["molecule_b"]]
        lignes.append(ligne(p["groupe"], p["id"], a, b, p, check_interaction(a, b, sources)))
    par_id = {p["id"]: p for p in paires}
    for a, b, ident in REQUETES_MARQUES:
        try:
            lignes.append(ligne("marques", f"{ident}-marques", a, b, par_id[ident], check_interaction(a, b, sources)))
        except ErreurNom as e:
            lignes.append({"groupe": "marques", "id": f"{ident}-marques", "drug_a": a, "drug_b": b,
                           "paire": ident, "attendu": attendu(par_id[ident]), "niveau": None, "strict": False,
                           "compatible": False, "erreur": f"{type(e).__name__}: {e}"})
    return lignes


def evaluer_cas(sources) -> list[dict]:
    resultats = []
    for a, b, voulu in CAS:
        d = {"drug_a": a, "drug_b": b, "attendu": voulu}
        try:
            r = check_interaction(a, b, sources)
        except ErreurNom as e:
            d |= {"obtenu": type(e).__name__, "message": str(e)}
        else:
            obtenu = ("meme_substance" if r.message and "même substance" in r.message
                      else "hors_corpus" if r.message and "Hors corpus" in r.message else r.source)
            d |= {"obtenu": obtenu, "niveau": r.niveau, "source": r.source, "message": r.message}
        d["ok"] = d["obtenu"] == voulu
        resultats.append(d)
    return resultats


def resumer(lignes: list[dict]) -> dict:
    n = len(lignes)
    positives = [x for x in lignes if x["attendu"] != AUCUNE]
    citees = [x for x in positives if x.get("page_attendue")]
    return {
        "n": n,
        "strict": sum(x["strict"] for x in lignes), "compatible": sum(x["compatible"] for x in lignes),
        "page_retenue_exacte": sum(x.get("page_retenue") == x["page_attendue"] for x in citees),
        "page_attendue_citee": sum(x["page_attendue"] in x.get("pages_citees", []) for x in citees),
        "avec_page_attendue": len(citees),
        "aucune_trouvee_a_tort": sum(x["niveau"] == AUCUNE for x in positives),
        "sources": dict(Counter(x.get("source") for x in lignes)),
        "avec_passages_rcp": sum(x.get("nb_passages", 0) > 0 for x in lignes),
        "erreurs_de_nom": sum("erreur" in x for x in lignes),
    }


def afficher(lignes: list[dict], cas: list[dict], resume: dict, avec_test: bool) -> None:
    print("Rappel : niveau attendu construit avec une règle voisine de celle de l'outil -> mesure de la lecture "
          "du thésaurus, des noms et de l'orchestration, pas une validation indépendante.\n")
    print(f"{'groupe':9} {'n':>3} {'strict':>7} {'compat.':>8} {'page ret.':>10} {'page citée':>11} {'aucune à tort':>14}")
    for groupe, s in resume.items():
        page = f"{s['page_retenue_exacte']}/{s['avec_page_attendue']}" if s["avec_page_attendue"] else "-"
        citee = f"{s['page_attendue_citee']}/{s['avec_page_attendue']}" if s["avec_page_attendue"] else "-"
        print(f"{groupe:9} {s['n']:>3} {s['strict']:>4}/{s['n']:<2} {s['compatible']:>5}/{s['n']:<2} {page:>10} "
              f"{citee:>11} {s['aucune_trouvee_a_tort']:>14}")
    for groupe in ("reglage", "test", "negatif", "marques"):
        if groupe == "test" and not avec_test:
            echecs = [x["id"] for x in lignes if x["groupe"] == "test" and not x["strict"]]
            print(f"\n[test] détail masqué (--avec-test) ; non stricts : {', '.join(echecs) or 'aucun'}")
            continue
        print(f"\n[{groupe}]")
        for x in (x for x in lignes if x["groupe"] == groupe):
            marque = "ok " if x["strict"] else ("~  " if x["compatible"] else "NON")
            detail = x.get("erreur") or (f"{x['niveau']} {x['niveaux_possibles'] or ''} ({x['source']}, "
                                         f"p. {x['page_retenue']} / attendue {x['page_attendue']})")
            print(f"  {marque} {x['id']:12} {x['drug_a']} + {x['drug_b']} : attendu {x['attendu']} ; obtenu {detail}")
    print("\n[cas d'erreur]")
    for c in cas:
        print(f"  {'ok ' if c['ok'] else 'NON'} {c['drug_a']!r} + {c['drug_b']!r} : attendu {c['attendu']}, "
              f"obtenu {c['obtenu']} — {(c.get('message') or '')[:110]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--avec-test", action="store_true", help="afficher le détail des paires de test")
    args = parser.parse_args()

    paires = json.loads(PAIRES.read_text(encoding="utf-8"))["paires"]
    sources = charger_sources()
    lignes = evaluer_paires(paires, sources)
    cas = evaluer_cas(sources)
    resume = {g: resumer([x for x in lignes if x["groupe"] == g]) for g in ("reglage", "test", "negatif", "marques")}
    resume["toutes"] = resumer([x for x in lignes if x["groupe"] != "marques"])
    resume["cas"] = {"n": len(cas), "ok": sum(c["ok"] for c in cas)}

    commit, modifie = commit_courant()
    meta = {"date": datetime.now().isoformat(timespec="seconds"), "commit": commit,
            "modifications_non_commitees": modifie, "paires": PAIRES.name, "thesaurus": sources.thesaurus.fichier,
            "avertissement": "niveau attendu construit avec une règle voisine (interaction_retenue) et validé "
                             "à la main (P06 surchargé à la revue) ; l'outil applique entree_retenue : mesure de "
                             "la lecture, des noms et de l'orchestration, pas une validation indépendante"}
    RESULTATS.mkdir(parents=True, exist_ok=True)
    sortie = RESULTATS / f"check_interaction_{datetime.now():%Y%m%d-%H%M}_{commit}.json"
    sortie.write_text(json.dumps({"meta": meta, "resume": resume, "paires": lignes, "cas": cas},
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    afficher(lignes, cas, {g: s for g, s in resume.items() if g != "cas"}, args.avec_test)
    print(f"\ncas d'erreur : {resume['cas']['ok']}/{resume['cas']['n']} -> {sortie.relative_to(RACINE)}")


if __name__ == "__main__":
    main()
