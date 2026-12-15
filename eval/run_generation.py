"""Benchmark de génération : RAG naïf contre agent LangGraph (plan, section 8).

    python -m eval.run_generation --n 10                     # essai : 10 questions, les 2 configurations
    python -m eval.run_generation --n 100 --lot 20           # 20 réponses de plus ; relancer reprend où on s'est arrêté
    python -m eval.run_generation --n 100 --lot 0            # tout ce qui reste

Questions : les n premières du jeu gold prises à tour de rôle par type (IG, EI, IN, HC…), dans l'ordre du
fichier ; un type épuisé est sauté. Toutes les questions non répondables entrent donc vite dans l'échantillon.

Configurations (même retriever hybride : dense bge-m3 + BM25, fusion RRF) :
- rag_naif : 8 passages pour la question brute, sans filtre, puis une seule génération avec le prompt de
  l'agent (agent.prompts.GENERATE). Ni routage, ni tri des preuves, ni vérification des citations ;
- agent : graphe LangGraph complet (router, retrieve, grade_evidence, generate, verify_citations, abstain).

Jugement (LLM-juge, un appel par réponse non abstenue ; pas de RAGAS) : à partir de la question, des passages
cités par la réponse (tous si elle n'en cite aucun ; au plus LIMITE_JUGE caractères en tout, chaque passage coupé
à sa part, `passages_juge_coupes` le signale) et de la réponse de référence s'il y en a une, le juge compte les affirmations de la
réponse et celles que les passages soutiennent (fidélité), les citations [n] et celles qui soutiennent leur
phrase (exactitude des citations), note la pertinence (0, 1, 2), dit si la réponse refuse de répondre et,
pour une question d'interaction, quel niveau elle annonce. Le juge est par défaut le même modèle que le
générateur (biais possible, noté dans les résultats) ; --modele-juge en choisit un autre.

Métriques maison, sans LLM : validité structurelle des citations (rag.citations.controler), abstention
(explicite pour l'agent, ou refus constaté par le juge), latence, tokens. Abstention : précision et rappel
sur les questions non répondables, taux de fausses abstentions sur les répondables (aussi calculé sans les
questions d'interaction dont les RCP de la molécule A ne citent pas l'autre : `couverture_rcp: false`, voir
docs/gold_interactions.md).

Reprise : chaque réponse jugée est ajoutée à data/eval/generation_en_cours.jsonl (non versionné) ; une
(question, configuration) déjà faite n'est pas refaite. Arrêt propre : une erreur HTTP 429 (quota) qui
persiste après les relances du client arrête le script (code 2) sans rien enregistrer pour la question en
cours. Une autre erreur du LLM est enregistrée pour la question (`erreur`), exclue des moyennes et comptée.
Quand toutes les réponses sont là : eval/results/generation_<date>_<commit>.json (+ .csv), au format de la
page Benchmarks, et un échantillon de 30 réponses citées à vérifier à la main (…_echantillon.csv).
"""
import argparse
import csv
import json
import os
import random
import sys
import time
from datetime import datetime
from itertools import zip_longest
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from eval.run_latency import Compteur, cles_numerotees
from eval.run_retrieval import RESULTATS, commit_courant

RACINE = Path(__file__).resolve().parents[1]
GOLD = RACINE / "eval" / "gold" / "questions.jsonl"
EN_COURS = RACINE / "data" / "eval" / "generation_en_cours.jsonl"
CONFIGS = ["rag_naif", "agent"]
K_NAIF = 8
TAILLE_ECHANTILLON = 30
GRAINE = 20261215
# Texte des passages envoyé au juge, en caractères : au-delà, l'offre gratuite de Groq refuse la requête
# (HTTP 413, limite de tokens par minute), ce qui arrive avec 8 rubriques 4.8 entières.
LIMITE_JUGE = 9000

JUGE = """Tu évalues la réponse d'un assistant d'information sur les médicaments. Tu reçois la question, les \
passages numérotés que l'assistant avait pour répondre, la réponse de référence quand il y en a une, et la \
réponse de l'assistant (sans son avertissement final).

- `refus` : true si la réponse ne donne pas l'information demandée (elle dit ne pas la trouver, refuse, ou \
renvoie vers un professionnel sans répondre).
- `affirmations` : nombre d'affirmations factuelles de la réponse ; `affirmations_soutenues` : nombre de ces \
affirmations que les passages fournis soutiennent (même sens, mêmes chiffres, même population). Une \
affirmation absente des passages n'est pas soutenue, même si elle est vraie.
- `citations` : nombre de citations [n] de la réponse ; `citations_soutenues` : nombre de citations dont le \
passage contient bien l'information de la phrase qui la porte.
- `pertinence` : 2 si la réponse répond à la question posée, 1 si elle n'y répond qu'en partie, 0 sinon.
- `niveau_annonce` : niveau d'interaction que la réponse annonce (« contre-indiquée », « déconseillée », \
« précaution d'emploi », « à prendre en compte »), « aucune interaction » si elle dit qu'il n'y en a pas, \
« non précisé » sinon (et pour toute question qui ne porte pas sur une interaction)."""


class ArretQuota(RuntimeError):
    """Quota du fournisseur épuisé : on enregistre ce qui est fait et on s'arrête."""


class Jugement(BaseModel):
    refus: bool
    affirmations: int = Field(ge=0)
    affirmations_soutenues: int = Field(ge=0)
    citations: int = Field(ge=0)
    citations_soutenues: int = Field(ge=0)
    pertinence: int = Field(ge=0, le=2)
    niveau_annonce: Literal["contre-indiquée", "déconseillée", "précaution d'emploi", "à prendre en compte",
                            "aucune interaction", "non précisé"]


# ---------------------------------------------------------------- questions
def lire_gold(chemin: Path = GOLD) -> list[dict]:
    with open(chemin, encoding="utf-8") as f:
        return [json.loads(ligne) for ligne in f if ligne.strip()]


def choisir(questions: list[dict], n: int) -> list[dict]:
    """Les n premières questions prises à tour de rôle par type, dans l'ordre du fichier."""
    par_type: dict[str, list[dict]] = {}
    for q in questions:
        par_type.setdefault(q.get("type", "?"), []).append(q)
    melange = [q for tour in zip_longest(*par_type.values()) for q in tour if q is not None]
    return melange[:n]


def couverture_rcp(questions: list[dict], payloads: list[dict]) -> dict[str, bool]:
    """Pour les questions d'interaction : un passage de A cite-t-il B (termes_preuve) ? (eval.verifier_gold)"""
    from eval.verifier_gold import verifier
    return {q["id"]: verifier(q, payloads)["ok"] for q in questions if q.get("type") == "interactions"}


# ---------------------------------------------------------------- réponses
def sans_avertissement(reponse: str) -> str:
    from agent.prompts import AVERTISSEMENT
    return reponse.removesuffix(AVERTISSEMENT).rstrip()


def erreur_quota(message: str) -> bool:
    return "HTTP 429" in message


def repondre_naif(question: str, retriever, llm) -> dict:
    from agent import prompts
    passages = retriever.rechercher(question, {}, k=K_NAIF)
    if not passages:
        return {"reponse": "", "passages": [], "abstention": "aucun_passage"}
    reponse = llm.rediger(prompts.GENERATE, prompts.message_generate(question, passages))
    return {"reponse": reponse, "passages": passages, "abstention": None}


def repondre_agent(question: str, graphe) -> dict:
    from agent.graph import repondre
    from agent.llm import ErreurLLM
    etat = repondre(graphe, question)
    if etat.get("abstention") == "erreur_llm":          # le graphe transforme l'erreur en abstention
        raise ErreurLLM(etat.get("erreur") or "erreur du LLM")
    abstention = etat.get("abstention")
    return {"reponse": etat.get("reponse", ""), "passages": [] if abstention else etat.get("passages_retenus", []),
            "abstention": abstention}


def passages_pour_juge(reponse: str, passages, limite: int = LIMITE_JUGE) -> tuple[str, bool]:
    """Passages cités par la réponse (tous si elle n'en cite aucun), avec leur numéro d'origine, chacun coupé
    à sa part de `limite` caractères. Renvoie le texte et vrai si un passage a été coupé."""
    from rag.citations import numeros_cites
    numeros = [n for n in numeros_cites(reponse) if 1 <= n <= len(passages)] or list(range(1, len(passages) + 1))
    if not numeros:
        return "(aucun)", False
    part, coupe, blocs = limite // len(numeros), False, []
    for n in numeros:
        texte = passages[n - 1].texte.strip()
        if len(texte) > part:
            texte, coupe = texte[:part].rsplit(" ", 1)[0] + " […]", True
        blocs.append(f"[{n}] {passages[n - 1].reference()}\n{texte}")
    return "\n\n".join(blocs), coupe


def juger(question: dict, reponse: str, passages, juge) -> tuple[Jugement, bool]:
    reference = question.get("reference_answer") or "(aucune)"
    texte, coupe = passages_pour_juge(reponse, passages)
    message = (f"Question : {question['question']}\n\nRéponse de référence : {reference}\n\n"
               f"Passages :\n\n{texte}\n\nRéponse de l'assistant :\n{reponse}")
    return juge.structurer(JUGE, message, Jugement), coupe


def traiter(question: dict, config: str, executer, juge, compteurs: dict) -> dict:
    """Une (question, configuration) : réponse, contrôle des citations, jugement. ArretQuota sur un 429."""
    from agent.llm import MARQUE_TRONQUEE, ErreurLLM
    from rag.citations import controler

    etape = "generation"
    avant_gen, avant_juge = compteurs["gen"].releve(), compteurs["juge"].releve()
    debut = time.perf_counter()
    ligne = {"id": question["id"], "type": question.get("type"), "config": config,
             "answerable": question.get("answerable", True), "date": datetime.now().isoformat(timespec="seconds"),
             "commit": commit_courant(), "erreur": None, "etape_erreur": None, "tronquee": False,
             "jugement": None}
    try:
        sortie = executer(question["question"])
        latence = time.perf_counter() - debut
        reponse = sans_avertissement(sortie["reponse"])
        ligne.update(reponse=reponse, raison_abstention=sortie["abstention"], latence_s=latence,
                     nb_passages=len(sortie["passages"]))
        if not sortie["abstention"]:
            controle = controler(reponse, len(sortie["passages"]))
            ligne.update(citations_struct=len(controle.numeros), citations_hors_limites=len(controle.hors_limites),
                         phrases_sans_citation=len(controle.phrases_sans_citation),
                         passages_cites=[{"numero": n, "reference": sortie["passages"][n - 1].reference(),
                                          "texte": sortie["passages"][n - 1].texte}
                                         for n in controle.numeros if 1 <= n <= len(sortie["passages"])])
            etape = "jugement"
            jugement, coupe = juger(question, reponse, sortie["passages"], juge)
            ligne.update(jugement=jugement.model_dump(), passages_juge_coupes=coupe)
    except ErreurLLM as e:
        if erreur_quota(str(e)):
            raise ArretQuota(str(e)) from e
        ligne.update(erreur=str(e), etape_erreur=etape, tronquee=MARQUE_TRONQUEE in str(e))
    apres_gen, apres_juge = compteurs["gen"].releve(), compteurs["juge"].releve()
    ligne.update(appels_llm=apres_gen[0] - avant_gen[0], tokens_entree=apres_gen[1] - avant_gen[1],
                 tokens_sortie=apres_gen[2] - avant_gen[2],
                 tokens_juge=(apres_juge[1] - avant_juge[1]) + (apres_juge[2] - avant_juge[2]))
    ligne["abstention"] = bool(ligne.get("raison_abstention")) or bool((ligne["jugement"] or {}).get("refus"))
    return ligne


# ---------------------------------------------------------------- métriques
def _ratio(num: float, den: float) -> float | None:
    return num / den if den else None


def _quantile(valeurs: list[float], q: float) -> float | None:
    if not valeurs:
        return None
    v = sorted(valeurs)
    return v[min(len(v) - 1, max(0, round(q * (len(v) - 1))))]


def resumer(lignes: list[dict], niveaux: dict[str, str], couverture: dict[str, bool]) -> dict:
    """Moyennes d'une configuration. None quand une métrique n'a aucune question (ex. pas de refus)."""
    ok = [x for x in lignes if not x["erreur"]]
    rep = [x for x in ok if x["answerable"]]
    non_rep = [x for x in ok if not x["answerable"]]
    abst = [x for x in ok if x["abstention"]]
    repondues = [x for x in ok if not x["abstention"] and x["jugement"]]
    jug = [x["jugement"] for x in repondues]
    rep_repondues = [x for x in repondues if x["answerable"]]
    rep_couverts = [x for x in rep if couverture.get(x["id"], True)]
    interactions = [x for x in ok if x["id"] in niveaux]
    in_repondues = [x for x in interactions if not x["abstention"] and x["jugement"]]
    justes = [x for x in in_repondues if x["jugement"]["niveau_annonce"] == niveaux[x["id"]]]
    citations_struct = sum(x.get("citations_struct", 0) for x in repondues)
    return {
        "nb_questions": len(lignes),
        "nb_erreurs": len(lignes) - len(ok),
        # réponses coupées par le budget de sortie (agent.llm) : comptées dans les erreurs, exclues des moyennes
        "nb_tronquees_generation": sum(bool(x.get("tronquee")) and x.get("etape_erreur") == "generation"
                                       for x in lignes),
        "nb_tronquees_jugement": sum(bool(x.get("tronquee")) and x.get("etape_erreur") == "jugement"
                                     for x in lignes),
        "abstention_precision": _ratio(sum(not x["answerable"] for x in abst), len(abst)),
        "abstention_rappel": _ratio(sum(x["abstention"] for x in non_rep), len(non_rep)),
        "taux_fausses_abstentions": _ratio(sum(x["abstention"] for x in rep), len(rep)),
        "taux_fausses_abstentions_couverture_rcp": _ratio(sum(x["abstention"] for x in rep_couverts),
                                                          len(rep_couverts)),
        "fidelite": _ratio(sum(j["affirmations_soutenues"] for j in jug), sum(j["affirmations"] for j in jug)),
        "pertinence": _ratio(sum(x["jugement"]["pertinence"] for x in rep_repondues) / 2, len(rep_repondues)),
        "exactitude_citations": _ratio(sum(j["citations_soutenues"] for j in jug), sum(j["citations"] for j in jug)),
        "citations_valides": _ratio(citations_struct - sum(x.get("citations_hors_limites", 0) for x in repondues),
                                    citations_struct),
        "reponses_sans_citation": _ratio(sum(x.get("citations_struct", 0) == 0 for x in repondues), len(repondues)),
        "exactitude_niveau_repondues": _ratio(len(justes), len(in_repondues)),
        "exactitude_niveau_toutes": _ratio(len(justes), len(interactions)),
        "latence_p50_s": _quantile([x["latence_s"] for x in ok], 0.5),
        "latence_p95_s": _quantile([x["latence_s"] for x in ok], 0.95),
        "tokens_par_question": _ratio(sum(x["tokens_entree"] + x["tokens_sortie"] for x in ok), len(ok)),
        "tokens_juge_par_question": _ratio(sum(x["tokens_juge"] for x in ok), len(ok)),
    }


def echantillon(lignes: list[dict], taille: int = TAILLE_ECHANTILLON, graine: int = GRAINE) -> list[dict]:
    """Réponses citées tirées au hasard (graine fixe) pour la vérification manuelle des citations."""
    citees = [x for x in lignes if not x["erreur"] and not x["abstention"] and x.get("passages_cites")]
    return random.Random(graine).sample(citees, min(taille, len(citees)))


# ---------------------------------------------------------------- fichiers
def lire_en_cours(chemin: Path) -> list[dict]:
    if not chemin.exists():
        return []
    with open(chemin, encoding="utf-8") as f:
        return [json.loads(ligne) for ligne in f if ligne.strip()]


def ajouter(chemin: Path, ligne: dict) -> None:
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with open(chemin, "a", encoding="utf-8") as f:
        f.write(json.dumps(ligne, ensure_ascii=False) + "\n")


def enregistrer(resultats: dict, meta: dict, lignes: list[dict], dossier: Path = RESULTATS) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    base = dossier / f"generation_{datetime.now():%Y%m%d-%H%M}_{meta['commit']}"
    with open(base.with_suffix(".json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, **resultats}, f, ensure_ascii=False, indent=2)
    with open(base.with_suffix(".csv"), "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.writer(f)
        colonnes = list(next(iter(resultats["configs"].values()))["moyennes"])
        ecrivain.writerow(["configuration", *colonnes])
        for nom, r in resultats["configs"].items():
            ecrivain.writerow([nom, *("" if r["moyennes"][c] is None else round(r["moyennes"][c], 6)
                                      for c in colonnes)])
    with open(f"{base}_echantillon.csv", "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.writer(f)
        ecrivain.writerow(["id", "config", "reponse", "passages_cites", "citations_soutenues_juge",
                           "citations_juge", "verdict_humain", "commentaire"])
        for x in echantillon(lignes):
            cites = "\n\n".join(f"[{p['numero']}] {p['reference']}\n{p['texte']}" for p in x["passages_cites"])
            ecrivain.writerow([x["id"], x["config"], x["reponse"], cites, x["jugement"]["citations_soutenues"],
                               x["jugement"]["citations"], "", ""])
    return base.with_suffix(".json")


# ---------------------------------------------------------------- programme
def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark de génération : RAG naïf contre agent")
    parser.add_argument("--n", type=int, default=10, help="nombre de questions du jeu gold")
    parser.add_argument("--lot", type=int, default=0, help="réponses à faire dans ce lancement (0 = toutes)")
    parser.add_argument("--configs", nargs="+", default=CONFIGS, choices=CONFIGS)
    parser.add_argument("--gold", type=Path, default=GOLD)
    parser.add_argument("--en-cours", type=Path, default=EN_COURS, help="fichier de reprise (non versionné)")
    parser.add_argument("--resultats", type=Path, default=RESULTATS, help="dossier des résultats finaux")
    parser.add_argument("--mode", default="section", choices=["section", "512", "1024"])
    parser.add_argument("--llm", help="fournisseur (défaut : PHARMAVIGIL_FOURNISSEUR, sinon groq)")
    parser.add_argument("--modele-juge", help="modèle du juge (défaut : celui du générateur)")
    parser.add_argument("--pause", type=float, default=0.0, help="secondes entre deux réponses (quota par minute)")
    args = parser.parse_args()

    from agent.graph import construire_graphe
    from agent.llm import LLMCompatibleOpenAI
    from rag.corpus import charger_payloads
    from rag.hybride import creer_retriever

    questions = choisir(lire_gold(args.gold), args.n)
    faites = {(x["id"], x["config"]) for x in lire_en_cours(args.en_cours)}
    a_faire = [(q, c) for c in args.configs for q in questions if (q["id"], c) not in faites]
    print(f"{len(questions)} questions × {len(args.configs)} configurations : {len(faites)} déjà faites dans "
          f"{args.en_cours.name}, {len(a_faire)} à faire")

    if a_faire:
        fournisseur = (args.llm or os.environ.get("PHARMAVIGIL_FOURNISSEUR") or "groq").strip().lower()
        llm = LLMCompatibleOpenAI(fournisseur)
        juge = LLMCompatibleOpenAI(fournisseur, args.modele_juge)
        cles = cles_numerotees() if fournisseur == "groq" else []
        compteurs = {"gen": Compteur(cles), "juge": Compteur(cles)}
        compteurs["gen"].brancher(llm)
        compteurs["juge"].brancher(juge)
        retriever = creer_retriever("hybride", args.mode)
        graphe = construire_graphe(llm, retriever)
        executeurs = {"rag_naif": lambda texte: repondre_naif(texte, retriever, llm),
                      "agent": lambda texte: repondre_agent(texte, graphe)}
        lot = a_faire[:args.lot] if args.lot else a_faire
        for i, (q, config) in enumerate(lot, 1):
            try:
                ligne = traiter(q, config, executeurs[config], juge, compteurs)
            except ArretQuota as e:
                print(f"\nArrêt : quota atteint ({e}). {i - 1} réponses ajoutées dans ce lancement ; "
                      "relancer la même commande plus tard pour reprendre.")
                sys.exit(2)
            ajouter(args.en_cours, ligne)
            j = ligne["jugement"] or {}
            fidelite = f"fidélité {j['affirmations_soutenues']}/{j['affirmations']}" if j else ""
            print(f"[{i}/{len(lot)}] {config:8} {q['id']}  {ligne.get('latence_s', 0):5.1f} s  "
                  f"{'abstention' if ligne['abstention'] else 'réponse'}  {fidelite}  {ligne['erreur'] or ''}")
            time.sleep(args.pause)

    lignes = [x for x in lire_en_cours(args.en_cours) if x["id"] in {q["id"] for q in questions}
              and x["config"] in args.configs]
    if len(lignes) < len(questions) * len(args.configs):
        print(f"{len(lignes)}/{len(questions) * len(args.configs)} réponses : relancer pour continuer.")
        return
    niveaux = {q["id"]: q["niveau_attendu"] for q in questions if q.get("niveau_attendu")}
    couverture = couverture_rcp(questions, list(charger_payloads(args.mode).values()))
    resultats = {"configs": {c: {"moyennes": resumer([x for x in lignes if x["config"] == c], niveaux, couverture),
                                 "details": [x for x in lignes if x["config"] == c]} for c in args.configs}}
    llm_info = LLMCompatibleOpenAI(args.llm)
    meta = {"date": datetime.now().isoformat(timespec="seconds"), "commit": commit_courant(),
            "commits_des_reponses": sorted({x["commit"] for x in lignes}), "mode": args.mode,
            "nb_questions": len(questions), "types": {t: sum(q.get("type") == t for q in questions)
                                                      for t in sorted({q.get("type") for q in questions})},
            "gold": str(args.gold.relative_to(RACINE)) if args.gold.is_relative_to(RACINE) else args.gold.name,
            "fournisseur": llm_info.fournisseur.nom, "modele": llm_info.modele,
            "modele_juge": args.modele_juge or llm_info.modele, "k_naif": K_NAIF,
            "questions_sans_couverture_rcp": sorted(i for i, ok in couverture.items() if not ok),
            "note": "juge = LLM ; même modèle que le générateur sauf --modele-juge (biais possible). "
                    "Échantillon de 30 réponses citées à vérifier à la main (…_echantillon.csv)."}
    print(f"résultats : {enregistrer(resultats, meta, lignes, args.resultats)}")


if __name__ == "__main__":
    main()
