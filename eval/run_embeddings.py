"""Expériences : modèle d'embeddings × taille de passage, sur le jeu gold.

    python -m eval.run_embeddings                                    # 2 modèles × 3 tailles
    python -m eval.run_embeddings --modeles bge-m3 --modes section   # une seule combinaison
    python -m eval.run_embeddings --type effets_indesirables         # un type de question

Pour chaque taille de passage (`section`, `512`, `1024` : fichiers data/processed/chunks_{mode}.jsonl) :
| configuration              | retriever                                        |
|----------------------------|--------------------------------------------------|
| {mode} · bm25              | BM25 seul (référence, ne dépend pas du modèle)   |
| {mode} · {modèle} · dense  | cosinus sur les embeddings du modèle             |
| {mode} · {modèle} · hybride| fusion RRF dense + BM25 (rag.hybride)            |

Tout se fait en mémoire (pas de Qdrant) : les vecteurs sont mis en cache dans data/index/experiences/
(non versionné) ; pour bge-m3, les vecteurs déjà calculés par ingestion.build_index sont repris.

Pertinence : comme eval.metriques.est_pertinent (bonne molécule + bonne rubrique), étendue au mode 1024 où
un passage regroupe plusieurs rubriques (champ `sections`) : il est pertinent si l'une d'elles est attendue.
Les métriques comptent des passages : entre deux tailles, comparer d'abord hit@5 et MRR (« la bonne rubrique
arrive-t-elle en tête ? »), et `tokens_contexte@5` (taille du contexte donné au LLM avec 5 passages).

Sortie : eval/results/embeddings_<date>_<commit>.json (+ .csv), au format des autres benchmarks
({"meta", "configs": {nom: {"moyennes", "details", …}}}), donc affiché par la page Benchmarks.
"""
import argparse
import csv
import json
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from eval.metriques import bonne_molecule, evaluer, moyenne
from eval.run_retrieval import GOLD, RESULTATS, commit_courant, lire_questions
from rag.rubriques import SECTIONS
from rag.types import Retriever

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

RACINE = Path(__file__).resolve().parents[1]
CACHE = RACINE / "data" / "index" / "experiences"
K = 10
MODES = ["section", "512", "1024"]
NUMERO_RUBRIQUE = re.compile(r"^\d{1,2}(?:\.\d{1,2})?")


@dataclass(frozen=True)
class ModeleEmbeddings:
    """Un modèle sentence-transformers et sa façon d'encoder requêtes et passages."""
    nom: str                       # nom court, utilisé dans les configurations et les fichiers de cache
    identifiant: str               # dépôt Hugging Face
    max_seq_length: int            # au-delà, le texte est tronqué
    prefixe_requete: str = ""
    prefixe_passage: str = ""


MODELES = {
    "bge-m3": ModeleEmbeddings("bge-m3", "BAAI/bge-m3", 1024),
    # e5 : préfixes obligatoires (fiche du modèle), 512 tokens au plus
    "e5-base": ModeleEmbeddings("e5-base", "intfloat/multilingual-e5-base", 512, "query: ", "passage: "),
}


# ---------------------------------------------------------------- pertinence
def numeros_rubriques(meta: dict) -> set[str]:
    """Numéros de rubrique couverts par le passage : section_num, plus ceux de `sections` (mode 1024)."""
    numeros = {meta["section_num"]} if meta.get("section_num") else set()
    for titre in meta.get("sections") or []:
        if m := NUMERO_RUBRIQUE.match(titre):
            numeros.add(m.group())
    return numeros


def est_pertinent(meta: dict, question: dict) -> bool:
    if question.get("gold_chunk_ids"):
        return meta.get("chunk_id") in question["gold_chunk_ids"]
    if not bonne_molecule(meta, question):
        return False
    attendues = SECTIONS.get(question.get("rubrique"), {}).get(meta.get("doc_type"), [])
    return bool(numeros_rubriques(meta) & set(attendues))


# ---------------------------------------------------------------- embeddings et cache
def chemins_cache(modele: str, mode: str, dossier: Path = CACHE) -> tuple[Path, Path]:
    return dossier / f"emb_{modele}_{mode}.npy", dossier / f"emb_{modele}_{mode}.json"


def lire_cache(modele: ModeleEmbeddings, mode: str, dossier: Path = CACHE) -> dict[tuple[str, str], np.ndarray]:
    """{(chunk_id, empreinte du texte): vecteur} ; pour bge-m3, complété par le cache de build_index."""
    from ingestion import build_index

    connus: dict[tuple[str, str], np.ndarray] = {}
    if modele.identifiant == build_index.MODELE and dossier == CACHE:
        connus.update(build_index.lire_cache(mode))
    npy, infos = chemins_cache(modele.nom, mode, dossier)
    if npy.exists() and infos.exists():
        contenu = json.loads(infos.read_text(encoding="utf-8"))
        vecteurs = np.load(npy)
        if contenu.get("modele") == modele.identifiant and len(contenu["chunk_ids"]) == len(vecteurs):
            connus.update(zip(zip(contenu["chunk_ids"], contenu["empreintes"], strict=True), vecteurs, strict=True))
    return connus


def ecrire_cache(modele: ModeleEmbeddings, mode: str, chunk_ids: list[str], empreintes: list[str],
                 vecteurs: np.ndarray, dossier: Path = CACHE) -> None:
    dossier.mkdir(parents=True, exist_ok=True)
    npy, infos = chemins_cache(modele.nom, mode, dossier)
    np.save(npy, vecteurs.astype(np.float32))
    infos.write_text(json.dumps({"modele": modele.identifiant, "max_seq_length": modele.max_seq_length,
                                 "chunk_ids": chunk_ids, "empreintes": empreintes}), encoding="utf-8")


def charger_modele(modele: ModeleEmbeddings):
    """SentenceTransformer en fp16 sur GPU (fp32 sur CPU), tronqué à modele.max_seq_length."""
    import torch
    from sentence_transformers import SentenceTransformer

    device = "cuda" if torch.cuda.is_available() else "cpu"
    st = SentenceTransformer(modele.identifiant, device=device)
    if device == "cuda":
        st.half()
    st.max_seq_length = modele.max_seq_length
    return st, device


def encoder_passages(st, textes: list[str], batch_size: int = 16) -> np.ndarray:
    """Vecteurs normalisés dans l'ordre de `textes` ; lots du plus long au plus court, taille de lot divisée
    par 2 à chaque manque de mémoire GPU (comme ingestion.build_index.encoder, sans dimension fixe)."""
    import torch
    from tqdm import tqdm

    ordre = sorted(range(len(textes)), key=lambda i: -len(textes[i]))
    vecteurs: np.ndarray | None = None
    i, taille = 0, batch_size
    with tqdm(total=len(textes), desc="embeddings", unit="passage") as barre:
        while i < len(ordre):
            lot = ordre[i:i + taille]
            try:
                emb = st.encode([textes[j] for j in lot], batch_size=len(lot), normalize_embeddings=True,
                                convert_to_numpy=True, show_progress_bar=False)
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                if taille == 1:
                    raise
                taille //= 2
                barre.write(f"manque de mémoire GPU : taille de lot ramenée à {taille}")
                continue
            if vecteurs is None:
                vecteurs = np.zeros((len(textes), emb.shape[1]), dtype=np.float32)
            vecteurs[lot] = emb.astype(np.float32)
            i += len(lot)
            barre.update(len(lot))
    return vecteurs if vecteurs is not None else np.zeros((0, 0), dtype=np.float32)


def vecteurs_du_corpus(modele: ModeleEmbeddings, mode: str, chunks: list, st=None, dossier: Path = CACHE,
                       batch_size: int = 16) -> tuple[np.ndarray, dict]:
    """(matrice alignée sur `chunks`, mesures d'encodage). `st` : modèle déjà chargé (chargé sinon, au besoin)."""
    from ingestion.build_index import empreinte
    from ingestion.schema import texte_pour_embedding

    textes = [texte_pour_embedding(c) for c in chunks]
    empreintes = [empreinte(t) for t in textes]
    cles = [(c.chunk_id, e) for c, e in zip(chunks, empreintes, strict=True)]
    cache = lire_cache(modele, mode, dossier)
    a_calculer = [k for k, cle in enumerate(cles) if cle not in cache]
    mesures = {"nb_passages": len(chunks), "passages_encodes": len(a_calculer), "encodage_s": 0.0}
    if a_calculer:
        if st is None:
            st, _ = charger_modele(modele)
        debut = time.perf_counter()
        nouveaux = encoder_passages(st, [modele.prefixe_passage + textes[k] for k in a_calculer], batch_size)
        mesures["encodage_s"] = round(time.perf_counter() - debut, 1)
        mesures["passages_par_s"] = round(len(a_calculer) / max(mesures["encodage_s"], 1e-6), 1)
        cache.update({cles[k]: v for k, v in zip(a_calculer, nouveaux, strict=True)})
    matrice = np.stack([cache[cle] for cle in cles]).astype(np.float32)
    if a_calculer or not chemins_cache(modele.nom, mode, dossier)[0].exists():
        ecrire_cache(modele, mode, [c.chunk_id for c in chunks], empreintes, matrice, dossier)
    mesures |= {"dimension": int(matrice.shape[1]), "taille_mo": round(matrice.nbytes / 2**20, 1)}
    return matrice, mesures


# ---------------------------------------------------------------- retrievers
def retriever_dense(chunk_ids: list[str], matrice: np.ndarray, payloads: list[dict], encodeur):
    """RetrieverDenseLocal sur une matrice donnée (au lieu du cache bge-m3 de build_index)."""
    from rag.dense_local import RetrieverDenseLocal

    r = RetrieverDenseLocal.__new__(RetrieverDenseLocal)
    r.chunk_ids, r.matrice, r.payloads, r.encodeur, r._vecteurs = chunk_ids, matrice, payloads, encodeur, {}
    return r


def encodeur_requetes(st, modele: ModeleEmbeddings):
    def encoder(texte: str) -> np.ndarray:
        return st.encode(modele.prefixe_requete + texte, normalize_embeddings=True, convert_to_numpy=True,
                         show_progress_bar=False).astype(np.float32)

    encoder("échauffement")
    return encoder


def retriever_bm25(mode: str, chunks: list) -> Retriever:
    """BM25 du mode ; l'index data/index/bm25_{mode}.pkl est construit s'il manque ou s'il est périmé."""
    from ingestion.build_index import INDEX, construire_bm25
    from rag.bm25 import RetrieverBM25

    chemin = INDEX / f"bm25_{mode}.pkl"
    try:
        r = RetrieverBM25(mode)
        if len(r.chunk_ids) == len(chunks):
            return r
    except (FileNotFoundError, ValueError):
        pass
    print(f"construction de {chemin.name} ({len(chunks)} passages)")
    INDEX.mkdir(parents=True, exist_ok=True)
    construire_bm25(chunks, chemin)
    return RetrieverBM25(mode)


# ---------------------------------------------------------------- mesure
def mesurer(retriever: Retriever, questions: list[dict], payloads: list[dict]) -> dict:
    """Métriques moyennes d'un retriever sur les questions (k = 10), globales et par type de question."""
    debut, details = time.perf_counter(), []
    for q in questions:
        nb_pertinents = sum(est_pertinent(p, q) for p in payloads)
        metas = [p.meta for p in retriever.rechercher(q["question"], None, k=K)]
        metriques = evaluer(metas, q, nb_pertinents, pertinence=est_pertinent)
        metriques["tokens_contexte@5"] = float(sum(m.get("n_tokens") or 0 for m in metas[:5]))
        details.append({"id": q["id"], "type": q.get("type"), "nb_pertinents": nb_pertinents, **metriques})
    duree = time.perf_counter() - debut

    def moyennes(lignes: list[dict]) -> dict[str, float]:
        return moyenne([{k: v for k, v in d.items() if k not in ("id", "type", "nb_pertinents")} for d in lignes])

    types = sorted({d["type"] for d in details if d["type"]})
    return {"moyennes": moyennes(details),
            "par_type": {t: moyennes([d for d in details if d["type"] == t]) for t in types},
            "secondes_par_question": duree / max(len(questions), 1),
            "details": details}


def executer(modeles: list[ModeleEmbeddings], modes: list[str], questions: list[dict],
             batch_size: int = 16) -> dict:
    from rag.corpus import charger_chunks, charger_payloads
    from rag.hybride import RetrieverHybride

    corpus = {}
    for mode in modes:
        chunks = list(charger_chunks(mode).values())
        par_id = charger_payloads(mode)
        corpus[mode] = (chunks, [par_id[c.chunk_id] for c in chunks], retriever_bm25(mode, chunks))

    configs: dict[str, dict] = {}
    for mode in modes:
        chunks, payloads, bm25 = corpus[mode]
        configs[f"{mode} · bm25"] = mesurer(bm25, questions, payloads) | {"index": {"nb_passages": len(chunks)}}

    for modele in modeles:           # un seul modèle en mémoire GPU à la fois
        st, device = charger_modele(modele)
        encodeur = encodeur_requetes(st, modele)
        for mode in modes:
            chunks, payloads, bm25 = corpus[mode]
            print(f"\n== {modele.nom} · {mode} ({len(chunks)} passages, {device})")
            matrice, index = vecteurs_du_corpus(modele, mode, chunks, st, batch_size=batch_size)
            dense = retriever_dense([c.chunk_id for c in chunks], matrice, payloads, encodeur)
            configs[f"{mode} · {modele.nom} · dense"] = mesurer(dense, questions, payloads) | {"index": index}
            dense._vecteurs.clear()   # temps comparables : l'hybride encode aussi ses requêtes
            configs[f"{mode} · {modele.nom} · hybride"] = (mesurer(RetrieverHybride(dense, bm25), questions, payloads)
                                                           | {"index": index})
        del st, encodeur
        if device == "cuda":
            import torch
            torch.cuda.empty_cache()
    ordre = sorted(configs, key=lambda nom: modes.index(nom.split(" · ")[0]))   # regroupé par taille (tri stable)
    return {"configs": {nom: configs[nom] for nom in ordre}}


# ---------------------------------------------------------------- sortie
COLONNES = ["hit@5", "recall@5", "recall@10", "mrr", "ndcg@10", "filtre_molecule@5", "tokens_contexte@5"]


def afficher(resultats: dict) -> None:
    print(f"\n{'configuration':30}" + "".join(f"{c:>19}" for c in COLONNES) + f"{'s/question':>12}")
    for nom, r in resultats["configs"].items():
        m = r["moyennes"]
        print(f"{nom:30}" + "".join(f"{m[c]:19.3f}" for c in COLONNES) + f"{r['secondes_par_question']:12.3f}")


def enregistrer(resultats: dict, meta: dict, dossier: Path = RESULTATS) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    base = dossier / f"embeddings_{datetime.now():%Y%m%d-%H%M}_{meta['commit']}"
    with open(base.with_suffix(".json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, **resultats}, f, ensure_ascii=False, indent=2)
    with open(base.with_suffix(".csv"), "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.writer(f)
        colonnes = list(next(iter(resultats["configs"].values()))["moyennes"])
        index = ["nb_passages", "dimension", "taille_mo", "encodage_s", "passages_par_s"]
        ecrivain.writerow(["configuration", *colonnes, "secondes_par_question", *index])
        for nom, r in resultats["configs"].items():
            ecrivain.writerow([nom, *(round(r["moyennes"][c], 4) for c in colonnes),
                               round(r["secondes_par_question"], 4), *(r["index"].get(c, "") for c in index)])
    return base.with_suffix(".json")


def main() -> None:
    parser = argparse.ArgumentParser(description="Comparaison de modèles d'embeddings et de tailles de passage")
    parser.add_argument("--modeles", nargs="+", default=list(MODELES), choices=list(MODELES))
    parser.add_argument("--modes", nargs="+", default=MODES, choices=MODES)
    parser.add_argument("--type", dest="type_question", help="ne garder qu'un type de question")
    parser.add_argument("--gold", type=Path, default=GOLD)
    parser.add_argument("--batch-size", type=int, default=16)
    args = parser.parse_args()

    questions = lire_questions(args.gold, args.type_question)
    print(f"{len(questions)} questions ({args.gold.name}), modèles {args.modeles}, tailles {args.modes}, k = {K}")
    resultats = executer([MODELES[m] for m in args.modeles], args.modes, questions, args.batch_size)
    afficher(resultats)
    meta = {"date": datetime.now().isoformat(timespec="seconds"), "commit": commit_courant(), "k": K,
            "mode": ", ".join(args.modes), "gold": args.gold.name, "nb_questions": len(questions),
            "type": args.type_question, "k_rrf": 60,
            "modeles": {m: {"identifiant": MODELES[m].identifiant, "max_seq_length": MODELES[m].max_seq_length,
                            "prefixes": [MODELES[m].prefixe_requete, MODELES[m].prefixe_passage]}
                        for m in args.modeles}}
    print(f"\nrésultats : {enregistrer(resultats, meta).relative_to(RACINE)}")


if __name__ == "__main__":
    main()
