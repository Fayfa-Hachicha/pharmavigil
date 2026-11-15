"""Benchmark de latence (faux graphe) et jeu d'annotation du classifieur (sans corpus)."""
from types import SimpleNamespace

from classifier.dataset import ANNOTATEURS, echantillonner, effets_uniques, repartir
from eval.run_latency import Compteur, centile, mesurer_question, resumer


def test_centile():
    assert centile([], 50) == 0.0
    assert centile([3.0, 1.0, 2.0], 50) == 2.0
    assert centile(list(range(1, 101)), 95) == 95
    assert centile([5.0], 95) == 5.0


def faux_llm(usages):
    reponses = iter(usages)
    completions = SimpleNamespace(create=lambda **_: SimpleNamespace(
        usage=SimpleNamespace(**dict(zip(("prompt_tokens", "completion_tokens"), next(reponses), strict=True)))))
    return SimpleNamespace(client=SimpleNamespace(chat=SimpleNamespace(completions=completions)))


class FauxGraphe:
    def __init__(self, llm):
        self.llm = llm

    def stream(self, etat, stream_mode):
        self.llm.client.chat.completions.create(model="x")
        yield {"router": {"type_question": "info_generale"}}
        yield {"retrieve": {"passages": []}}
        self.llm.client.chat.completions.create(model="x")
        yield {"generate": {"reponse": "…", "tentatives": 1}}
        yield {"abstain": {"abstention": "citations_invalides"}}


def test_mesure_et_resume():
    llm, compteur = faux_llm([(100, 10), (900, 90), (200, 20), (800, 80)]), Compteur()
    compteur.brancher(llm)
    graphe = FauxGraphe(llm)
    a, b = mesurer_question(graphe, "q1", compteur), mesurer_question(graphe, "q2", compteur)
    assert (a["appels_llm"], a["tokens_entree"], a["tokens_sortie"]) == (2, 1000, 100)
    assert (b["appels_llm"], b["tokens_entree"], b["tokens_sortie"]) == (2, 1000, 100)   # relevé par question
    assert set(a["noeuds_s"]) == {"router", "retrieve", "generate", "abstain"}
    assert a["abstention"] == "citations_invalides" and a["tentatives"] == 1
    assert a["total_s"] >= sum(a["noeuds_s"].values()) - 1e-6

    moyennes = resumer([a, b], prix_entree=1.0, prix_sortie=10.0)
    assert moyennes["appels_llm"] == 2 and moyennes["taux_abstention"] == 1.0
    assert moyennes["cout_usd"] == (1000 * 1.0 + 100 * 10.0) / 1e6
    assert moyennes["latence_p95_s"] >= moyennes["latence_p50_s"] > 0


def effet(libelle, gravite="bénin"):
    return SimpleNamespace(effet=libelle, classe_organe=None, frequence="rare", gravite=gravite)


def test_jeu_d_annotation():
    resultats = {"PARACETAMOL": [effet("Nausées"), effet("Urticaire", "modéré")],
                 "IBUPROFENE": [effet("nausees"), effet("Choc anaphylactique", "grave")]}
    uniques = effets_uniques(resultats)
    assert [u["effet"] for u in uniques] == ["Nausées", "Urticaire", "Choc anaphylactique"]   # doublon retiré
    assert uniques[0]["molecule"] == "PARACETAMOL"

    exemples = [{"effet": f"e{i}", "gravite_regles": "grave" if i % 4 == 0 else "bénin"} for i in range(400)]
    tirage = echantillonner(exemples, 120, graine=0)
    assert len(tirage) == 120 and len({t["effet"] for t in tirage}) == 120
    assert sum(t["gravite_regles"] == "grave" for t in tirage) == 30          # proportions gardées
    assert tirage == echantillonner(exemples, 120, graine=0)                  # déterministe
    assert len(echantillonner(exemples, 1000)) == 400

    lignes = repartir(tirage)
    assert lignes[0]["id"] == "G-0001" and lignes[0]["gravite"] == ""
    assert [sum(ligne["annotateur"] == a for ligne in lignes) for a in ANNOTATEURS] == [40, 40, 40]


def test_rotation_des_cles(monkeypatch):
    from eval.run_latency import cles_numerotees

    for i, valeur in enumerate(["a", "b", ""], start=1):
        monkeypatch.setenv(f"GROQ_API_KEY_{i}", valeur)
    for i in range(4, 10):
        monkeypatch.delenv(f"GROQ_API_KEY_{i}", raising=False)
    assert cles_numerotees() == ["a", "b"]

    llm, compteur = faux_llm([(1, 1)] * 3), Compteur(["a", "b"])
    compteur.brancher(llm)
    utilisees = []
    for _ in range(3):
        llm.client.chat.completions.create(model="x")
        utilisees.append(llm.client.api_key)
    assert utilisees == ["a", "b", "a"]
