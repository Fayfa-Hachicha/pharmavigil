"""
Calibration du seuil d'abstention sur le score du reranker (grade_evidence, `seuil_score`).

    python -m eval.calibrer_seuil [--cible-fausses-abstentions 0.05] [--gold eval/gold/questions.jsonl]

Pour chaque question du jeu gold : recherche hybride (dense + BM25, RRF) sans filtre sur la question brute,
reclassement par le cross-encoder (rag.reranker, 30 candidats), score du meilleur passage (probabilité de
pertinence entre 0 et 1). Dans l'agent, `grade_evidence` écarte les passages sous le seuil et s'abstient s'il
n'en reste aucun : il s'abstient donc quand le meilleur score est sous le seuil.

Protocole (aucune question ne sert à la fois à choisir et à mesurer) :
- partage moitié calibration / moitié test, stratifié par type de question, graine fixe ;
- seuil choisi sur la calibration : le plus haut seuil dont le taux de fausses abstentions (questions avec
  réponse dont le meilleur score est sous le seuil) reste sous la cible ;
- mesures sur le test : rappel d'abstention sur les questions hors corpus, taux de fausses abstentions par
  type de question, précision de l'abstention.

Limite : l'agent cherche avec les filtres du routeur (molécule, rubrique) et une requête reformulée pour les
interactions ; le meilleur score sous filtre peut être plus bas que sans filtre, donc les fausses abstentions
de l'agent peuvent être plus nombreuses que celles mesurées ici. Le seuil est un garde-fou avant le jugement
du LLM, pas un remplacement.

Sortie : résumé dans le terminal et eval/results/seuil_abstention_<date>_<commit>.json (scores par question).
"""
import argparse
import hashlib
import json
import random
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from eval.metriques import est_pertinent
from eval.run_retrieval import GOLD, commit_courant

RACINE = Path(__file__).resolve().parents[1]
RESULTATS = RACINE / "eval" / "results"
GRAINE = 20261215
K = 8   # passages gardés par l'agent (agent/nodes/retrieve.K_TOTAL)


def lire_toutes(chemin: Path) -> list[dict]:
    """Toutes les questions du jeu gold, non répondables comprises (eval.run_retrieval.lire_questions les écarte)."""
    return [json.loads(ligne) for ligne in chemin.read_text(encoding="utf-8").splitlines() if ligne.strip()]


def partager(questions: list[dict], graine: int = GRAINE) -> tuple[list[dict], list[dict]]:
    """Moitié calibration, moitié test, par type de question (la calibration prend la moitié arrondie au-dessus)."""
    par_type = defaultdict(list)
    for q in questions:
        par_type[q["type"]].append(q)
    calibration, test = [], []
    alea = random.Random(graine)
    for type_question in sorted(par_type):
        groupe = sorted(par_type[type_question], key=lambda q: q["id"])
        alea.shuffle(groupe)
        moitie = (len(groupe) + 1) // 2
        calibration += groupe[:moitie]
        test += groupe[moitie:]
    return calibration, test


def choisir_seuil(lignes: list[dict], cible: float) -> float | None:
    """Plus haut seuil (parmi les scores observés) dont le taux de fausses abstentions est <= cible ;
    None si aucune question avec réponse."""
    scores_rep = sorted(ligne["score_max"] for ligne in lignes if ligne["answerable"])
    if not scores_rep:
        return None
    seuil = 0.0
    for candidat in sorted({ligne["score_max"] for ligne in lignes} | {0.0}):
        if sum(s < candidat for s in scores_rep) / len(scores_rep) <= cible:
            seuil = candidat
    return seuil


def _taux(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def mesurer(lignes: list[dict], seuil: float) -> dict:
    reponse = [ligne for ligne in lignes if ligne["answerable"]]
    sans = [ligne for ligne in lignes if not ligne["answerable"]]
    abst = [ligne for ligne in lignes if ligne["score_max"] < seuil]
    par_type = {}
    for type_question in sorted({ligne["type"] for ligne in lignes}):
        groupe = [ligne for ligne in lignes if ligne["type"] == type_question]
        par_type[type_question] = {"n": len(groupe),
                                   "abstentions": sum(ligne["score_max"] < seuil for ligne in groupe)}
    return {
        "n": len(lignes),
        "rappel_abstention": _taux(sum(ligne["score_max"] < seuil for ligne in sans), len(sans)),
        "taux_fausses_abstentions": _taux(sum(ligne["score_max"] < seuil for ligne in reponse), len(reponse)),
        "precision_abstention": _taux(sum(not ligne["answerable"] for ligne in abst), len(abst)),
        "par_type": par_type,
    }


def scorer(questions: list[dict], retriever, k: int = K) -> list[dict]:
    lignes = []
    for i, q in enumerate(questions, 1):
        passages = retriever.rechercher(q["question"], None, k=k)
        meilleur = passages[0] if passages else None
        lignes.append({
            "id": q["id"], "type": q["type"], "answerable": q["answerable"],
            "score_max": round(meilleur.score, 6) if meilleur else 0.0,
            "meilleur_chunk_id": meilleur.chunk_id if meilleur else None,
            "meilleur_pertinent": bool(meilleur and q["answerable"] and est_pertinent(meilleur.meta, q)),
        })
        if i % 20 == 0:
            print(f"  {i}/{len(questions)}", flush=True)
    return lignes


def resume_scores(lignes: list[dict]) -> dict:
    """Médiane et quartiles du meilleur score par type (pour lire la séparation des groupes)."""
    sortie = {}
    for type_question in sorted({ligne["type"] for ligne in lignes}):
        s = sorted(ligne["score_max"] for ligne in lignes if ligne["type"] == type_question)
        sortie[type_question] = {"min": s[0], "q1": s[len(s) // 4], "mediane": s[len(s) // 2],
                                 "q3": s[(3 * len(s)) // 4], "max": s[-1]}
    return sortie


def main() -> None:
    parser = argparse.ArgumentParser(description="Calibration du seuil d'abstention sur le score du reranker")
    parser.add_argument("--gold", type=Path, default=GOLD)
    parser.add_argument("--mode", default="section")
    parser.add_argument("--cible-fausses-abstentions", type=float, default=0.05)
    args = parser.parse_args()

    # le reranker d'abord : le chargement du modèle dense peut passer huggingface_hub hors ligne
    from rag.reranker import MODELE, RetrieverRerank, scoreur_cross_encoder
    scoreur = scoreur_cross_encoder()
    from rag.hybride import creer_retriever
    retriever = RetrieverRerank(creer_retriever("hybride", args.mode), scoreur)

    questions = lire_toutes(args.gold)
    calibration, test = partager(questions)
    print(f"{len(questions)} questions : {len(calibration)} calibration, {len(test)} test")
    lignes = scorer(questions, retriever)
    par_id = {ligne["id"]: ligne for ligne in lignes}
    ids_cal = {q["id"] for q in calibration}
    l_cal = [par_id[q["id"]] for q in calibration]
    l_test = [par_id[q["id"]] for q in test]

    seuil = choisir_seuil(l_cal, args.cible_fausses_abstentions)
    resultat = {
        "meta": {"date": datetime.now().isoformat(timespec="seconds"), "commit": commit_courant(),
                 "gold": args.gold.name, "gold_sha256": hashlib.sha256(args.gold.read_bytes()).hexdigest()[:16],
                 "mode": args.mode, "reranker": MODELE,
                 "k_candidats_reranker": retriever.k_candidats, "k": K, "graine": GRAINE,
                 "cible_fausses_abstentions": args.cible_fausses_abstentions},
        "seuil": seuil,
        "calibration": mesurer(l_cal, seuil),
        "test": mesurer(l_test, seuil),
        "scores_par_type": resume_scores(lignes),
        "lignes": [ligne | {"partie": "calibration" if ligne["id"] in ids_cal else "test"} for ligne in lignes],
    }
    print(f"seuil retenu : {seuil}")
    for partie in ("calibration", "test"):
        m = resultat[partie]
        print(f"{partie:12s} rappel abstention {m['rappel_abstention']} · fausses abstentions "
              f"{m['taux_fausses_abstentions']} · précision {m['precision_abstention']} · {m['par_type']}")
    print(json.dumps(resultat["scores_par_type"], indent=1))
    RESULTATS.mkdir(parents=True, exist_ok=True)
    chemin = RESULTATS / f"seuil_abstention_{datetime.now():%Y%m%d-%H%M}_{resultat['meta']['commit']}.json"
    chemin.write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {chemin}")


if __name__ == "__main__":
    main()
