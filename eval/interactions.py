"""
Mesure de la récupération des interactions médicamenteuses (dense bge-m3 et BM25) sur un index.

    python -m eval.interactions --index section --out eval/interactions_baseline.json [--avec-test]
    python -m eval.interactions --motifs          # affiche seulement les motifs de chaque paire

Paires : eval/interaction_pairs.json (construites depuis le thésaurus ANSM, validées à la main ; les paires
« non » sont déjà retirées, les paires « negatif » sans interaction ne sont pas notées). Requête :
« interaction {a} {b} ».

Passage pertinent pour (A, B), côté A : passage d'une spécialité contenant A (champ molecules), dans une
rubrique 4.3, 4.4 ou 4.5, qui nomme B selon les motifs de B pour cette paire ; côté B : l'inverse. La
pertinence est définie par des règles (pas par des identifiants) pour comparer deux découpages.

Motifs de B pour la paire : nom de B, noms des classes de B qui figurent dans les entrées du thésaurus pour
cette paire (« ANTICOAGULANTS ORAUX + ANTI-INFLAMMATOIRES NON STÉROÏDIENS »), plus deux tables explicites
hors thésaurus : ABREVIATIONS (sigles usuels de ces classes) et TERMES_RCP (termes demandés lors de la revue).

Rang du meilleur passage pertinent : sans filtre (les deux côtés), côté A et côté B (sans filtre). Métriques
sur un groupe de paires : Recall@5, Recall@10, MRR. Un côté sans aucun passage pertinent dans le corpus (les
documents de A ne citent pas B) est exclu des métriques de ce côté et listé dans « couverture_manquante » ;
« n » donne le nombre de côtés évalués sur le total du groupe. Le « sans filtre » porte sur toutes les paires.
Dense : cosinus exact sur les vecteurs du cache (comme
Qdrant), BM25 : index sauvegardé. Seules les paires de réglage sont affichées, sauf avec --avec-test.
"""
import argparse
import json
import re
from functools import cache
from pathlib import Path

import numpy as np

from eval.thesaurus import cle, interactions, lire_index_substances, lire_thesaurus, sujets_de
from ingestion.dci_cibles import cibles_de

ROOT = Path(__file__).resolve().parents[1]
PAIRES = ROOT / "eval" / "interaction_pairs.json"
SECTIONS = {"4.3", "4.4", "4.5"}
# Sigles usuels des classes du thésaurus (hors thésaurus, écrits tels quels dans les RCP)
ABREVIATIONS = {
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
K = (5, 10)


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


@cache
def thesaurus():
    entrees, _ = lire_thesaurus()
    return entrees, lire_index_substances()


def noms_pour(molecule: str, partenaire: str) -> list[str]:
    """Noms sous lesquels « molecule » peut être citée dans le RCP de « partenaire » pour cette interaction."""
    entrees, index = thesaurus()
    classes = sujets_de(molecule, index)
    utilises = set()
    for e in interactions(molecule, partenaire, entrees, index):
        utilises |= {cle(e.sujet), cle(e.partenaire)} & classes
    noms = {cle(molecule)}
    for classe in utilises:
        noms |= set(variantes_classe(classe))
        noms |= set(ABREVIATIONS.get(re.sub(r"\s*\([^)]*\)", "", classe).strip(), []))
    noms |= set(TERMES_RCP.get(molecule, []))
    return sorted(noms)


def motif(molecule: str, partenaire: str) -> re.Pattern:
    return re.compile("|".join(en_regex(n) for n in noms_pour(molecule, partenaire)))


def rang(scores: np.ndarray, pertinents: np.ndarray) -> int | None:
    ordre = np.argsort(-scores, kind="stable")
    trouves = np.where(pertinents[ordre])[0]
    return int(trouves[0]) + 1 if len(trouves) else None


def metriques(rangs: list[int | None], total: int | None = None) -> dict:
    """Recall@k et MRR sur les rangs évalués ; « evalues » / « total » : côtés retenus sur le groupe."""
    n = len(rangs)
    total = n if total is None else total
    if not n:
        return {**{f"recall@{k}": None for k in K}, "mrr": None, "evalues": 0, "total": total}
    return {**{f"recall@{k}": round(sum(r is not None and r <= k for r in rangs) / n, 3) for k in K},
            "mrr": round(sum(1 / r for r in rangs if r) / n, 3), "evalues": n, "total": total}


def synthese_groupe(lignes: list[dict]) -> dict:
    """Métriques d'un groupe ; côté A / côté B : seulement les côtés qui ont au moins un passage pertinent."""
    s = {}
    for nom in ("sans_filtre", "cote_a", "cote_b"):
        retenues = lignes if nom == "sans_filtre" else [r for r in lignes if r[f"pertinents_{nom}"] > 0]
        for methode in ("dense", "bm25"):
            s[f"{nom}_{methode}"] = metriques([r[f"{nom}_{methode}"] for r in retenues], total=len(lignes))
    return s


def couverture_manquante(resultats: list[dict]) -> list[dict]:
    """Côtés sans aucun passage pertinent : aucun document de « documents_de » ne cite le partenaire."""
    manque = []
    for r in resultats:
        a, b = r["paire"]
        for cote, dans, cite in (("A", a, b), ("B", b, a)):
            if r[f"pertinents_cote_{cote.lower()}"] == 0:
                manque.append({"id": r["id"], "groupe": r["groupe"], "cote": cote, "documents_de": dans,
                               "partenaire_absent": cite})
    return manque


def afficher_motifs(paires: list[dict]) -> None:
    for p in paires:
        if p["groupe"] == "negatif":
            continue
        a, b = p["molecule_a"], p["molecule_b"]
        print(f"{p['id']} {a} + {b}")
        print(f"   {a} cité comme : {' | '.join(noms_pour(a, b))}")
        print(f"   {b} cité comme : {' | '.join(noms_pour(b, a))}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Mesure de la récupération des interactions")
    parser.add_argument("--index", default="section", help="mode d'index : section, 512 ou 1024")
    parser.add_argument("--out", help="fichier JSON de résultats")
    parser.add_argument("--avec-test", action="store_true", help="afficher aussi les paires de test")
    parser.add_argument("--motifs", action="store_true", help="afficher les motifs et s'arrêter")
    args = parser.parse_args()
    paires = json.loads(PAIRES.read_text(encoding="utf-8"))["paires"]
    if args.motifs:
        afficher_motifs(paires)
        return
    if not args.out:
        parser.error("--out est obligatoire pour une mesure")

    from ingestion.build_index import charger_bm25, charger_modele, empreinte, lire_cache, tokeniser_bm25
    from ingestion.schema import lire_jsonl, texte_pour_embedding

    chunks = lire_jsonl(ROOT / "data" / "processed" / f"chunks_{args.index}.jsonl")
    cache_vecteurs = lire_cache(args.index)
    cles = [(c.chunk_id, empreinte(texte_pour_embedding(c))) for c in chunks]
    manquants = sum(k not in cache_vecteurs for k in cles)
    if manquants:
        raise SystemExit(f"{manquants} passages sans vecteur en cache : lancer build_index --mode {args.index}")
    vecteurs = np.stack([cache_vecteurs[k] for k in cles])
    bm = charger_bm25(args.index)
    position = {cid: k for k, cid in enumerate(bm["chunk_ids"])}
    vers_bm25 = np.array([position[c.chunk_id] for c in chunks])
    molecules = [cibles_de(c.dci) for c in chunks]
    textes = [cle(c.text) if c.section_num in SECTIONS else None for c in chunks]
    modele, _ = charger_modele()

    resultats = []
    for p in paires:
        if p["groupe"] == "negatif":
            continue
        a, b = p["molecule_a"], p["molecule_b"]
        requete = f"interaction {a.lower()} {b.lower()}"
        dense = vecteurs @ modele.encode(requete, normalize_embeddings=True).astype(np.float32)
        bm25 = np.asarray(bm["bm25"].get_scores(tokeniser_bm25(requete)))[vers_bm25]
        mb, ma = motif(b, a), motif(a, b)
        cote_a = np.array([t is not None and a in m and bool(mb.search(t))
                           for t, m in zip(textes, molecules, strict=True)])
        cote_b = np.array([t is not None and b in m and bool(ma.search(t))
                           for t, m in zip(textes, molecules, strict=True)])
        ligne = {"id": p["id"], "groupe": p["groupe"], "paire": [a, b], "niveau": p["niveau"], "requete": requete,
                 "pertinents_cote_a": int(cote_a.sum()), "pertinents_cote_b": int(cote_b.sum())}
        for nom, pert in [("sans_filtre", cote_a | cote_b), ("cote_a", cote_a), ("cote_b", cote_b)]:
            for methode, scores in [("dense", dense), ("bm25", bm25)]:
                ligne[f"{nom}_{methode}"] = rang(scores, pert)
        resultats.append(ligne)

    synthese = {}
    for groupe in ("reglage", "test"):
        lignes = [r for r in resultats if r["groupe"] == groupe]
        if lignes:
            synthese[groupe] = synthese_groupe(lignes)
    manque = couverture_manquante(resultats)
    Path(args.out).write_text(json.dumps({"index": args.index, "passages": len(chunks), "synthese": synthese,
                                          "couverture_manquante": manque, "paires": resultats},
                                         ensure_ascii=False, indent=1), encoding="utf-8")

    groupes = ["reglage", "test"] if args.avec_test else ["reglage"]
    for groupe in groupes:
        if groupe not in synthese:
            continue
        print(f"\n=== {groupe} ({synthese[groupe]['sans_filtre_dense']['total']} paires)")
        print(f"{'':12}" + "".join(f"  {m:>38}" for m in ("sans filtre", "côté A", "côté B")))
        for methode in ("dense", "bm25"):
            cellules = []
            for nom in ("sans_filtre", "cote_a", "cote_b"):
                s = synthese[groupe][f"{nom}_{methode}"]
                n = f"n={s['evalues']}/{s['total']}"
                cellules.append(f"R@5 {s['recall@5']:.2f} R@10 {s['recall@10']:.2f} MRR {s['mrr']:.2f} {n}"
                                if s["evalues"] else n)
            print(f"{methode:12}" + "".join(f"  {c:>38}" for c in cellules))
        for r in (x for x in resultats if x["groupe"] == groupe):
            print(f"  {r['id']} {r['paire'][0][:16]:16} + {r['paire'][1][:16]:16} "
                  f"pert. {r['pertinents_cote_a']:3}/{r['pertinents_cote_b']:3} | "
                  + " | ".join(f"{n} {r[f'{n}_dense']}/{r[f'{n}_bm25']}" for n in ("sans_filtre", "cote_a", "cote_b")))
    affiches = [m for m in manque if m["groupe"] in groupes]
    if affiches:
        print("\ncouverture manquante (côtés exclus des métriques par côté) :")
        for m in affiches:
            print(f"  {m['id']} côté {m['cote']} : aucun passage de {m['documents_de']} ne cite "
                  f"{m['partenaire_absent']}")
    if not args.avec_test:
        print("\n(paires de test calculées et enregistrées, non affichées : --avec-test pour les afficher)")


if __name__ == "__main__":
    main()
