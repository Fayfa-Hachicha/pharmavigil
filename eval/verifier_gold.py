"""Vérifie que les questions gold « effets indésirables » ont une preuve dans le corpus.

    python -m eval.verifier_gold                 # tableau + code de sortie 1 si une question est sans preuve

Pour chaque question : nombre de passages de la bonne molécule dans la rubrique attendue (RCP 4.8, notice 4)
et, quand la question vise un effet précis (« la metformine peut-elle provoquer une acidose lactique ? »),
nombre de ces passages qui contiennent l'un des `termes_preuve` de la question (minuscules sans accents,
recherche par sous-chaîne). Une question sans passage, ou dont aucun passage ne contient ses termes, n'est
pas répondable à partir du corpus : elle doit être corrigée ou marquée `answerable: false`.
"""
import argparse
import json
from pathlib import Path

from unidecode import unidecode

from eval.metriques import est_pertinent
from eval.run_retrieval import GOLD


def contient(texte: str, termes: list[str]) -> bool:
    plie = unidecode(texte).lower()
    return any(unidecode(t).lower() in plie for t in termes)


def verifier(question: dict, payloads: list[dict]) -> dict:
    """{"passages": pertinents par la rubrique, "avec_preuve": ceux qui contiennent un terme (None sans termes)}."""
    pertinents = [p for p in payloads if est_pertinent(p, question)]
    termes = question.get("termes_preuve") or []
    avec = sum(contient(p["text"], termes) for p in pertinents) if termes else None
    return {"id": question["id"], "passages": len(pertinents), "avec_preuve": avec,
            "ok": bool(pertinents) and avec != 0}


def main() -> None:
    parser = argparse.ArgumentParser(description="Preuves des questions gold dans le corpus")
    parser.add_argument("--gold", type=Path, default=GOLD)
    parser.add_argument("--type", dest="type_question", default="effets_indesirables")
    parser.add_argument("--mode", default="section", choices=["section", "512", "1024"])
    args = parser.parse_args()

    from rag.corpus import charger_payloads

    payloads = list(charger_payloads(args.mode).values())
    with open(args.gold, encoding="utf-8") as f:
        questions = [json.loads(ligne) for ligne in f if ligne.strip()]
    questions = [q for q in questions if q.get("type") == args.type_question and q.get("answerable", True)]
    resultats = [verifier(q, payloads) for q in questions]
    for q, r in zip(questions, resultats, strict=True):
        preuve = "—" if r["avec_preuve"] is None else str(r["avec_preuve"])
        print(f"{r['id']}  {q['drug']:18} passages {r['passages']:3}  avec preuve {preuve:>3}  {'' if r['ok'] else '<== SANS PREUVE'}")
    sans = [r["id"] for r in resultats if not r["ok"]]
    cibles = sum(r["avec_preuve"] is not None for r in resultats)
    print(f"\n{len(resultats)} questions, {cibles} avec termes de preuve, {len(sans)} sans preuve {sans or ''}")
    raise SystemExit(1 if sans else 0)


if __name__ == "__main__":
    main()
