"""
Construction des index de recherche : vecteurs bge-m3 dans Qdrant + index lexical BM25.

Entrée : data/processed/chunks_{mode}.jsonl (produit par ingestion.rechunk)
Sorties :
  collection Qdrant pharmavigil_{mode}        un point par passage, payload = tous les champs du Chunk
  data/index/emb_{mode}.npy                   cache des embeddings (float32, normalisés)
  data/index/emb_{mode}_ids.json              chunk_id de chaque ligne de emb_{mode}.npy
  data/index/emb_{mode}_meta.json             modèle + empreinte du texte de chaque ligne (validité du cache)
  data/index/bm25_{mode}.pkl                  index BM25Okapi + chunk_id alignés, sur texte_pour_embedding

    docker compose up -d qdrant
    python -m ingestion.build_index --mode section [--limit 200] [--recreate] [--batch-size 16]

Embeddings : SentenceTransformer BAAI/bge-m3 en fp16 sur GPU (repli CPU en fp32), max_seq_length=1024,
vecteurs normalisés, calculés sur texte_pour_embedding(passage). Les passages sont triés du plus long au plus
court avant les lots (moins de remplissage, et un manque de mémoire apparaît dès le début) ; la taille de lot
est divisée par 2 à chaque manque de mémoire GPU.
"""
import argparse
import hashlib
import json
import os
import pickle
import re
import time
import uuid
from pathlib import Path

import numpy as np
from tqdm import tqdm
from unidecode import unidecode

from ingestion.dci_cibles import DCI_CIBLES, SYNONYMES, cibles_de
from ingestion.schema import Chunk, lire_jsonl, texte_pour_embedding

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
INDEX = ROOT / "data" / "index"
MODELE = "BAAI/bge-m3"
DIMENSION = 1024
MAX_SEQ_LENGTH = 1024
QDRANT_URL = os.environ.get("QDRANT_URL", "http://localhost:6333")
# Espace de noms fixe : un même chunk_id donne toujours le même identifiant de point Qdrant
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://github.com/Fayfa-Hachicha/pharmavigil")
CHAMPS_INDEXES = ["dci", "molecules", "source", "doc_type", "section_num", "lang", "text_hash", "niveau",
                  "interaction_avec_norm"]
LOT_QDRANT = 256


# ---------------------------------------------------------------- identifiants et payload
def point_id(chunk_id: str) -> str:
    """Identifiant de point Qdrant (UUID v5, déterministe) ; le chunk_id reste dans le payload."""
    return str(uuid.uuid5(NAMESPACE, chunk_id))


def payload(chunk: Chunk) -> dict:
    """Tous les champs du passage, text compris (il sert aux citations) ; page_map n'est plus utile ici.

    Champ ajouté : molecules = clés de DCI_CIBLES présentes dans la DCI. dci contient la substance exacte
    (« CHLORHYDRATE DE TRAMADOL », « CAFEINE / PARACETAMOL ») : un filtre exact sur dci = "TRAMADOL" ne
    trouverait pas ces passages, un filtre sur molecules = "TRAMADOL" les trouve.
    """
    return chunk.model_dump(mode="json", exclude={"page_map"}) | {"molecules": cibles_de(chunk.dci)}


def nom_collection(mode: str) -> str:
    return f"pharmavigil_{mode}"


# ---------------------------------------------------------------- BM25
_MOTS_VIDES_TEXTE = """
a ai aie aient aies ait alors as au aucun aucune aupres auquel aura aurai auraient aurais aurait auras aurez
auriez aurions aurons auront aussi autre autres aux auxquelles auxquels avaient avais avait avant avec avez aviez
avions avoir avons ayant ayez ayons c ca ce ceci cela celle celles celui cependant certain certaine certaines
certains ces cet cette ceux chaque chez ci comme comment d dans de des desquelles desquels deux devrait doit donc
dont du duquel e elle elles en encore entre es est et etaient etais etait etant ete etes etiez etions etre eu eue
eues eurent eus eusse eussent eusses eussiez eussions eut eux faire fait faut il ils j je jusqu l la laquelle le
lequel les lesquelles lesquels leur leurs lors lorsqu lorsque lui m ma mais me meme memes mes moi moins mon n ne
ni non nos notre nous on ont or ou par parce pas peu peut peuvent plus pour pourquoi qu quand que quel quelle
quelles quels qui quoi s sa sans se selon ses si sien soi soient sois soit sommes son sont sous soyez soyons
suis sur t ta te tes toi ton tous tout toute toutes tres tu un une unes uns vos votre vous y
"""
MOTS_VIDES = set(_MOTS_VIDES_TEXTE.split())
# Les noms de molécules (FR, EN, synonymes) ne sont jamais retirés
MOTS_MOLECULES = {
    mot
    for nom in [*DCI_CIBLES, *DCI_CIBLES.values(), *(s for v in SYNONYMES.values() for s in v)]
    for mot in re.split(r"[^a-z0-9]+", unidecode(nom).lower()) if mot
}
MOTS_VIDES -= MOTS_MOLECULES


def tokeniser_bm25(texte: str) -> list[str]:
    """Minuscules, sans accents, découpage sur les caractères non alphanumériques, sans mots vides.

    Pas de racinisation : « paracetamol », « sulfamethoxazole »… restent entiers, ce qui compte pour des
    requêtes sur des noms de molécules.
    """
    return [m for m in re.split(r"[^a-z0-9]+", unidecode(texte).lower()) if m and m not in MOTS_VIDES]


def texte_bm25(chunk: Chunk) -> str:
    """Texte indexé par le BM25 : exactement celui des embeddings (en-tête de contexte + text).

    L'en-tête apporte au BM25 les molécules absentes du nom de spécialité (« COUMADINE … (warfarine) »), le
    niveau et le partenaire d'une entrée d'interaction : un passage court « + AINS » d'un RCP de la warfarine
    ne contient presque jamais le mot « warfarine » dans son texte.
    """
    return texte_pour_embedding(chunk)


def construire_bm25(chunks: list[Chunk], chemin: Path) -> int:
    from rank_bm25 import BM25Okapi
    corpus = [tokeniser_bm25(texte_bm25(c)) for c in chunks]
    contenu = {"chunk_ids": [c.chunk_id for c in chunks], "bm25": BM25Okapi(corpus),
               "texte": "texte_pour_embedding (en-tête + text)",
               "tokenisation": "unidecode + minuscules + [^a-z0-9]+ + mots vides FR (molécules gardées)"}
    with open(chemin, "wb") as f:
        pickle.dump(contenu, f)
    return chemin.stat().st_size


def charger_bm25(mode: str) -> dict:
    with open(INDEX / f"bm25_{mode}.pkl", "rb") as f:
        return pickle.load(f)


# ---------------------------------------------------------------- cache des embeddings
def empreinte(texte: str) -> str:
    return hashlib.sha1(texte.encode("utf-8")).hexdigest()[:16]


def chemins_cache(mode: str, dossier: Path = INDEX) -> tuple[Path, Path, Path]:
    return dossier / f"emb_{mode}.npy", dossier / f"emb_{mode}_ids.json", dossier / f"emb_{mode}_meta.json"


def lire_cache(mode: str, dossier: Path = INDEX) -> dict[tuple[str, str], np.ndarray]:
    """{(chunk_id, empreinte du texte): vecteur} ; vide si le cache est absent, incohérent ou d'un autre modèle."""
    npy, ids, meta = chemins_cache(mode, dossier)
    if not (npy.exists() and ids.exists() and meta.exists()):
        return {}
    vecteurs = np.load(npy)
    chunk_ids = json.loads(ids.read_text(encoding="utf-8"))
    infos = json.loads(meta.read_text(encoding="utf-8"))
    if (infos.get("modele") != MODELE or len(chunk_ids) != len(vecteurs) != len(infos.get("empreintes", []))
            or len(infos["empreintes"]) != len(chunk_ids)):
        return {}
    return {(i, e): v for i, e, v in zip(chunk_ids, infos["empreintes"], vecteurs, strict=True)}


def ecrire_cache(mode: str, chunk_ids: list[str], empreintes: list[str], vecteurs: np.ndarray,
                 dossier: Path = INDEX) -> None:
    dossier.mkdir(parents=True, exist_ok=True)
    npy, ids, meta = chemins_cache(mode, dossier)
    np.save(npy, vecteurs.astype(np.float32))
    ids.write_text(json.dumps(chunk_ids), encoding="utf-8")
    meta.write_text(json.dumps({"modele": MODELE, "max_seq_length": MAX_SEQ_LENGTH, "normalise": True,
                                "empreintes": empreintes}), encoding="utf-8")


# ---------------------------------------------------------------- embeddings
def dossier_cache_hf() -> Path:
    """Cache des modèles Hugging Face (HF_HUB_CACHE, sinon HF_HOME/hub, sinon ~/.cache/huggingface/hub)."""
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    return Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"


def modele_en_cache(modele: str = MODELE) -> bool:
    """Le modèle (configuration sentence-transformers + poids) est-il déjà téléchargé ?"""
    snapshots = dossier_cache_hf() / f"models--{modele.replace('/', '--')}" / "snapshots"
    return any((s / "config_sentence_transformers.json").exists()
               and ((s / "model.safetensors").exists() or (s / "pytorch_model.bin").exists())
               for s in snapshots.glob("*"))


def passer_hors_ligne_si_en_cache(modele: str = MODELE) -> bool:
    """Modèle déjà en cache : pas d'appel réseau ni d'avertissement « Could not reach the Hub ».

    À appeler AVANT d'importer transformers / sentence_transformers : huggingface_hub lit HF_HUB_OFFLINE
    une seule fois, à son import. Une valeur déjà fixée par l'utilisateur est respectée.
    """
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")  # avertissement propre à Windows
    if not modele_en_cache(modele):
        return False
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    return os.environ["HF_HUB_OFFLINE"] == "1"


def charger_modele():
    hors_ligne = passer_hors_ligne_si_en_cache()
    import torch
    from sentence_transformers import SentenceTransformer
    device = "cuda" if torch.cuda.is_available() else "cpu"
    if device == "cpu":
        print("ATTENTION : CUDA indisponible, calcul sur CPU (fp32), beaucoup plus lent")
    modele = SentenceTransformer(MODELE, device=device, local_files_only=hors_ligne)
    if device == "cuda":
        modele.half()
    modele.max_seq_length = MAX_SEQ_LENGTH
    return modele, device


def encoder(modele, textes: list[str], longueurs: list[int], batch_size: int) -> tuple[np.ndarray, int]:
    """Vecteurs normalisés, dans l'ordre de textes. Renvoie aussi la taille de lot finalement utilisée."""
    import torch
    ordre = sorted(range(len(textes)), key=lambda i: -longueurs[i])  # du plus long au plus court
    vecteurs = np.zeros((len(textes), DIMENSION), dtype=np.float32)
    i, taille = 0, batch_size
    with tqdm(total=len(textes), desc="embeddings", unit="passage") as barre:
        while i < len(ordre):
            lot = ordre[i:i + taille]
            try:
                emb = modele.encode([textes[j] for j in lot], batch_size=len(lot), normalize_embeddings=True,
                                    convert_to_numpy=True, show_progress_bar=False)
            except torch.cuda.OutOfMemoryError:
                torch.cuda.empty_cache()
                if taille == 1:
                    raise
                taille //= 2
                barre.write(f"manque de mémoire GPU : taille de lot ramenée à {taille}")
                continue
            vecteurs[lot] = emb.astype(np.float32)
            i += len(lot)
            barre.update(len(lot))
    return vecteurs, taille


# ---------------------------------------------------------------- Qdrant
def client_qdrant():
    from qdrant_client import QdrantClient
    return QdrantClient(url=QDRANT_URL, timeout=120)


def qdrant_disponible(url: str = QDRANT_URL) -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(f"{url}/readyz", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def preparer_collection(client, nom: str, recreer: bool) -> None:
    from qdrant_client import models
    if recreer and client.collection_exists(nom):
        client.delete_collection(nom)
    if not client.collection_exists(nom):
        client.create_collection(nom, vectors_config=models.VectorParams(size=DIMENSION,
                                                                         distance=models.Distance.COSINE))
    for champ in CHAMPS_INDEXES:
        client.create_payload_index(nom, champ, field_schema=models.PayloadSchemaType.KEYWORD)


def envoyer(client, nom: str, chunks: list[Chunk], vecteurs: np.ndarray) -> None:
    from qdrant_client import models
    for debut in tqdm(range(0, len(chunks), LOT_QDRANT), desc="qdrant", unit="lot"):
        lot = range(debut, min(debut + LOT_QDRANT, len(chunks)))
        client.upsert(nom, points=[models.PointStruct(id=point_id(chunks[k].chunk_id), vector=vecteurs[k].tolist(),
                                                      payload=payload(chunks[k])) for k in lot], wait=True)


# ---------------------------------------------------------------- programme principal
def main() -> None:
    parser = argparse.ArgumentParser(description="Index Qdrant (bge-m3) et BM25 des passages")
    parser.add_argument("--mode", default="section", choices=["section", "512", "1024"])
    parser.add_argument("--limit", type=int, default=None, help="seulement les N premiers passages (test rapide)")
    parser.add_argument("--recreate", action="store_true", help="supprime et recrée la collection Qdrant")
    parser.add_argument("--batch-size", type=int, default=16)
    args = parser.parse_args()

    chemin = PROCESSED / f"chunks_{args.mode}.jsonl"
    if not chemin.exists():
        raise SystemExit(f"{chemin} absent : lancer d'abord python -m ingestion.rechunk")
    if not qdrant_disponible():
        raise SystemExit(f"Qdrant ne répond pas sur {QDRANT_URL} : lancer docker compose up -d qdrant")
    chunks = lire_jsonl(chemin)[:args.limit]
    INDEX.mkdir(parents=True, exist_ok=True)
    print(f"{len(chunks)} passages ({chemin.name}{', --limit ' + str(args.limit) if args.limit else ''})")

    # 1. embeddings, avec cache
    textes = [texte_pour_embedding(c) for c in chunks]
    empreintes = [empreinte(t) for t in textes]
    cache = lire_cache(args.mode)
    a_calculer = [k for k, c in enumerate(chunks) if (c.chunk_id, empreintes[k]) not in cache]
    vecteurs = np.zeros((len(chunks), DIMENSION), dtype=np.float32)
    for k, c in enumerate(chunks):
        if (c.chunk_id, empreintes[k]) in cache:
            vecteurs[k] = cache[(c.chunk_id, empreintes[k])]
    print(f"cache : {len(chunks) - len(a_calculer)} vecteurs réutilisés, {len(a_calculer)} à calculer")
    device, duree, taille_lot, pic_gpu = "-", 0.0, args.batch_size, None
    if a_calculer:
        import torch
        modele, device = charger_modele()
        if device == "cuda":
            torch.cuda.reset_peak_memory_stats()
        debut = time.perf_counter()
        nouveaux, taille_lot = encoder(modele, [textes[k] for k in a_calculer],
                                       [chunks[k].n_tokens or len(textes[k]) for k in a_calculer], args.batch_size)
        duree = time.perf_counter() - debut
        vecteurs[a_calculer] = nouveaux
        if device == "cuda":
            pic_gpu = torch.cuda.max_memory_allocated() / 2**20
        # le cache garde aussi les vecteurs déjà connus qui ne sont pas dans ce lancement (--limit)
        connus = {cle: v for cle, v in cache.items()}
        connus.update({(c.chunk_id, empreintes[k]): vecteurs[k] for k, c in enumerate(chunks)})
        ecrire_cache(args.mode, [i for i, _ in connus], [e for _, e in connus], np.stack(list(connus.values())))

    # 2. Qdrant
    client = client_qdrant()
    nom = nom_collection(args.mode)
    preparer_collection(client, nom, args.recreate)
    envoyer(client, nom, chunks, vecteurs)
    points = client.count(nom, exact=True).count

    # 3. BM25
    taille_bm25 = construire_bm25(chunks, INDEX / f"bm25_{args.mode}.pkl")

    print("\n--- métriques")
    print(f"device                 : {device}{' (fp16)' if device == 'cuda' else ''}")
    if a_calculer:
        print(f"temps d'embedding      : {duree:.1f} s pour {len(a_calculer)} passages "
              f"({len(a_calculer) / duree:.1f} passages/s), taille de lot finale {taille_lot}")
        print(f"pic de mémoire GPU     : {f'{pic_gpu:.0f} Mo' if pic_gpu is not None else '-'}")
    else:
        print("temps d'embedding      : 0 s (tout vient du cache)")
    print(f"points dans {nom:14}: {points} (passages : {len(chunks)})"
          + ("" if points == len(chunks) else "  <- différent : relancer avec --recreate"))
    print(f"bm25_{args.mode}.pkl{'':10}: {taille_bm25 / 2**20:.1f} Mo")


if __name__ == "__main__":
    main()
