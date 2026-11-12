"""
Test rapide des index : top k dense (Qdrant) et top k BM25 pour une requête, avec les mêmes filtres.
Ce n'est pas le retriever hybride du projet (fusion RRF, reranker) : seulement un contrôle de l'index.

    python -m ingestion.smoke_search "posologie du paracétamol chez l'adulte"
    python -m ingestion.smoke_search "effets indésirables" --dci apixaban --source EMA --doc-type rcp --k 5
"""
import argparse

import numpy as np
from unidecode import unidecode

from ingestion.build_index import (
    PROCESSED,
    charger_bm25,
    charger_modele,
    client_qdrant,
    nom_collection,
    qdrant_disponible,
    tokeniser_bm25,
)
from ingestion.dci_cibles import cibles_de
from ingestion.schema import lire_jsonl


def normaliser_dci(valeur: str) -> str:
    """Majuscules sans accents, espaces réduits : « Paracétamol » -> « PARACETAMOL »."""
    return " ".join(unidecode(valeur).upper().split())


def filtres(dci: str | None, source: str | None, doc_type: str | None) -> dict[str, str]:
    """{champ du payload: valeur}.

    --dci est normalisé (casse, accents, espaces) puis rapporté à une molécule cible par mot entier,
    synonymes compris (« chlorhydrate de tramadol » -> TRAMADOL, « acide valproïque » -> VALPROATE) : le
    filtre porte alors sur le champ molecules. Sinon, filtre exact sur dci.
    """
    f = {}
    if dci:
        cle = normaliser_dci(dci)
        cibles = cibles_de(cle)
        if cibles:
            f["molecules"] = cibles[0]
        else:
            f["dci"] = cle
    if source:
        f["source"] = source
    if doc_type:
        f["doc_type"] = doc_type
    return f


def correspond(payload: dict, f: dict[str, str]) -> bool:
    for champ, valeur in f.items():
        v = payload.get(champ)
        if not (valeur in v if isinstance(v, list) else v == valeur):
            return False
    return True


def filtre_qdrant(f: dict[str, str]):
    from qdrant_client import models
    if not f:
        return None
    return models.Filter(must=[models.FieldCondition(key=k, match=models.MatchValue(value=v)) for k, v in f.items()])


def afficher(rang: int, score: float, p: dict) -> None:
    texte = " ".join(p["text"].split())[:150]
    print(f"{rang:>2}. {score:7.3f}  {p['dci'][:28]:28} {p['source']:4} {p['doc_type']:6} "
          f"§{p.get('section_num') or '-':5} p.{p.get('page') or '-':<4} {p['drug_name'][:40]}")
    print(f"    {p['url']}")
    print(f"    « {texte} »")


def main() -> None:
    parser = argparse.ArgumentParser(description="Test rapide des index dense (Qdrant) et BM25")
    parser.add_argument("requete")
    parser.add_argument("--mode", default="section", choices=["section", "512", "1024"])
    parser.add_argument("--dci", help="molécule cible (ex. PARACETAMOL) ou DCI exacte")
    parser.add_argument("--source", choices=["ANSM", "EMA"])
    parser.add_argument("--doc-type", choices=["rcp", "notice"])
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()

    f = filtres(args.dci, args.source, args.doc_type)
    print(f"requête : « {args.requete} » | mode {args.mode} | filtres : {f or 'aucun'}")

    # dense
    if not qdrant_disponible():
        raise SystemExit("Qdrant ne répond pas : docker compose up -d qdrant")
    modele, _ = charger_modele()
    vecteur = modele.encode(args.requete, normalize_embeddings=True, convert_to_numpy=True).astype(np.float32)
    reponse = client_qdrant().query_points(nom_collection(args.mode), query=vecteur.tolist(),
                                           query_filter=filtre_qdrant(f), limit=args.k, with_payload=True)
    print(f"\n=== dense (Qdrant {nom_collection(args.mode)}, cosinus)")
    for rang, point in enumerate(reponse.points, start=1):
        afficher(rang, point.score, point.payload)

    # BM25 (filtre appliqué après coup)
    index = charger_bm25(args.mode)
    scores = index["bm25"].get_scores(tokeniser_bm25(args.requete))
    from ingestion.build_index import payload
    passages = {c.chunk_id: c for c in lire_jsonl(PROCESSED / f"chunks_{args.mode}.jsonl")}
    print(f"\n=== BM25 (tokens : {tokeniser_bm25(args.requete)})")
    rang = 0
    for i in np.argsort(-scores):
        p = payload(passages[index["chunk_ids"][i]])
        if correspond(p, f):
            rang += 1
            afficher(rang, float(scores[i]), p)
            if rang == args.k:
                break


if __name__ == "__main__":
    main()
