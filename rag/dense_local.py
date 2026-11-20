"""Retriever dense sans Qdrant : produit scalaire sur le cache d'embeddings data/index/emb_{mode}.npy.

Mêmes vecteurs que la collection Qdrant (bge-m3, normalisés : produit scalaire = cosinus), mêmes
payloads ; utile sur une machine où Qdrant ne tourne pas. Le corpus (~14 000 passages × 1024 floats,
~56 Mo) tient en mémoire et une recherche prend quelques millisecondes ; le plus long est d'encoder la
requête (environ 1 s sur CPU).

Le cache peut contenir plusieurs vecteurs pour un même chunk_id (texte modifié entre deux indexations) :
on prend celui dont l'empreinte correspond au texte actuel, sinon le dernier.
"""
import json
from collections.abc import Callable

import numpy as np

from ingestion.build_index import chemins_cache, empreinte
from ingestion.schema import texte_pour_embedding
from rag.corpus import charger_chunks, charger_payloads
from rag.types import Filtres, Passage, correspond

Encodeur = Callable[[str], np.ndarray]


def encodeur_bge_m3() -> Encodeur:
    from ingestion.build_index import charger_modele

    modele, _ = charger_modele()
    def encoder(texte: str) -> np.ndarray:
        return modele.encode(texte, normalize_embeddings=True, convert_to_numpy=True,
                             show_progress_bar=False).astype(np.float32)

    encoder("échauffement")   # le premier encodage est lent (~10 s sur CPU) : on le fait au chargement
    return encoder


def aligner_cache(mode: str) -> tuple[list[str], np.ndarray]:
    """(chunk_ids, matrice) : un vecteur par passage de chunks_{mode}.jsonl, dans l'ordre du fichier."""
    npy, fichier_ids, fichier_meta = chemins_cache(mode)
    if not npy.exists():
        raise FileNotFoundError(f"{npy} absent : lancer python -m ingestion.build_index --mode {mode}")
    vecteurs = np.load(npy)
    ids = json.loads(fichier_ids.read_text(encoding="utf-8"))
    empreintes = json.loads(fichier_meta.read_text(encoding="utf-8")).get("empreintes", [None] * len(ids))

    lignes: dict[str, list[tuple[int, str | None]]] = {}
    for ligne, (chunk_id, emp) in enumerate(zip(ids, empreintes, strict=True)):
        lignes.setdefault(chunk_id, []).append((ligne, emp))

    chunks = charger_chunks(mode)
    ordre, choix = [], []
    for chunk_id, chunk in chunks.items():
        candidats = lignes.get(chunk_id)
        if not candidats:
            continue
        attendue = empreinte(texte_pour_embedding(chunk))
        ligne = next((li for li, emp in candidats if emp == attendue), candidats[-1][0])
        ordre.append(chunk_id)
        choix.append(ligne)
    if not ordre:
        raise ValueError(f"aucun passage de chunks_{mode}.jsonl dans le cache d'embeddings")
    return ordre, vecteurs[choix]


class RetrieverDenseLocal:
    def __init__(self, mode: str = "section", encodeur: Encodeur | None = None):
        self.chunk_ids, self.matrice = aligner_cache(mode)
        par_id = charger_payloads(mode)
        self.payloads = [par_id[i] for i in self.chunk_ids]
        self.encodeur = encodeur or encodeur_bge_m3()
        self._vecteurs: dict[str, np.ndarray] = {}   # l'agent relance la même requête par type de document

    def _encoder(self, requete: str) -> np.ndarray:
        if requete not in self._vecteurs:
            if len(self._vecteurs) > 256:
                self._vecteurs.clear()
            self._vecteurs[requete] = self.encodeur(requete)
        return self._vecteurs[requete]

    def rechercher(self, requete: str, filtres: Filtres | None = None, k: int = 5) -> list[Passage]:
        scores = self.matrice @ self._encoder(requete)
        if filtres:
            masque = np.fromiter((correspond(p, filtres) for p in self.payloads), dtype=bool, count=len(self.payloads))
            scores = np.where(masque, scores, -np.inf)
        meilleurs = np.argsort(-scores)[:k]
        return [Passage.depuis_payload(self.payloads[i], scores[i]) for i in meilleurs if np.isfinite(scores[i])]
