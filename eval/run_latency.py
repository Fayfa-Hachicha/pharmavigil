"""Benchmark de latence et de coût de l'agent, par configuration de retriever.

    python -m eval.run_latency --n 10                         # 10 questions, retrievers bm25 et hybride
    python -m eval.run_latency --configs bm25 --n 3           # essai rapide, sans modèle d'embeddings
    python -m eval.run_latency --prix-entree 0.15 --prix-sortie 0.60    # dollars par million de tokens

Pour chaque question : durée totale, durée de chaque nœud du graphe, nombre d'appels au LLM, tokens d'entrée
et de sortie (champ `usage` de l'API), coût estimé, abstention. Par configuration : moyennes, p50 et p95.

Sortie : eval/results/latency_<date>_<commit>.json (+ .csv), au même format que le benchmark de récupération
({"meta", "configs": {nom: {"moyennes", "details"}}}), donc affiché par la page Benchmarks.

LLM local : `--llm ollama` (eval/llm_local.py, serveur Ollama sur localhost:11434, `OLLAMA_MODELE` pour le
modèle) ; les tokens viennent aussi du champ `usage`, le coût en dollars est nul (matériel local).

Plusieurs clés (Groq seulement) : si GROQ_API_KEY_1, GROQ_API_KEY_2… existent, chaque appel utilise la suivante (le quota par
minute est par clé), ce qui réduit les attentes.

Limites : l'offre gratuite de Groq limite les tokens par minute ; le client relance après une erreur 429 et
cette attente est comptée dans la latence (--pause espace les questions). Les prix sont des paramètres :
vérifier le tarif du fournisseur avant de citer un coût.
"""
import argparse
import csv
import itertools
import json
import math
import os
import time
from datetime import datetime
from pathlib import Path

from eval.run_retrieval import RESULTATS, commit_courant

RACINE = Path(__file__).resolve().parents[1]
GOLD = RACINE / "eval" / "gold" / "questions.jsonl"
NOEUDS = ["router", "retrieve", "grade_evidence", "generate", "verify_citations"]


class Compteur:
    """Compte les appels au LLM et leurs tokens en enveloppant `client.chat.completions.create`."""

    def __init__(self, cles: list[str] | None = None):
        self.appels = self.tokens_entree = self.tokens_sortie = 0
        self.cles = itertools.cycle(cles) if cles else None

    def brancher(self, llm) -> None:
        completions = llm.client.chat.completions
        origine = completions.create

        def create(*args, **kwargs):
            if self.cles:                 # une clé différente à chaque appel : le quota par minute est par clé
                llm.client.api_key = next(self.cles)
            reponse = origine(*args, **kwargs)
            usage = getattr(reponse, "usage", None)
            self.appels += 1
            self.tokens_entree += getattr(usage, "prompt_tokens", 0) or 0
            self.tokens_sortie += getattr(usage, "completion_tokens", 0) or 0
            return reponse

        completions.create = create

    def releve(self) -> tuple[int, int, int]:
        return self.appels, self.tokens_entree, self.tokens_sortie


def cles_numerotees(prefixe: str = "GROQ_API_KEY") -> list[str]:
    """Clés GROQ_API_KEY_1, _2… de l'environnement (jamais affichées ni enregistrées)."""
    cles = []
    for i in range(1, 10):
        cle = os.environ.get(f"{prefixe}_{i}", "").strip()
        if cle:
            cles.append(cle)
    return cles


def centile(valeurs: list[float], p: float) -> float:
    """Centile par rang le plus proche (p entre 0 et 100)."""
    if not valeurs:
        return 0.0
    tri = sorted(valeurs)
    return tri[min(len(tri) - 1, max(0, math.ceil(p / 100 * len(tri)) - 1))]


def mesurer_question(graphe, question: str, compteur: Compteur | None = None) -> dict:
    """Exécute le graphe en flux : le temps entre deux mises à jour est celui du nœud qui vient de finir."""
    avant = compteur.releve() if compteur else (0, 0, 0)
    etat: dict = {"question": question, "tentatives": 0, "abstention": None}
    durees: dict[str, float] = {}
    debut = dernier = time.perf_counter()
    for maj in graphe.stream(etat, stream_mode="updates"):
        maintenant = time.perf_counter()
        for noeud, champs in maj.items():
            durees[noeud] = durees.get(noeud, 0.0) + (maintenant - dernier)
            etat.update(champs or {})
        dernier = maintenant
    apres = compteur.releve() if compteur else (0, 0, 0)
    return {
        "total_s": time.perf_counter() - debut,
        "noeuds_s": durees,
        "appels_llm": apres[0] - avant[0],
        "tokens_entree": apres[1] - avant[1],
        "tokens_sortie": apres[2] - avant[2],
        "abstention": etat.get("abstention"),
        "erreur": etat.get("erreur"),
        "tentatives": etat.get("tentatives", 0),
    }


def resumer(details: list[dict], prix_entree: float, prix_sortie: float) -> dict[str, float]:
    """Moyennes d'une configuration ; prix en dollars par million de tokens."""
    n = max(len(details), 1)
    totaux = [d["total_s"] for d in details]
    entree = sum(d["tokens_entree"] for d in details) / n
    sortie = sum(d["tokens_sortie"] for d in details) / n
    moyennes = {
        "latence_moyenne_s": sum(totaux) / n,
        "latence_p50_s": centile(totaux, 50),
        "latence_p95_s": centile(totaux, 95),
        "appels_llm": sum(d["appels_llm"] for d in details) / n,
        "tokens_entree": entree,
        "tokens_sortie": sortie,
        "cout_usd": (entree * prix_entree + sortie * prix_sortie) / 1e6,
        "taux_abstention": sum(bool(d["abstention"]) for d in details) / n,
    }
    for noeud in NOEUDS:
        moyennes[f"{noeud}_s"] = sum(d["noeuds_s"].get(noeud, 0.0) for d in details) / n
    return moyennes


def lire_questions(chemin: Path, n: int, type_question: str | None = None) -> list[dict]:
    """Les n premières questions, en alternant les types pour un échantillon varié."""
    with open(chemin, encoding="utf-8") as f:
        questions = [json.loads(ligne) for ligne in f if ligne.strip()]
    if type_question:
        return [q for q in questions if q.get("type") == type_question][:n]
    par_type: dict[str, list[dict]] = {}
    for q in questions:
        par_type.setdefault(q.get("type", "?"), []).append(q)
    melange = [q for groupe in zip(*par_type.values(), strict=False) for q in groupe]
    return melange[:n]


def enregistrer(resultats: dict, meta: dict) -> Path:
    RESULTATS.mkdir(parents=True, exist_ok=True)
    base = RESULTATS / f"latency_{datetime.now():%Y%m%d-%H%M}_{meta['commit']}"
    with open(base.with_suffix(".json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, **resultats}, f, ensure_ascii=False, indent=2)
    with open(base.with_suffix(".csv"), "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.writer(f)
        colonnes = list(next(iter(resultats["configs"].values()))["moyennes"])
        ecrivain.writerow(["configuration", *colonnes])
        for nom, r in resultats["configs"].items():
            ecrivain.writerow([nom, *(round(r["moyennes"][c], 6) for c in colonnes)])
    return base.with_suffix(".json")


def main() -> None:
    parser = argparse.ArgumentParser(description="Latence et coût de l'agent par configuration de retriever")
    parser.add_argument("--configs", nargs="+", default=["bm25", "hybride"], choices=["bm25", "dense", "hybride", "hybride+reranker"])
    parser.add_argument("--n", type=int, default=10, help="nombre de questions du jeu gold")
    parser.add_argument("--type", dest="type_question")
    parser.add_argument("--mode", default="section", choices=["section", "512", "1024"])
    parser.add_argument("--llm", help="fournisseur (défaut : PHARMAVIGIL_FOURNISSEUR, sinon groq)")
    parser.add_argument("--prix-entree", type=float, default=0.0, help="dollars par million de tokens d'entrée")
    parser.add_argument("--prix-sortie", type=float, default=0.0, help="dollars par million de tokens de sortie")
    parser.add_argument("--pause", type=float, default=0.0, help="secondes entre deux questions (quota par minute)")
    args = parser.parse_args()

    from agent.graph import construire_graphe
    from agent.llm import EFFORT_AGENT, LLMCompatibleOpenAI
    from rag.hybride import creer_retriever

    questions = lire_questions(GOLD, args.n, args.type_question)
    fournisseur = (args.llm or os.environ.get("PHARMAVIGIL_FOURNISSEUR") or "groq").strip().lower()
    cles = cles_numerotees() if fournisseur == "groq" else []
    if cles:
        os.environ.setdefault("GROQ_API_KEY", cles[0])
        print(f"{len(cles)} clés Groq numérotées : rotation à chaque appel")
    if fournisseur == "ollama":
        from eval.llm_local import LLMOllama
        llm = LLMOllama()
    else:
        llm = LLMCompatibleOpenAI(fournisseur, effort=EFFORT_AGENT)
    compteur = Compteur(cles)
    compteur.brancher(llm)
    resultats: dict = {"configs": {}}
    for config in args.configs:
        graphe = construire_graphe(llm, creer_retriever(config, args.mode))
        details = []
        for q in questions:
            mesure = mesurer_question(graphe, q["question"], compteur)
            details.append({"id": q["id"], **mesure})
            print(f"{config:8} {q['id']}  {mesure['total_s']:6.1f} s  {mesure['appels_llm']} appels  "
                  f"{mesure['tokens_entree'] + mesure['tokens_sortie']:6d} tokens  {mesure['abstention'] or ''} {mesure['erreur'] or ''}")
            time.sleep(args.pause)
        resultats["configs"][config] = {"moyennes": resumer(details, args.prix_entree, args.prix_sortie),
                                        "details": details}
    meta = {"date": datetime.now().isoformat(timespec="seconds"), "commit": commit_courant(), "mode": args.mode,
            "nb_questions": len(questions), "type": args.type_question, "fournisseur": llm.fournisseur.nom,
            "modele": llm.modele, "prix_entree_usd_par_million": args.prix_entree,
            "prix_sortie_usd_par_million": args.prix_sortie, "nb_cles": max(len(cles), 1),
            "note": ("LLM local, aucune attente de quota" if fournisseur == "ollama" else
                     "la latence inclut les attentes après une erreur 429 (quota par minute du fournisseur)")}
    print(f"\nrésultats : {enregistrer(resultats, meta).relative_to(RACINE)}")


if __name__ == "__main__":
    main()
