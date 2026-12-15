"""Reranker : un cross-encoder reclasse les candidats d'un premier retriever.

    candidats = retriever.rechercher(requete, filtres, k_candidats)      # hybride : rapide, rappel large
    score(requete, passage) pour chaque candidat                        # cross-encoder : lent, précis
    -> les k meilleurs

Un bi-encodeur (bge-m3) encode la question et le passage séparément ; le cross-encoder lit les deux ensemble
et distingue mieux deux rubriques voisines d'un même médicament (contre-indications / mises en garde), le
principal défaut relevé dans docs/benchmark_retrieval.md. Son coût est proportionnel au nombre de candidats :
on ne reclasse que les `k_candidats` premiers.

Modèle : BAAI/bge-reranker-v2-m3 (multilingue), fp16 sur GPU, 512 tokens par paire. Le texte noté est la
référence du passage (médicament · document · rubrique) suivie de son texte : la rubrique et le nom du
médicament ne figurent pas toujours dans le texte lui-même. Le score renvoyé est la probabilité de
pertinence (sigmoïde du logit, entre 0 et 1) : utilisable comme seuil de confiance.

`RetrieverRerank` respecte le protocole `rag.types.Retriever` : l'agent et les benchmarks le reçoivent à la
place d'un autre retriever, sans changer de code.
"""
import os
from collections.abc import Callable
from dataclasses import replace

from rag.types import Filtres, Passage, Retriever

MODELE = "BAAI/bge-reranker-v2-m3"
MAX_TOKENS = 512
# Seuil d'abstention de grade_evidence sur ce score, calibré par eval/calibrer_seuil.py (docs/seuil_abstention.md)
SEUIL_ABSTENTION = None
# (requête, textes des passages) -> un score par passage, plus haut = plus pertinent
Scoreur = Callable[[str, list[str]], list[float]]


def texte_a_noter(p: Passage) -> str:
    return f"{p.reference()}\n{p.texte}"


def scoreur_cross_encoder(modele: str = MODELE, taille_lot: int = 8) -> Scoreur:
    """Charge le cross-encoder (une seule fois) et renvoie la fonction de score."""
    import torch
    from sentence_transformers import CrossEncoder

    device = "cuda" if torch.cuda.is_available() else "cpu"
    encodeur = CrossEncoder(modele, device=device, max_length=MAX_TOKENS)
    if device == "cuda":
        encodeur.model.half()

    def noter(requete: str, textes: list[str]) -> list[float]:
        if not textes:
            return []
        scores = encodeur.predict([(requete, t) for t in textes], batch_size=taille_lot,
                                  activation_fn=torch.nn.Sigmoid(), show_progress_bar=False)
        return [float(s) for s in scores]

    noter("échauffement", ["texte"])
    return noter


def reclasser(requete: str, passages: list[Passage], scoreur: Scoreur, k: int) -> list[Passage]:
    """Les k passages les mieux notés ; à score égal, l'ordre du premier retriever est gardé."""
    scores = scoreur(requete, [texte_a_noter(p) for p in passages])
    ordre = sorted(range(len(passages)), key=lambda i: -scores[i])[:k]
    return [replace(passages[i], score=scores[i]) for i in ordre]


class RetrieverRerank:
    def __init__(self, base: Retriever, scoreur: Scoreur | None = None, k_candidats: int = 30):
        self.base = base
        self.scoreur = scoreur or scoreur_cross_encoder()
        self.k_candidats = k_candidats

    def rechercher(self, requete: str, filtres: Filtres | None = None, k: int = 5) -> list[Passage]:
        candidats = self.base.rechercher(requete, filtres, k=max(k, self.k_candidats))
        return reclasser(requete, candidats, self.scoreur, k)


def seuil_abstention(retriever: Retriever) -> float | None:
    """Seuil de score pour grade_evidence : seulement avec le reranker (score de probabilité, échelle stable) ;
    None avec un score cosinus ou RRF. PHARMAVIGIL_SEUIL le remplace (« aucun » le désactive)."""
    if not isinstance(retriever, RetrieverRerank):
        return None
    valeur = os.environ.get("PHARMAVIGIL_SEUIL", "").strip().lower()
    if valeur in ("aucun", "none", "0"):
        return None
    return float(valeur) if valeur else SEUIL_ABSTENTION
