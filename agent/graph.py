"""Graphe LangGraph de l'agent PharmaVigil.

    router ──► retrieve ──► grade_evidence ──► generate ──► verify_citations ──► FIN
      │                          │               ▲               │
      │                          │               └── à corriger ─┤ (au plus 2 fois)
      └── hors sujet /           └── preuves                     │
          personnalisé               insuffisantes ──► abstain ◄─┘ citations toujours invalides

Question d'interaction entre au moins deux molécules, si `outil_interaction` est donné :
retrieve ──► check_interaction (thésaurus ANSM, nodes/check_interaction.py) ──► grade_evidence.
Question sur les effets indésirables d'une molécule reconnue, si `outil_effets` est donné :
retrieve ──► effets_indesirables (tableau par fréquence, nodes/effets_indesirables.py) ──► grade_evidence.
Si la rédaction échoue alors qu'un de ces outils a donné l'information, la réponse reprend le texte officiel
(nodes/repli_officiel.py) au lieu d'une abstention. Il le reprend aussi, sans rédaction, quand le niveau d'une
interaction dépend de la dose ou de la situation.

Le LLM et le retriever sont injectés : `construire_graphe(llm, retriever)`. Le retriever est soit appelé
directement (hybride, bm25, dense), soit l'outil MCP search_leaflets (`--retriever mcp`, même protocole :
agent/mcp_client.py).

    python -m agent.graph "Quelle est la posologie du paracétamol chez l'adulte ?"
"""
import argparse
import functools
import json

from langgraph.graph import END, START, StateGraph

from agent.llm import EFFORT_AGENT, LLM, ErreurLLM, LLMCompatibleOpenAI
from agent.nodes import (
    abstain,
    check_interaction,
    effets_indesirables,
    generate,
    grade_evidence,
    repli_officiel,
    retrieve,
    router,
    verify_citations,
)
from agent.nodes.check_interaction import OutilInteraction
from agent.nodes.effets_indesirables import OutilEffets
from agent.nodes.grade_evidence import niveau_selon_cas
from agent.nodes.repli_officiel import passages_officiels
from agent.prompts import AVERTISSEMENT
from agent.state import EtatAgent
from rag.types import Retriever


def _abstenir_si_erreur_llm(noeud):
    """Une erreur du LLM (refus, panne d'API) ne fait pas planter l'agent : il s'abstient."""
    @functools.wraps(noeud)
    def enveloppe(etat: EtatAgent) -> EtatAgent:
        try:
            return noeud(etat)
        except ErreurLLM as e:
            return {"abstention": "erreur_llm", "erreur": str(e)}
    return enveloppe


def apres_router(etat: EtatAgent) -> str:
    if etat.get("abstention") or etat.get("type_question") == "hors_sujet" or etat.get("demande_personnalisee"):
        return "abstain"
    return "retrieve"


def apres_retrieve(etat: EtatAgent) -> str:
    if etat.get("type_question") == "interaction" and len(etat.get("molecules") or []) >= 2:
        return "check_interaction"
    if etat.get("type_question") == "effets_indesirables" and etat.get("molecules"):
        return "effets_indesirables"
    return "grade_evidence"


def apres_grade(etat: EtatAgent) -> str:
    if etat.get("abstention"):
        return "abstain"
    return "repli_officiel" if niveau_selon_cas(etat) else "generate"


def echec_redaction(etat: EtatAgent) -> str:
    return "repli_officiel" if passages_officiels(etat) else "abstain"


def apres_generate(etat: EtatAgent) -> str:
    return echec_redaction(etat) if etat.get("abstention") else "verify_citations"


def apres_verification(etat: EtatAgent) -> str:
    if etat.get("abstention"):
        return echec_redaction(etat)
    return "generate" if etat.get("retour_verification") else "fin"


def finaliser(etat: EtatAgent) -> EtatAgent:
    """Ajoute l'avertissement « consultez un professionnel de santé » à une réponse vérifiée."""
    return {"reponse": f"{etat['reponse']}\n\n{AVERTISSEMENT}"}


def construire_graphe(llm: LLM, retriever: Retriever, seuil_score: float | None = None,
                      outil_interaction: OutilInteraction | None = None,
                      outil_effets: OutilEffets | None = None,
                      marques: dict[str, list[str]] | None = None):
    """`outil_interaction(a, b)` : outil check_interaction ; `outil_effets(molecule)` : outil extract_side_effects.
    Sans eux, ces questions passent seulement par la recherche dans les notices.
    `marques` : substance de chaque nom commercial du corpus (rag/marques.py), pour ne pas la demander au LLM."""
    g = StateGraph(EtatAgent)
    g.add_node("router", _abstenir_si_erreur_llm(functools.partial(router, llm=llm, marques=marques)))
    g.add_node("retrieve", functools.partial(retrieve, retriever=retriever))
    g.add_node("grade_evidence", _abstenir_si_erreur_llm(
        functools.partial(grade_evidence, llm=llm, seuil_score=seuil_score)))
    g.add_node("generate", _abstenir_si_erreur_llm(functools.partial(generate, llm=llm)))
    g.add_node("verify_citations", _abstenir_si_erreur_llm(functools.partial(verify_citations, llm=llm)))
    g.add_node("repli_officiel", repli_officiel)
    g.add_node("abstain", abstain)
    g.add_node("finaliser", finaliser)

    g.add_edge(START, "router")
    g.add_conditional_edges("router", apres_router, ["retrieve", "abstain"])
    outils = {}
    if outil_interaction is not None:
        outils["check_interaction"] = functools.partial(check_interaction, outil=outil_interaction)
    if outil_effets is not None:
        outils["effets_indesirables"] = functools.partial(effets_indesirables, outil=outil_effets, retriever=retriever)
    for nom, noeud in outils.items():
        g.add_node(nom, noeud)
        g.add_edge(nom, "grade_evidence")

    def apres_retrieve_avec_outils(etat: EtatAgent) -> str:
        suite = apres_retrieve(etat)
        return suite if suite in outils else "grade_evidence"

    g.add_conditional_edges("retrieve", apres_retrieve_avec_outils, [*outils, "grade_evidence"])
    g.add_conditional_edges("grade_evidence", apres_grade, ["generate", "repli_officiel", "abstain"])
    g.add_conditional_edges("generate", apres_generate, ["verify_citations", "repli_officiel", "abstain"])
    g.add_conditional_edges("verify_citations", apres_verification,
                            {"generate": "generate", "repli_officiel": "repli_officiel", "abstain": "abstain",
                             "fin": "finaliser"})
    g.add_edge("repli_officiel", "finaliser")
    g.add_edge("finaliser", END)
    g.add_edge("abstain", END)
    return g.compile()


def repondre(graphe, question: str) -> EtatAgent:
    return graphe.invoke({"question": question, "tentatives": 0, "abstention": None})


def main() -> None:
    parser = argparse.ArgumentParser(description="Poser une question à l'agent PharmaVigil")
    parser.add_argument("question")
    parser.add_argument("--mode", default="section", choices=["section", "512", "1024"])
    parser.add_argument("--retriever", default="hybride", choices=["hybride", "bm25", "dense", "mcp"],
                        help="hybride : dense + BM25 fusionnés par RRF (défaut) ; bm25 : sans modèle d'embeddings ; "
                             "mcp : outil search_leaflets du serveur MCP (voir agent/mcp_client.py)")
    parser.add_argument("--mcp-url", help="avec --retriever mcp : serveur HTTP déjà lancé "
                                          "(sinon le serveur est lancé en stdio)")
    parser.add_argument("--dense", default="local", choices=["local", "qdrant"],
                        help="partie dense : cache numpy local (défaut, sans Docker) ou collection Qdrant")
    parser.add_argument("--llm", choices=["meta", "groq", "xai"],
                        help="fournisseur du LLM (défaut : PHARMAVIGIL_FOURNISSEUR, sinon groq)")
    parser.add_argument("--json", action="store_true", help="afficher l'état final complet en JSON")
    args = parser.parse_args()

    if args.retriever == "mcp":
        from agent.mcp_client import RetrieverMCP
        retriever = RetrieverMCP(url=args.mcp_url)
        marques = None                                   # corpus lu par le serveur, pas par ce processus
        outil, outil_effets = retriever.check_interaction, retriever.extract_side_effects
    else:
        from mcp_server.tools.check_interaction import check_interaction as outil_direct
        from mcp_server.tools.extract_side_effects import extract_side_effects
        from rag.corpus import charger_payloads
        from rag.hybride import creer_retriever
        from rag.marques import marques_du_corpus
        retriever = creer_retriever(args.retriever, args.mode, args.dense)
        payloads = list(charger_payloads(args.mode).values())
        outil = functools.partial(outil_direct, payloads)
        marques = marques_du_corpus(payloads)
        outil_effets = functools.partial(extract_side_effects, payloads)
    graphe = construire_graphe(LLMCompatibleOpenAI(args.llm, effort=EFFORT_AGENT), retriever,
                               outil_interaction=outil, outil_effets=outil_effets, marques=marques)
    etat = repondre(graphe, args.question)

    if args.json:
        sortie = {k: v for k, v in etat.items() if k not in ("passages", "passages_retenus")}
        print(json.dumps(sortie, ensure_ascii=False, indent=2))
        return
    print(etat["reponse"])
    for s in etat.get("sources", []):
        print(f"\n[{s['numero']}] {s['reference']}\n    {s['url']}\n    « {s['extrait']} »")
    if etat.get("abstention"):
        print(f"\n(abstention : {etat['abstention']})")
    if etat.get("erreur"):
        print(f"(détail : {etat['erreur']})")


if __name__ == "__main__":
    main()
