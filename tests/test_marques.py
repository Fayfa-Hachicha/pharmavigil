"""Noms commerciaux du corpus : la substance vient des notices, pas du LLM."""
from agent.graph import construire_graphe, repondre
from agent.nodes.router import Routage, message_router, molecules_reconnues
from rag.marques import marques_citees, marques_du_corpus
from tests.test_agent import FauxLLM, FauxRetriever

SPECIALITES = [
    ("Lixiana 15 mg comprimés pelliculés / Lixiana 30 mg comprimés pelliculés", ["EDOXABAN"]),
    ("DAFALGAN 500 mg, gélule", ["PARACETAMOL"]),
    ("DAFALGAN CODEINE, comprimé pelliculé", ["PARACETAMOL", "CODEINE"]),
    ("AMILORIDE HYDROCHLOROTHIAZIDE TEVA 5 mg/50 mg, comprimé", ["HYDROCHLOROTHIAZIDE"]),
    ("PARACETAMOL BIOGARAN 500 mg, comprimé", ["PARACETAMOL"]),
    ("BACTRIM, solution injectable", ["SULFAMETHOXAZOLE"]),
    ("BI PROFENID LP 100 mg, comprimé", ["KETOPROFENE"]),
    ("CADUET 10 mg/10 mg, comprimé pelliculé", ["AMLODIPINE", "ATORVASTATINE"]),
]
MARQUES = marques_du_corpus([{"drug_name": n, "molecules": m} for n, m in SPECIALITES])


def test_marques_du_corpus():
    assert MARQUES == {"LIXIANA": ["EDOXABAN"], "DAFALGAN": ["PARACETAMOL"], "BACTRIM": ["SULFAMETHOXAZOLE"],
                       "CADUET": ["AMLODIPINE", "ATORVASTATINE"]}
    assert marques_citees("Bactrim et lixiana, ensemble ?", MARQUES) == {
        "BACTRIM": ["SULFAMETHOXAZOLE"], "LIXIANA": ["EDOXABAN"]}


def test_la_marque_l_emporte_sur_le_llm():
    question = "Le Lixiana peut-il provoquer un choc allergique ?"
    assert molecules_reconnues(question, ["dabigatran"], MARQUES) == ["EDOXABAN"]
    assert "Lixiana = édoxaban" in message_router(question, MARQUES)
    assert message_router("Posologie du paracétamol ?", MARQUES) == "Posologie du paracétamol ?"
    # marque absente du corpus à côté d'une marque connue : le LLM complète
    assert molecules_reconnues("Lixiana avec Kardégic ?", ["édoxaban", "acide acétylsalicylique"], MARQUES) == [
        "EDOXABAN", "ACIDE ACETYLSALICYLIQUE"]


def test_dans_le_graphe():
    llm = FauxLLM([Routage(type_question="info_generale", demande_personnalisee=False, dci=["dabigatran"])])
    etat = repondre(construire_graphe(llm, FauxRetriever([]), marques=MARQUES), "Posologie du Lixiana ?")
    assert etat["molecules"] == ["EDOXABAN"]
