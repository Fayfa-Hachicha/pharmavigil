"""Tests du graphe LangGraph avec un faux LLM et un faux retriever (ni réseau, ni Qdrant)."""
from collections import defaultdict

import pytest

from agent.graph import construire_graphe, repondre
from agent.llm import ErreurLLM
from agent.nodes.grade_evidence import Evaluation
from agent.nodes.retrieve import fusionner, recherches
from agent.nodes.router import Routage, molecules_reconnues
from agent.nodes.verify_citations import Verification
from agent.prompts import AVERTISSEMENT
from rag.types import Passage, correspond


def passage(chunk_id, texte, molecule="PARACETAMOL", section_num="4.2", score=0.8, text_hash=None):
    return Passage(chunk_id=chunk_id, texte=texte, score=score, meta={
        "chunk_id": chunk_id, "text": texte, "drug_name": "DOLIPRANE 1000 mg, comprimé", "molecules": [molecule],
        "source": "ANSM", "doc_type": "rcp", "section": "4.2. Posologie", "section_num": section_num,
        "page": None, "url": "https://base-donnees-publique.medicaments.gouv.fr/x", "text_hash": text_hash or chunk_id,
    })


PASSAGES = [
    passage("a" * 16, "Chez l'adulte, la posologie usuelle est de 1 g par prise."),
    passage("b" * 16, "Ne pas dépasser 3 g par jour sans avis médical."),
    passage("c" * 16, "Conserver à une température ne dépassant pas 30 °C."),
]


class FauxRetriever:
    def __init__(self, passages=PASSAGES):
        self.passages = passages
        self.appels = []

    def rechercher(self, requete, filtres=None, k=5):
        self.appels.append((requete, filtres))
        return [p for p in self.passages if correspond(p.meta, {k: v for k, v in (filtres or {}).items()
                                                                if k == "molecules"})][:k]


class FauxLLM:
    """Renvoie, pour chaque schéma, les réponses prévues dans l'ordre ; rediger renvoie les textes prévus."""

    def __init__(self, structures=None, textes=None):
        self.structures = defaultdict(list)
        for objet in structures or []:
            self.structures[type(objet)].append(objet)
        self.textes = list(textes or [])
        self.appels = []

    def structurer(self, systeme, message, schema):
        self.appels.append(schema.__name__)
        reponse = self.structures[schema].pop(0)
        if isinstance(reponse, Exception):
            raise reponse
        return reponse

    def rediger(self, systeme, message):
        self.appels.append("rediger")
        return self.textes.pop(0)


ROUTAGE_POSOLOGIE = Routage(type_question="info_generale", demande_personnalisee=False, dci=["paracétamol"])
BONNE_REPONSE = "Chez l'adulte, la posologie usuelle est de 1 g par prise [1]. Ne pas dépasser 3 g par jour [2]."
OK = Verification(affirmations_non_soutenues=[], raisons=[])


def test_chemin_nominal():
    llm = FauxLLM([ROUTAGE_POSOLOGIE, Evaluation(pertinents=[1, 2], suffisant=True), OK], [BONNE_REPONSE])
    etat = repondre(construire_graphe(llm, FauxRetriever()), "Quelle est la posologie du Doliprane chez l'adulte ?")

    assert etat["abstention"] is None
    assert etat["molecules"] == ["PARACETAMOL"]
    assert etat["reponse"] == f"{BONNE_REPONSE}\n\n{AVERTISSEMENT}"
    assert [s["numero"] for s in etat["sources"]] == [1, 2]
    assert etat["sources"][0]["chunk_id"] == "a" * 16
    assert etat["tentatives"] == 1


def test_hors_sujet_sans_recherche():
    llm = FauxLLM([Routage(type_question="hors_sujet", demande_personnalisee=False, dci=[])])
    retriever = FauxRetriever()
    etat = repondre(construire_graphe(llm, retriever), "Quel temps fera-t-il demain ?")
    assert etat["abstention"] == "hors_sujet"
    assert retriever.appels == []


def test_demande_personnalisee_refusee():
    llm = FauxLLM([Routage(type_question="info_generale", demande_personnalisee=True, dci=["paracétamol"])])
    etat = repondre(construire_graphe(llm, FauxRetriever()), "Je pèse 50 kg, combien de Doliprane dois-je prendre ?")
    assert etat["abstention"] == "personnalise"
    assert "médecin" in etat["reponse"]


def test_aucun_passage():
    llm = FauxLLM([ROUTAGE_POSOLOGIE])
    etat = repondre(construire_graphe(llm, FauxRetriever(passages=[])), "Posologie du paracétamol ?")
    assert etat["abstention"] == "aucun_passage"
    assert etat["reponse"].startswith("Cette information ne figure pas dans les notices disponibles.")


def test_preuves_insuffisantes():
    llm = FauxLLM([ROUTAGE_POSOLOGIE, Evaluation(pertinents=[3], suffisant=False)])
    etat = repondre(construire_graphe(llm, FauxRetriever()), "Le paracétamol est-il remboursé ?")
    assert etat["abstention"] == "preuves_insuffisantes"
    assert "rediger" not in llm.appels


def test_seuil_de_score():
    llm = FauxLLM([ROUTAGE_POSOLOGIE])
    etat = repondre(construire_graphe(llm, FauxRetriever(), seuil_score=0.9), "Posologie du paracétamol ?")
    assert etat["abstention"] == "aucun_passage"


def test_citation_invalide_puis_corrigee():
    llm = FauxLLM([ROUTAGE_POSOLOGIE, Evaluation(pertinents=[1, 2], suffisant=True), OK],
                  ["La posologie usuelle chez l'adulte est de 1 g par prise [5].", BONNE_REPONSE])
    etat = repondre(construire_graphe(llm, FauxRetriever()), "Posologie du paracétamol chez l'adulte ?")
    assert etat["abstention"] is None
    assert etat["tentatives"] == 2
    # la vérification par le LLM n'a lieu que pour la réponse structurellement valide
    assert llm.appels.count("Verification") == 1


def test_affirmation_non_soutenue_puis_abstention():
    non = Verification(affirmations_non_soutenues=["Ne pas dépasser 3 g par jour [2]."], raisons=["chiffre faux"])
    llm = FauxLLM([ROUTAGE_POSOLOGIE, Evaluation(pertinents=[1, 2], suffisant=True), non, non, non],
                  [BONNE_REPONSE] * 3)
    etat = repondre(construire_graphe(llm, FauxRetriever()), "Posologie du paracétamol chez l'adulte ?")
    assert etat["tentatives"] == 3  # 1 génération + 2 régénérations
    assert etat["abstention"] == "citations_invalides"
    assert etat["sources"] == []


def test_erreur_llm_donne_une_abstention():
    llm = FauxLLM()
    llm.structures[Routage] = [ErreurLLM("panne")]
    etat = repondre(construire_graphe(llm, FauxRetriever()), "Posologie du paracétamol ?")
    assert etat["abstention"] == "erreur_llm"


def test_molecules_reconnues_par_nom_et_dci():
    assert molecules_reconnues("Puis-je prendre de l'Advil avec de la warfarine ?", ["ibuprofène", "warfarine"]) \
        == ["WARFARINE", "IBUPROFENE"]
    assert molecules_reconnues("Et le Doliprane ?", ["molécule inconnue"]) == []


@pytest.mark.parametrize("type_question, sections", [
    ("effets_indesirables", ["4.8", "4"]), ("interaction", ["4.5", "2"]), ("info_generale", None)])
def test_filtres_par_type(type_question, sections):
    etat = {"question": "q", "type_question": type_question, "molecules": ["IBUPROFENE", "WARFARINE"]}
    liste = recherches(etat)
    assert [f["molecules"] for _, f in liste] == ["IBUPROFENE", "WARFARINE"]
    assert all(f.get("section_num") == sections for _, f in liste)
    if type_question == "interaction":
        assert "warfarine" in liste[0][0] and "ibuprofène" in liste[1][0]


def test_fusion_alterne_et_deduplique():
    a = [passage("1" * 16, "x", text_hash="h1"), passage("2" * 16, "y", text_hash="h2")]
    b = [passage("3" * 16, "x bis", text_hash="h1"), passage("4" * 16, "z", text_hash="h4")]
    assert [p.chunk_id for p in fusionner([a, b])] == ["1" * 16, "2" * 16, "4" * 16]
