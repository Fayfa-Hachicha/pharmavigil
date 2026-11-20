"""Métriques de récupération, à pertinence binaire.

Pertinence d'un passage pour une question gold (eval/gold/questions.jsonl) :
- si la question liste des `gold_chunk_ids` : le passage est l'un d'eux ;
- sinon : le passage concerne la molécule de la question (`drug` dans `molecules`) ET se trouve dans la
  rubrique attendue (`rubrique` -> numéros de rubrique RCP / notice, voir rag.rubriques.SECTIONS).
Le second cas est le plus courant : les génériques ont souvent la même rubrique mot pour mot, et toute
rubrique « posologie » d'une spécialité au paracétamol répond à « posologie du paracétamol ».

Pour une liste de résultats (rang 1 = meilleur) et R passages pertinents dans le corpus :
- hit@k        : 1 si au moins un passage pertinent dans les k premiers ;
- precision@k  : part des k premiers qui sont pertinents ;
- recall@k     : pertinents dans les k premiers / min(k, R) (rappel plafonné : avec des dizaines de
                 passages pertinents équivalents, le rappel classique ne pourrait pas dépasser k/R) ;
- MRR          : 1 / rang du premier pertinent (0 si aucun dans la liste) ;
- nDCG@k       : gains binaires, DCG = Σ rel_i / log2(i + 1), normalisé par le DCG idéal (min(k, R) pertinents) ;
- filtre_molecule@k : part des k premiers qui concernent la bonne molécule (« précision des filtres »).
"""
import math
from collections.abc import Callable

from rag.rubriques import SECTIONS


def est_pertinent(meta: dict, question: dict) -> bool:
    if question.get("gold_chunk_ids"):
        return meta.get("chunk_id") in question["gold_chunk_ids"]
    if question["drug"] not in (meta.get("molecules") or []):
        return False
    sections = SECTIONS.get(question.get("rubrique"), {}).get(meta.get("doc_type"), [])
    return meta.get("section_num") in sections


def bonne_molecule(meta: dict, question: dict) -> bool:
    return question["drug"] in (meta.get("molecules") or [])


def hit_at(rel: list[bool], k: int) -> float:
    return float(any(rel[:k]))


def precision_at(rel: list[bool], k: int) -> float:
    return sum(rel[:k]) / k


def recall_at(rel: list[bool], k: int, nb_pertinents: int) -> float:
    if nb_pertinents == 0:
        return 0.0
    return sum(rel[:k]) / min(k, nb_pertinents)


def mrr(rel: list[bool]) -> float:
    return next((1 / rang for rang, r in enumerate(rel, start=1) if r), 0.0)


def ndcg_at(rel: list[bool], k: int, nb_pertinents: int) -> float:
    dcg = sum(1 / math.log2(i + 1) for i, r in enumerate(rel[:k], start=1) if r)
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(k, nb_pertinents) + 1))
    return dcg / ideal if ideal else 0.0


def evaluer(resultats: list[dict], question: dict, nb_pertinents: int,
            pertinence: Callable[[dict, dict], bool] = est_pertinent) -> dict[str, float]:
    """Toutes les métriques pour une question ; `resultats` = payloads dans l'ordre du retriever."""
    rel = [pertinence(m, question) for m in resultats]
    mol = [bonne_molecule(m, question) for m in resultats]
    return {
        "hit@5": hit_at(rel, 5), "hit@10": hit_at(rel, 10),
        "precision@5": precision_at(rel, 5),
        "recall@5": recall_at(rel, 5, nb_pertinents), "recall@10": recall_at(rel, 10, nb_pertinents),
        "mrr": mrr(rel[:10]), "ndcg@10": ndcg_at(rel, 10, nb_pertinents),
        "filtre_molecule@5": precision_at(mol, 5),
    }


def moyenne(lignes: list[dict[str, float]]) -> dict[str, float]:
    if not lignes:
        return {}
    return {cle: sum(ligne[cle] for ligne in lignes) / len(lignes) for cle in lignes[0]}
