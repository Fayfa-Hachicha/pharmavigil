"""Tests du graphe LangGraph avec un faux LLM et un faux retriever (ni réseau, ni Qdrant)."""
from collections import defaultdict

import pytest

from agent.graph import construire_graphe, repondre
from agent.llm import ErreurLLM
from agent.nodes.grade_evidence import Evaluation, limiter
from agent.nodes.retrieve import fusionner, recherches, substance_seule_d_abord
from agent.nodes.router import Routage, molecules_reconnues
from agent.nodes.verify_citations import Verification
from agent.prompts import AVERTISSEMENT, message_verify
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


def test_regeneration_avec_la_reponse_precedente():
    faux = Verification(affirmations_non_soutenues=["Ne pas dépasser 4 g par jour [2]."], raisons=["4 g au lieu de 3 g"])
    messages = []

    class Espion(FauxLLM):
        def rediger(self, systeme, message):
            messages.append(message)
            return super().rediger(systeme, message)

    mauvaise = "La posologie usuelle est de 1 g par prise [1]. Ne pas dépasser 4 g par jour [2]."
    llm = Espion([ROUTAGE_POSOLOGIE, Evaluation(pertinents=[1, 2], suffisant=True), faux, OK], [mauvaise, BONNE_REPONSE])
    etat = repondre(construire_graphe(llm, FauxRetriever()), "Posologie du paracétamol chez l'adulte ?")
    assert etat["abstention"] is None and etat["tentatives"] == 2
    assert "Réponse précédente" not in messages[0]
    assert mauvaise in messages[1] and "4 g au lieu de 3 g" in messages[1]


def test_verification_seulement_des_passages_cites():
    message = message_verify("La posologie est de 1 g [3].", PASSAGES, [3])
    assert "[3] DOLIPRANE" in message and "30 °C" in message       # le numéro ne change pas
    assert "3 g par jour" not in message


def test_passages_limites_sans_etre_coupes():
    longs = [passage(str(i) * 16, str(i) * taille) for i, taille in enumerate([5000, 5000, 3000, 500])]
    assert [len(p.texte) for p in limiter(longs, 9000)] == [5000, 3000, 500]
    assert limiter([longs[0]], 100) == [longs[0]]                   # au moins un passage
    llm = FauxLLM([ROUTAGE_POSOLOGIE, Evaluation(pertinents=[2], suffisant=True), OK], ["Texte exact de la notice [1]."])
    retriever = FauxRetriever([passage("a" * 16, "a" * 8000), passage("b" * 16, "b" * 8000), passage("c" * 16, "Utile.")])
    etat = repondre(construire_graphe(llm, retriever), "Posologie du paracétamol ?")
    assert etat["sources"][0]["chunk_id"] == "c" * 16               # les numéros suivent les passages gardés


def test_erreur_llm_donne_une_abstention():
    llm = FauxLLM()
    llm.structures[Routage] = [ErreurLLM("panne")]
    etat = repondre(construire_graphe(llm, FauxRetriever()), "Posologie du paracétamol ?")
    assert etat["abstention"] == "erreur_llm"


def test_molecules_reconnues_par_nom_et_dci():
    assert molecules_reconnues("Puis-je prendre de l'Advil avec de la warfarine ?", ["ibuprofène", "warfarine"]) \
        == ["WARFARINE", "IBUPROFENE"]
    assert molecules_reconnues("Et le Doliprane ?", ["molécule inconnue"]) == []


@pytest.mark.parametrize("type_question, rubrique, attendu", [
    ("effets_indesirables", "autre", [("rcp", ["4.8"]), ("notice", ["4"])]),
    ("interaction", "posologie", [("rcp", ["4.5"]), ("notice", ["2"])]),   # le type l'emporte
    ("info_generale", "posologie", [("rcp", ["4.2"]), ("notice", ["3"])]),
    ("info_generale", "autre", [(None, None)]),
])
def test_filtres_par_rubrique(type_question, rubrique, attendu):
    etat = {"question": "q", "type_question": type_question, "rubrique": rubrique,
            "molecules": ["IBUPROFENE", "WARFARINE"]}
    liste = recherches(etat)
    # une recherche par molécule et par type de document
    assert [f["molecules"] for _, f in liste] == [m for m in ["IBUPROFENE", "WARFARINE"] for _ in attendu]
    assert [(f.get("doc_type"), f.get("section_num")) for _, f in liste] == attendu * 2
    if type_question == "interaction":
        assert "warfarine" in liste[0][0] and "ibuprofène" in liste[-1][0]


def test_sans_molecule_ni_rubrique():
    assert recherches({"question": "q", "type_question": "info_generale"}) == [("q", {})]


def test_substance_seule_d_abord():
    actron = passage("1" * 16, "a")
    actron.meta["dci"] = "ACIDE ACETYLSALICYLIQUE / CAFEINE / PARACETAMOL"
    doliprane = passage("2" * 16, "d")
    doliprane.meta["dci"] = "PARACETAMOL"
    assert [p.chunk_id for p in substance_seule_d_abord([actron, doliprane])] == ["2" * 16, "1" * 16]


def test_fusion_alterne_et_deduplique():
    a = [passage("1" * 16, "x", text_hash="h1"), passage("2" * 16, "y", text_hash="h2")]
    b = [passage("3" * 16, "x bis", text_hash="h1"), passage("4" * 16, "z", text_hash="h4")]
    assert [p.chunk_id for p in fusionner([a, b], 8)] == ["1" * 16, "2" * 16, "4" * 16]
