"""Jeu de 100 questions du benchmark de génération : les 50 questions interactions / non répondables, plus 25 IG
et 25 EI tirées au sort (graine fixe) dans eval/gold/questions.jsonl. Les fichiers sources ne sont pas modifiés.

    python -m eval.construire_benchmark_100            # écrit eval/gold/benchmark_100.jsonl
"""
import argparse
import json
import random
from pathlib import Path

from eval.run_generation import GOLD_COMPLEMENT, lire_gold
from eval.run_retrieval import GOLD

SORTIE = Path(__file__).resolve().parent / "gold" / "benchmark_100.jsonl"
GRAINE = 42
PAR_TYPE = {"info_generale": 25, "effets_indesirables": 25}


def construire(gold: list[dict], complement: list[dict], graine: int = GRAINE) -> list[dict]:
    """Questions du complément, puis pour chaque type de PAR_TYPE un tirage sans remise, dans l'ordre du fichier."""
    tirage = random.Random(graine)
    choisies = list(complement)
    for type_question, n in PAR_TYPE.items():
        groupe = [q for q in gold if q["type"] == type_question]
        retenues = {id(q) for q in tirage.sample(groupe, n)}
        choisies += [q for q in groupe if id(q) in retenues]
    return choisies


def main() -> None:
    parser = argparse.ArgumentParser(description="Construit eval/gold/benchmark_100.jsonl")
    parser.add_argument("--graine", type=int, default=GRAINE)
    parser.add_argument("--sortie", type=Path, default=SORTIE)
    args = parser.parse_args()
    questions = construire(lire_gold([GOLD]), lire_gold([GOLD_COMPLEMENT]), args.graine)
    with open(args.sortie, "w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(q, ensure_ascii=False) + "\n" for q in questions)
    print(f"{len(questions)} questions -> {args.sortie}")


if __name__ == "__main__":
    main()
