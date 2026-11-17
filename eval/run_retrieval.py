"""Benchmark de récupération sur le jeu gold (questions répondables).

    python -m eval.run_retrieval                              # toutes les configurations
    python -m eval.run_retrieval --configs bm25 hybride       # quelques-unes
    python -m eval.run_retrieval --type info_generale         # un type de question

Configurations comparées (10 passages par question) :
| nom                     | retriever | filtres                                                       |
|-------------------------|-----------|---------------------------------------------------------------|
| bm25                    | BM25      | aucun                                                         |
| dense                   | dense     | aucun                                                         |
| hybride                 | RRF       | aucun                                                         |
| hybride+reranker        | RRF, puis cross-encoder sur 30 candidats (rag.reranker) ; à demander avec |
|                         | --configs (lent sans GPU), absent du lancement par défaut                 |
| hybride+molecule        | RRF       | molécule de la question                                       |
| hybride+molecule+rubrique | RRF     | molécule + rubrique (une recherche RCP + une notice), comme   |
|                         |           | l'agent quand le router trouve la bonne rubrique (« oracle ») |

Sortie : tableau dans le terminal, et eval/results/retrieval_<date>_<commit>.json (configuration, détail
par question, moyennes) + .csv (moyennes) ; métriques : voir eval/metriques.py.
"""
import argparse
import csv
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

from eval.metriques import est_pertinent, evaluer, moyenne
from rag.rubriques import rechercher_par_rubrique
from rag.types import Retriever

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")   # sinon avertissement au lancement de git

RACINE = Path(__file__).resolve().parents[1]
GOLD = RACINE / "eval" / "gold" / "questions.jsonl"
RESULTATS = RACINE / "eval" / "results"
K = 10
CONFIGS = ["bm25", "dense", "hybride", "hybride+molecule", "hybride+molecule+rubrique"]
CONFIGS_OPTIONNELLES = ["hybride+reranker"]


def lire_questions(chemin: Path = GOLD, type_question: str | None = None) -> list[dict]:
    with open(chemin, encoding="utf-8") as f:
        questions = [json.loads(ligne) for ligne in f if ligne.strip()]
    return [q for q in questions if q.get("answerable", True) and type_question in (None, q.get("type"))]


def rechercher(config: str, retrievers: dict[str, Retriever], question: dict) -> list[dict]:
    texte = question["question"]
    if config in ("bm25", "dense", "hybride", "hybride+reranker"):
        passages = retrievers[config].rechercher(texte, None, k=K)
    elif config == "hybride+molecule":
        passages = retrievers["hybride"].rechercher(texte, {"molecules": question["drug"]}, k=K)
    elif config == "hybride+molecule+rubrique":
        passages = rechercher_par_rubrique(retrievers["hybride"], texte, {"molecules": question["drug"]},
                                           question["rubrique"], K)
    else:
        raise ValueError(f"configuration inconnue : {config}")
    return [p.meta for p in passages]


def compter_pertinents(questions: list[dict], payloads: list[dict]) -> dict[str, int]:
    return {q["id"]: sum(est_pertinent(p, q) for p in payloads) for q in questions}


def commit_courant() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=RACINE, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "inconnu"


def executer(configs: list[str], questions: list[dict], retrievers: dict[str, Retriever],
             payloads: list[dict]) -> dict:
    nb_pertinents = compter_pertinents(questions, payloads)
    sans_reponse = [q["id"] for q in questions if nb_pertinents[q["id"]] == 0]
    if sans_reponse:
        print(f"ATTENTION : aucun passage pertinent dans le corpus pour {sans_reponse}")
    resultats = {"configs": {}}
    for config in configs:
        for r in retrievers.values():   # temps comparables : chaque configuration encode ses requêtes
            if hasattr(r, "_vecteurs"):
                r._vecteurs.clear()
        debut, details = time.time(), []
        for q in questions:
            metriques = evaluer(rechercher(config, retrievers, q), q, nb_pertinents[q["id"]])
            details.append({"id": q["id"], "nb_pertinents": nb_pertinents[q["id"]], **metriques})
        resultats["configs"][config] = {
            "moyennes": moyenne([{k: v for k, v in d.items() if k not in ("id", "nb_pertinents")} for d in details]),
            "secondes_par_question": (time.time() - debut) / max(len(questions), 1),
            "details": details,
        }
    return resultats


def afficher(resultats: dict) -> None:
    colonnes = ["hit@5", "recall@5", "recall@10", "precision@5", "mrr", "ndcg@10", "filtre_molecule@5"]
    print(f"\n{'configuration':27}" + "".join(f"{c:>12}" for c in colonnes) + f"{'s/question':>12}")
    for nom, r in resultats["configs"].items():
        m = r["moyennes"]
        print(f"{nom:27}" + "".join(f"{m[c]:12.3f}" for c in colonnes) + f"{r['secondes_par_question']:12.2f}")


def enregistrer(resultats: dict, meta: dict) -> Path:
    RESULTATS.mkdir(parents=True, exist_ok=True)
    base = RESULTATS / f"retrieval_{datetime.now():%Y%m%d-%H%M}_{meta['commit']}"
    with open(base.with_suffix(".json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, **resultats}, f, ensure_ascii=False, indent=2)
    with open(base.with_suffix(".csv"), "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.writer(f)
        colonnes = list(next(iter(resultats["configs"].values()))["moyennes"])
        ecrivain.writerow(["configuration", *colonnes, "secondes_par_question"])
        for nom, r in resultats["configs"].items():
            ecrivain.writerow([nom, *(round(r["moyennes"][c], 4) for c in colonnes),
                               round(r["secondes_par_question"], 3)])
    return base.with_suffix(".json")


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark de récupération sur le jeu gold")
    parser.add_argument("--configs", nargs="+", default=CONFIGS, choices=CONFIGS + CONFIGS_OPTIONNELLES)
    parser.add_argument("--type", dest="type_question", help="ne garder qu'un type de question")
    parser.add_argument("--mode", default="section", choices=["section", "512", "1024"])
    parser.add_argument("--gold", type=Path, default=GOLD)
    args = parser.parse_args()

    from rag.bm25 import RetrieverBM25
    from rag.corpus import charger_payloads
    from rag.dense_local import RetrieverDenseLocal
    from rag.hybride import RetrieverHybride

    questions = lire_questions(args.gold, args.type_question)
    print(f"{len(questions)} questions ({args.gold.name}), mode {args.mode}, k = {K}")
    bm25 = RetrieverBM25(args.mode)
    besoin_dense = any(c != "bm25" for c in args.configs)
    dense = RetrieverDenseLocal(args.mode) if besoin_dense else None
    retrievers = {"bm25": bm25, "dense": dense, "hybride": RetrieverHybride(dense, bm25) if dense else None}
    if "hybride+reranker" in args.configs:
        from rag.reranker import MODELE as MODELE_RERANKER
        from rag.reranker import RetrieverRerank
        retrievers["hybride+reranker"] = RetrieverRerank(retrievers["hybride"])

    resultats = executer(args.configs, questions, retrievers, list(charger_payloads(args.mode).values()))
    afficher(resultats)
    meta = {"date": datetime.now().isoformat(timespec="seconds"), "commit": commit_courant(), "k": K,
            "mode": args.mode, "gold": args.gold.name, "nb_questions": len(questions),
            "type": args.type_question, "modele_embeddings": "BAAI/bge-m3", "k_rrf": 60}
    if "hybride+reranker" in args.configs:
        meta |= {"reranker": MODELE_RERANKER, "k_candidats_reranker": retrievers["hybride+reranker"].k_candidats}
    print(f"\nrésultats : {enregistrer(resultats, meta).relative_to(RACINE)}")


if __name__ == "__main__":
    main()
