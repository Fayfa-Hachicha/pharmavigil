"""Benchmark de génération : RAG naïf contre agent complet, notés par un LLM-juge (plan, section 8).

    python -m eval.run_generation --n 16                      # 16 questions, 4 par type
    python -m eval.run_generation --n 16                      # même commande : reprend là où le quota s'est arrêté
    python -m eval.run_generation --n 150 --retriever hybride # jeu complet (plusieurs jours avec l'offre gratuite)
    python -m eval.run_generation --llm ollama --modele pharmavigil-qwen2.5-7b --configs agent \
        --gold eval/gold/benchmark_100.jsonl --n 100 --retriever hybride --sortie generation_benchmark100
        # LLM local (eval/llm_local.py), sans quota ; résultats réécrits après chaque mesure

Configurations :
- rag_naif : une recherche sans filtre (K_NAIF passages), un seul appel au LLM, sans vérification ;
- agent    : le graphe complet, branché comme dans l'API (outils, noms commerciaux, vérification des citations).
Même LLM, même retriever et même limite de contexte pour les deux.

Métriques :
- fidelite             : part des phrases soutenues par les passages fournis, moyenne par réponse (juge) ;
- exactitude_citations : part des phrases citées dont les passages cités soutiennent vraiment le contenu ; une
                         citation vers un passage inexistant compte comme fausse (juge + contrôle structurel) ;
- couverture_citations : part des phrases qui portent une citation (sans LLM) ; les phrases sans citation n'entrent pas
                         dans exactitude_citations ;
- pertinence           : la réponse traite-t-elle la question ? 0, 0,5 ou 1 (juge), questions répondables ;
- accord_reference     : accord avec `reference_answer`, quand elle existe, 0, 0,5 ou 1 (juge) ;
- niveau_exact         : niveau officiel du thésaurus présent dans la réponse (interactions, sans LLM) ;
- abstention_precision, abstention_rappel : sur les questions non répondables ; fausses_abstentions : part des
  questions répondables laissées sans réponse.
Une métrique sans question concernée est absente du résultat, jamais mise à zéro. Les scores du juge ne portent que
sur les réponses données : les lire avec `fausses_abstentions`.

Reprise : chaque mesure finie est ajoutée au journal (data/, non versionné) et n'est pas refaite. Une erreur du
fournisseur (quota) n'est ni une abstention ni un résultat : la question reste à mesurer.

Le juge est par défaut d'une autre famille que le modèle évalué, pour qu'il ne note pas ses propres réponses. Il peut
se tromper : `--export-verification` écrit un échantillon de phrases citées à contrôler à la main.
"""
import argparse
import csv
import functools
import json
import os
import random
import re
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from agent.llm import ErreurLLM
from agent.nodes.grade_evidence import limiter
from agent.nodes.verify_citations import MOTS_NIVEAU
from agent.prompts import AVERTISSEMENT, formater_passages
from eval.run_latency import Compteur, centile
from eval.run_retrieval import GOLD, RESULTATS, commit_courant
from rag.citations import _a_verifier, decouper_phrases, numeros_cites

RACINE = Path(__file__).resolve().parents[1]
GOLD_COMPLEMENT = RACINE / "eval" / "gold" / "questions_interactions_abstention.jsonl"
JOURNAL = RACINE / "data" / "processed" / "generation_journal.jsonl"
VERIFICATION = RACINE / "eval" / "verification"
CONFIGS = ["rag_naif", "agent"]
JUGE = "qwen/qwen3.8-27b"
K_NAIF = 5
MAX_ERREURS = 2                  # erreurs de suite avant l'arrêt : le quota du jour est sans doute épuisé
MAX_ERREURS_LOCAL = 10           # LLM local : pas de quota, une erreur vient d'une sortie invalide ; on continue
ABSENT = "Cette information ne figure pas dans les notices disponibles."

NAIF = f"""Tu réponds en français à une question sur les médicaments, uniquement à partir des passages numérotés \
fournis. Cite le passage utilisé après chaque information, au format [n]. Si les passages ne contiennent pas la \
réponse, écris seulement : « {ABSENT} »"""

CONSIGNE_JUGE = """Tu évalues la réponse d'un assistant à une question sur les médicaments. Tu reçois la question, des \
passages numérotés de notices officielles, parfois une réponse de référence, et les phrases numérotées de la réponse. \
Ne te sers d'aucune connaissance extérieure.

Pour chaque phrase, dans l'ordre (`phrases`) :
- `numero` : son numéro ;
- `soutenue` : true si tout son contenu se trouve dans les passages (même sens, mêmes chiffres, même population, même \
niveau de risque) ; une reformulation fidèle est acceptée ;
- `citation_correcte` : true si les passages qu'elle cite, pris ensemble, soutiennent son contenu ; false si elle ne \
cite rien.
Une phrase qui dit qu'une information ne figure pas dans les passages est soutenue si c'est vrai.

Pour la réponse entière :
- `pertinence` : 2 si elle répond à la question posée, 1 si elle y répond en partie, 0 sinon ;
- `accord_reference` : 2 si elle dit la même chose que la réponse de référence pour l'essentiel, 1 en partie, 0 si elle \
la contredit ou passe à côté ; des détails en plus ne comptent pas comme un désaccord. 0 sans réponse de référence.
- `remarque` : le principal défaut en une phrase courte, vide s'il n'y en a pas."""


class JugementPhrase(BaseModel):
    numero: int
    soutenue: bool
    citation_correcte: bool


class Jugement(BaseModel):
    phrases: list[JugementPhrase]
    pertinence: int = Field(description="0, 1 ou 2")
    accord_reference: int = Field(description="0, 1 ou 2")
    remarque: str


# ---------------------------------------------------------------- Questions

def lire_gold(chemins: list[Path]) -> list[dict]:
    questions = []
    for chemin in chemins:
        with open(chemin, encoding="utf-8") as f:
            questions += [json.loads(ligne) for ligne in f if ligne.strip()]
    return questions


def echantillon(questions: list[dict], n: int, graine: int = 0) -> list[dict]:
    """n questions tirées au sort, en alternant les types : un arrêt en cours de route laisse un mélange équilibré.
    Le tirage de n questions est le début de celui de n + 1 : agrandir l'échantillon garde les mesures faites."""
    par_type: dict[str, list[dict]] = {}
    for q in questions:
        par_type.setdefault(q["type"], []).append(q)
    for type_question, groupe in par_type.items():
        random.Random(f"{graine}-{type_question}").shuffle(groupe)
    melange = []
    while any(par_type.values()):
        melange += [groupe.pop(0) for groupe in par_type.values() if groupe]
    return melange[:n]


# ---------------------------------------------------------------- Réponses

def repondre_naif(llm, retriever, question: str) -> dict:
    passages = limiter(retriever.rechercher(question, k=K_NAIF))
    texte = llm.rediger(NAIF, f"Passages :\n\n{formater_passages(passages)}\n\nQuestion : {question}")
    texte = re.sub(r"【(\d+)[^】]*】", r"[\1]", texte)         # gpt-oss écrit parfois ses citations 【1】
    absent = ABSENT.rstrip(".").lower() in texte.lower() and not numeros_cites(texte)
    return {"reponse": texte, "passages_retenus": passages, "abstention": "information_absente" if absent else None}


def repondre_agent(graphe, question: str) -> dict:
    from agent.graph import repondre
    etat = repondre(graphe, question)
    if etat.get("erreur"):           # y compris quand le texte officiel a remplacé la rédaction : pas le cas normal
        raise ErreurLLM(etat["erreur"])
    return etat


# ---------------------------------------------------------------- Notes

def phrases_a_juger(reponse: str) -> list[str]:
    return [p for p in decouper_phrases(reponse.replace(AVERTISSEMENT, "")) if _a_verifier(p)]


def message_juge(question: dict, passages: list, phrases: list[str]) -> str:
    reference = question.get("reference_answer") or "(aucune)"
    liste = "\n".join(f"({i}) {p}" for i, p in enumerate(phrases, start=1))
    return (f"Passages :\n\n{formater_passages(passages)}\n\nQuestion : {question['question']}\n\n"
            f"Réponse de référence : {reference}\n\nPhrases de la réponse à évaluer :\n{liste}")


def noter(juge, question: dict, etat: dict) -> dict:
    """Notes d'une réponse. Une phrase oubliée par le juge est une erreur, pas une phrase fausse."""
    passages, reponse = etat["passages_retenus"], etat["reponse"]
    phrases = phrases_a_juger(reponse)
    if not phrases:
        raise ErreurLLM("réponse sans phrase à évaluer")
    for _ in range(2):                                       # un second essai si le juge saute une phrase
        jugement = juge.structurer(CONSIGNE_JUGE, message_juge(question, passages, phrases), Jugement)
        avis = {p.numero: p for p in jugement.phrases}
        if set(avis) == set(range(1, len(phrases) + 1)):
            break
    else:
        raise ErreurLLM("le juge n'a pas noté chaque phrase")
    lignes = []
    for i, phrase in enumerate(phrases, start=1):
        cites = numeros_cites(phrase)
        existe = all(1 <= n <= len(passages) for n in cites)
        lignes.append({"phrase": phrase, "cites": cites, "soutenue": avis[i].soutenue,
                       "citation_correcte": bool(cites) and existe and avis[i].citation_correcte})
    citees = [x for x in lignes if x["cites"]]
    notes = {"fidelite": sum(x["soutenue"] for x in lignes) / len(lignes),
             "phrases": len(lignes), "phrases_citees": len(citees), "citations_correctes": sum(x["citation_correcte"] for x in citees)}
    if question["answerable"]:
        notes["pertinence"] = min(max(jugement.pertinence, 0), 2) / 2
        if question.get("reference_answer"):
            notes["accord_reference"] = min(max(jugement.accord_reference, 0), 2) / 2
    if question.get("niveau_attendu"):
        mot = MOTS_NIVEAU[question["niveau_attendu"]]
        notes["niveau_exact"] = float(mot in reponse.lower().replace("\u2011", "-").replace("contre indiq", "contre-indiq"))
    return {"notes": notes, "phrases": lignes, "remarque_juge": jugement.remarque}


def mesurer(question: dict, repondre, juge, compteur: Compteur | None = None) -> dict:
    avant = compteur.releve() if compteur else (0, 0, 0)
    debut = time.perf_counter()
    etat = repondre(question["question"])
    duree = time.perf_counter() - debut
    apres = compteur.releve() if compteur else (0, 0, 0)
    passages = etat.get("passages_retenus") or []
    mesure = {"id": question["id"], "type": question["type"], "answerable": question["answerable"],
              "question": question["question"], "reponse": etat["reponse"], "abstention": etat.get("abstention"),
              "passages": [{"chunk_id": p.chunk_id, "reference": p.reference()} for p in passages],
              "total_s": duree, "appels_llm": apres[0] - avant[0], "tokens_entree": apres[1] - avant[1],
              "tokens_sortie": apres[2] - avant[2], "notes": {}}
    if not mesure["abstention"]:
        mesure.update(noter(juge, question, etat))
    return mesure


def resumer(details: list[dict]) -> dict[str, float]:
    """Moyennes d'une configuration ; une métrique sans question concernée est absente."""
    moyennes: dict[str, float] = {}

    def ajouter(nom: str, numerateur: float, denominateur: float) -> None:
        if denominateur:
            moyennes[nom] = numerateur / denominateur

    def moyenne_des_notes(nom: str) -> None:
        valeurs = [d["notes"][nom] for d in details if nom in d["notes"]]
        ajouter(nom, sum(valeurs), len(valeurs))

    moyenne_des_notes("fidelite")
    ajouter("exactitude_citations", sum(d["notes"].get("citations_correctes", 0) for d in details),
            sum(d["notes"].get("phrases_citees", 0) for d in details))
    ajouter("couverture_citations", sum(d["notes"].get("phrases_citees", 0) for d in details),
            sum(d["notes"].get("phrases", 0) for d in details))
    for nom in ("pertinence", "accord_reference", "niveau_exact"):
        moyenne_des_notes(nom)
    abstentions = [d for d in details if d["abstention"]]
    impossibles = [d for d in details if not d["answerable"]]
    justes = sum(not d["answerable"] for d in abstentions)
    ajouter("abstention_precision", justes, len(abstentions))
    ajouter("abstention_rappel", justes, len(impossibles))
    ajouter("fausses_abstentions", len(abstentions) - justes, len(details) - len(impossibles))
    durees = [d["total_s"] for d in details]
    moyennes["latence_p50_s"], moyennes["latence_p95_s"] = centile(durees, 50), centile(durees, 95)
    for nom in ("appels_llm", "tokens_entree", "tokens_sortie"):
        ajouter(nom, sum(d[nom] for d in details), len(details))
    return moyennes


# ---------------------------------------------------------------- Journal et résultats

def lire_journal(chemin: Path, parametres: dict) -> dict[tuple[str, str], dict]:
    """Mesures déjà faites avec les mêmes paramètres (modèle, juge, retriever, passages)."""
    if not chemin.exists():
        return {}
    faites = {}
    with open(chemin, encoding="utf-8") as f:
        for ligne in f:
            if ligne.strip():
                x = json.loads(ligne)
                if x["parametres"] == parametres:
                    faites[(x["config"], x["mesure"]["id"])] = x
    return faites


def executer(questions: list[dict], repondeurs: dict, juge, compteur: Compteur | None, parametres: dict,
             journal: Path, commit: str, pause: float = 0.0, max_erreurs: int = MAX_ERREURS,
             apres_mesure: Callable[[dict], None] | None = None) -> tuple[dict[tuple[str, str], dict], bool]:
    """Mesure ce qui manque, question par question (les deux configurations à la suite, pour rester comparables).
    Renvoie (mesures, fini) ; `fini` est faux si une erreur a laissé des questions de côté.
    `apres_mesure(mesures)` est appelé après chaque mesure ajoutée au journal (sauvegarde au fil de l'eau)."""
    faites = lire_journal(journal, parametres)
    journal.parent.mkdir(parents=True, exist_ok=True)
    erreurs, fini = 0, True
    for q in questions:
        for config, repondre in repondeurs.items():
            if (config, q["id"]) in faites:
                continue
            try:
                mesure = mesurer(q, repondre, juge, compteur)
            except ErreurLLM as e:
                erreurs, fini = erreurs + 1, False
                print(f"{config:8} {q['id']}  non mesurée : {e}", flush=True)
                if erreurs >= max_erreurs:
                    print("Plusieurs erreurs de suite (quota ?) : arrêt. Relancer la même commande plus tard.")
                    return faites, False
                continue
            erreurs = 0
            x = {"config": config, "commit": commit, "parametres": parametres, "mesure": mesure}
            faites[(config, q["id"])] = x
            with open(journal, "a", encoding="utf-8") as f:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
            if apres_mesure:
                apres_mesure(faites)
            notes = " ".join(f"{k}={v:.2f}" for k, v in mesure["notes"].items())
            print(f"{config:8} {q['id']}  {mesure['total_s']:6.1f} s  {mesure['abstention'] or notes}", flush=True)
            time.sleep(pause)
    return faites, fini


def assembler(questions: list[dict], faites: dict, configs: list[str]) -> dict:
    """Seules les questions mesurées dans toutes les configurations comptent : la comparaison reste équitable."""
    communes = [q["id"] for q in questions if all((c, q["id"]) in faites for c in configs)]
    resultats = {}
    for c in configs:
        details = [faites[(c, i)]["mesure"] for i in communes]
        resultats[c] = {"moyennes": resumer(details) if details else {}, "details": details}
    return resultats


# Paramètres du run recopiés sur chaque ligne du CSV, pour qu'il reste lisible sans le JSON.
COLONNES_CONTEXTE = ("fournisseur", "modele", "juge", "retriever", "mode", "nb_questions", "commit")


def enregistrer(resultats: dict, meta: dict, dossier: Path = RESULTATS, nom: str | None = None) -> Path:
    """JSON + CSV dans `dossier`. `nom` fixe le nom des fichiers (réécrits à chaque sauvegarde d'un même run) ;
    sinon generation_<date>_<commit>. Écriture dans un fichier temporaire puis remplacement : un arrêt brutal
    laisse toujours la version précédente, complète."""
    dossier.mkdir(parents=True, exist_ok=True)
    base = dossier / (nom or f"generation_{datetime.now():%Y%m%d-%H%M}_{meta['commit']}")

    def ecrire(chemin: Path, remplir) -> None:
        temporaire = chemin.with_name(chemin.name + ".tmp")
        with open(temporaire, "w", encoding="utf-8", newline="") as f:
            remplir(f)
        os.replace(temporaire, chemin)

    ecrire(base.with_suffix(".json"),
           lambda f: json.dump({"meta": meta, "configs": resultats}, f, ensure_ascii=False, indent=2))
    colonnes = list(dict.fromkeys(c for r in resultats.values() for c in r["moyennes"]))
    contexte = [c for c in COLONNES_CONTEXTE if c in meta]

    def remplir_csv(f) -> None:
        ecrivain = csv.writer(f)
        ecrivain.writerow(["configuration", *colonnes, *contexte])
        for config, r in resultats.items():
            ecrivain.writerow([config, *(round(r["moyennes"][c], 6) if c in r["moyennes"] else "" for c in colonnes),
                               *(meta[c] for c in contexte)])

    ecrire(base.with_suffix(".csv"), remplir_csv)
    return base.with_suffix(".json")


def exporter_verification(resultats: dict, chemin: Path, n: int = 30, graine: int = 0) -> int:
    """Échantillon de phrases citées, avec l'avis du juge et une colonne vide pour l'avis humain."""
    lignes = [{"configuration": c, "question_id": d["id"], "phrase": x["phrase"],
               "passages_cites": " | ".join(d["passages"][i - 1]["reference"] for i in x["cites"]
                                            if 1 <= i <= len(d["passages"])),
               "juge": "oui" if x["citation_correcte"] else "non", "humain": "", "commentaire": ""}
              for c, r in resultats.items() for d in r["details"] for x in d.get("phrases", []) if x["cites"]]
    lignes = random.Random(graine).sample(lignes, min(n, len(lignes)))
    if lignes:
        chemin.parent.mkdir(parents=True, exist_ok=True)
        with open(chemin, "w", encoding="utf-8", newline="") as f:
            ecrivain = csv.DictWriter(f, fieldnames=list(lignes[0]))
            ecrivain.writeheader()
            ecrivain.writerows(lignes)
    return len(lignes)


def creer_llms(fournisseur: str | None, modele: str | None = None, juge: str | None = None):
    """(générateur, juge). Fournisseurs d'API (groq, meta, xai) : juge `juge`, sinon JUGE, chez le même fournisseur.
    « ollama » : serveur local (eval/llm_local.py) ; sans `juge`, le juge est le modèle du générateur."""
    if (fournisseur or "").strip().lower() == "ollama":
        from eval.llm_local import LLMOllama
        llm = LLMOllama(modele)
        return llm, LLMOllama(juge or llm.modele)
    from agent.llm import EFFORT_AGENT, LLMCompatibleOpenAI
    return (LLMCompatibleOpenAI(fournisseur, modele=modele, effort=EFFORT_AGENT),
            LLMCompatibleOpenAI(fournisseur, modele=juge or JUGE))


def decrire(questions: list[dict], faites: dict, configs: list[str], parametres: dict, commit: str, graine: int,
            local: bool) -> tuple[dict, dict]:
    """(résultats, meta) des questions mesurées dans toutes les configurations."""
    resultats = assembler(questions, faites, configs)
    details = resultats[configs[0]]["details"]
    mesurees = {d["id"] for d in details}
    par_type: dict[str, int] = {}
    for d in details:
        par_type[d["type"]] = par_type.get(d["type"], 0) + 1
    note = (f"{len(details)} questions, en partie au statut brouillon ; réponses notées par un "
            f"LLM-juge ({parametres['juge']}), sans contrôle humain ; ")
    note += "LLM local, aucune attente de quota" if local else "les latences incluent l'attente du quota"
    if parametres["juge"] == parametres["modele"]:
        note += (" ; limite : le générateur et le juge sont le même modèle, qui note donc ses propres réponses "
                 "(scores sans doute optimistes)")
    meta = {"date": datetime.now().isoformat(timespec="seconds"), "commit": commit, **parametres,
            "configs": configs, "nb_questions": len(details), "nb_demandees": len(questions),
            "questions_par_type": par_type, "graine": graine, "k_naif": K_NAIF,
            "commits_des_mesures": sorted({x["commit"] for (_, i), x in faites.items() if i in mesurees}),
            "note": note}
    return resultats, meta


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark de génération : RAG naïf contre agent")
    parser.add_argument("--n", type=int, default=16, help="nombre de questions, types alternés")
    parser.add_argument("--configs", nargs="+", default=CONFIGS, choices=CONFIGS,
                        help="--configs agent : agent seul, sans la comparaison avec le RAG naïf")
    parser.add_argument("--retriever", default="bm25", choices=["bm25", "dense", "hybride", "hybride+reranker"])
    parser.add_argument("--mode", default="section", choices=["section", "512", "1024"])
    parser.add_argument("--llm", help="fournisseur : groq, meta, xai ou ollama (LLM local, eval/llm_local.py) ; "
                                      "défaut : PHARMAVIGIL_FOURNISSEUR, sinon groq")
    parser.add_argument("--modele", help="modèle du générateur (défaut : celui du fournisseur ; ollama : OLLAMA_MODELE)")
    parser.add_argument("--juge", help=f"modèle du juge, chez le même fournisseur (défaut : {JUGE} ; "
                                       "ollama : le modèle du générateur)")
    parser.add_argument("--gold", type=Path, nargs="+", default=[GOLD, GOLD_COMPLEMENT])
    parser.add_argument("--graine", type=int, default=0)
    parser.add_argument("--journal", type=Path, default=JOURNAL)
    parser.add_argument("--sortie", help="nom fixe des résultats dans eval/results/ (sans extension), réécrits après "
                                         "chaque mesure ; relancer la même commande reprend et complète ce fichier")
    parser.add_argument("--pause", type=float, default=0.0, help="secondes entre deux mesures (quota par minute)")
    parser.add_argument("--export-verification", action="store_true",
                        help="écrire 30 phrases citées à contrôler à la main dans eval/verification/")
    args = parser.parse_args()

    from agent.graph import construire_graphe
    from mcp_server.tools.check_interaction import check_interaction
    from mcp_server.tools.extract_side_effects import extract_side_effects
    from rag.corpus import charger_payloads
    from rag.hybride import creer_retriever
    from rag.marques import marques_du_corpus

    questions = echantillon(lire_gold(args.gold), args.n, args.graine)
    local = (args.llm or "").strip().lower() == "ollama"
    llm, juge = creer_llms(args.llm, args.modele, args.juge)
    compteur = Compteur()
    compteur.brancher(llm)
    retriever = creer_retriever(args.retriever, args.mode)
    payloads = list(charger_payloads(args.mode).values())
    graphe = construire_graphe(llm, retriever, outil_interaction=functools.partial(check_interaction, payloads),
                               outil_effets=functools.partial(extract_side_effects, payloads),
                               marques=marques_du_corpus(payloads))
    repondeurs = {"rag_naif": functools.partial(repondre_naif, llm, retriever),
                  "agent": functools.partial(repondre_agent, graphe)}
    parametres = {"fournisseur": llm.fournisseur.nom, "modele": llm.modele, "juge": juge.modele,
                  "retriever": args.retriever, "mode": args.mode}
    commit = commit_courant()

    def sauver(faites: dict) -> Path | None:
        resultats, meta = decrire(questions, faites, args.configs, parametres, commit, args.graine, local)
        if not resultats[args.configs[0]]["details"]:
            return None
        return enregistrer(resultats, meta, nom=args.sortie)

    faites, fini = executer(questions, {c: repondeurs[c] for c in args.configs}, juge, compteur, parametres,
                            args.journal, commit, args.pause, max_erreurs=MAX_ERREURS_LOCAL if local else MAX_ERREURS,
                            apres_mesure=sauver if args.sortie else None)
    chemin = sauver(faites)
    if chemin is None:
        raise SystemExit("Aucune question mesurée dans toutes les configurations : rien à enregistrer.")
    print(f"\n{'terminé' if fini else 'INCOMPLET : relancer la même commande'} ; résultats : {chemin.relative_to(RACINE)}")
    if args.export_verification:
        resultats, _ = decrire(questions, faites, args.configs, parametres, commit, args.graine, local)
        cible = VERIFICATION / f"{chemin.stem}.csv"
        print(f"{exporter_verification(resultats, cible, graine=args.graine)} phrases à contrôler : {cible.relative_to(RACINE)}")


if __name__ == "__main__":
    main()
