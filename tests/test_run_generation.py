"""Benchmark de génération, avec un faux LLM, un faux juge et des passages factices."""
import json

import pytest

from agent.llm import ErreurLLM
from eval.run_generation import (
    ABSENT,
    GOLD_COMPLEMENT,
    Jugement,
    JugementPhrase,
    assembler,
    creer_llms,
    decrire,
    echantillon,
    enregistrer,
    executer,
    exporter_verification,
    lire_gold,
    noter,
    repondre_agent,
    repondre_naif,
    resumer,
)
from eval.run_retrieval import GOLD, lire_questions
from rag.types import Passage

Q = {"id": "IG-1", "type": "info_generale", "question": "Posologie ?", "answerable": True, "reference_answer": "1 g."}
IMPOSSIBLE = {"id": "NR-1", "type": "non_repondable", "question": "Météo ?", "answerable": False, "reference_answer": ""}
PASSAGES = [Passage(c * 16, texte, 1.0, {"drug_name": "X", "source": "ANSM", "section": "4.2"})
            for c, texte in (("a", "La posologie est de 1 g par prise."), ("b", "Ne pas dépasser 3 g par jour."))]


class Juge:
    """Renvoie les avis (soutenue, citation_correcte) prévus."""

    def __init__(self, *avis, pertinence=2, accord=1):
        self.avis, self.pertinence, self.accord, self.appels = avis, pertinence, accord, 0

    def structurer(self, systeme, message, schema):
        self.appels += 1
        return Jugement(phrases=[JugementPhrase(numero=i, soutenue=s, citation_correcte=c)
                                 for i, (s, c) in enumerate(self.avis, start=1)],
                        pertinence=self.pertinence, accord_reference=self.accord, remarque="")


def etat(reponse, abstention=None):
    return {"reponse": reponse, "passages_retenus": PASSAGES, "abstention": abstention}


def test_noter():
    reponse = "La dose est de 1 g par prise [1]. Le maximum est 3 g par jour [2]. Il se prend le soir [9]. Rien de plus ici."
    r = noter(Juge((True, True), (True, False), (True, True), (False, True)), Q, etat(reponse))
    assert r["notes"] == {"fidelite": 0.75, "phrases": 4, "phrases_citees": 3, "citations_correctes": 1,     # [9] n'existe pas
                          "pertinence": 1.0, "accord_reference": 0.5}


def test_noter_sans_reference_ni_question_repondable():
    reponse = "La dose est de 1 g par prise [1]."
    assert "accord_reference" not in noter(Juge((True, True)), {**Q, "reference_answer": ""}, etat(reponse))["notes"]
    assert "pertinence" not in noter(Juge((True, True)), IMPOSSIBLE, etat(reponse))["notes"]


def test_niveau_exact():
    q = {**Q, "niveau_attendu": "contre-indiquée"}
    for texte, attendu in (("L'association est contre\u2011indiquée ici [1].", 1.0), ("Association à éviter vraiment [1].", 0.0)):
        assert noter(Juge((True, True)), q, etat(texte))["notes"]["niveau_exact"] == attendu


def test_juge_incomplet_est_une_erreur():
    juge = Juge((True, True))
    with pytest.raises(ErreurLLM):
        noter(juge, Q, etat("La dose est de 1 g par prise [1]. Le maximum est 3 g par jour [2]."))
    assert juge.appels == 2


def test_rag_naif():
    class Retriever:
        def rechercher(self, requete, filtres=None, k=5):
            assert filtres is None
            return PASSAGES

    class LLM:
        def __init__(self, texte):
            self.texte = texte

        def rediger(self, systeme, message):
            return self.texte

    assert repondre_naif(LLM(ABSENT), Retriever(), "?")["abstention"] == "information_absente"
    assert repondre_naif(LLM("La dose est de 1 g [1]."), Retriever(), "?")["abstention"] is None
    assert repondre_naif(LLM("La dose est de 1 g【1†L3】."), Retriever(), "?")["reponse"] == "La dose est de 1 g[1]."
    # une réponse citée qui signale un manque reste une réponse
    assert repondre_naif(LLM(f"La dose est de 1 g [1]. {ABSENT}"), Retriever(), "?")["abstention"] is None


def test_erreur_du_fournisseur_n_est_pas_une_abstention():
    class Graphe:
        def invoke(self, entree):
            return {"reponse": "Service indisponible", "abstention": "erreur_llm", "erreur": "HTTP 429"}

    with pytest.raises(ErreurLLM):
        repondre_agent(Graphe(), "?")


def mesure(answerable, abstention=None, **notes):
    return {"answerable": answerable, "abstention": abstention, "notes": notes, "total_s": 1.0, "appels_llm": 2,
            "tokens_entree": 10, "tokens_sortie": 4}


def test_resumer():
    m = resumer([mesure(True, fidelite=1.0, phrases=4, phrases_citees=3, citations_correctes=3), mesure(True, "aucun_passage"),
                 mesure(False, fidelite=0.5, phrases=1, phrases_citees=1, citations_correctes=0), mesure(False, "hors_sujet")])
    assert m["fidelite"] == 0.75 and m["exactitude_citations"] == 0.75
    assert m["couverture_citations"] == 0.8
    assert m["abstention_precision"] == m["abstention_rappel"] == m["fausses_abstentions"] == 0.5
    assert "pertinence" not in m and "niveau_exact" not in m
    sans_impossible = resumer([mesure(True, fidelite=1.0)])
    assert "abstention_rappel" not in sans_impossible and "abstention_precision" not in sans_impossible


def test_echantillon_equilibre_et_extensible():
    gold = [{"id": f"{t}{i}", "type": t} for t in "ABCD" for i in range(10)]
    huit = echantillon(gold, 8)
    assert sorted(q["type"] for q in huit) == sorted("AABBCCDD")
    assert echantillon(gold, 20)[:8] == huit and len(echantillon(gold, 99)) == 40


def test_reprise_et_arret_sur_quota(tmp_path):
    journal, parametres = tmp_path / "journal.jsonl", {"modele": "m"}
    questions = [{**Q, "id": f"IG-{i}"} for i in range(5)]
    appels = []

    def repondre(limite):
        def f(question):
            appels.append(question)
            if len(appels) > limite:
                raise ErreurLLM("HTTP 429")
            return etat("La dose est de 1 g par prise [1].")
        return f

    def lancer(limite, p=parametres):
        appels.clear()
        return executer(questions, {"agent": repondre(limite)}, Juge((True, True)), None, p, journal, "abc")

    faites, fini = lancer(2)
    assert len(faites) == 2 and not fini and len(appels) == 4           # deux erreurs de suite : arrêt
    faites, fini = lancer(99)
    assert len(faites) == 5 and fini and len(appels) == 3               # seules les questions manquantes
    assert len(lancer(99, {"modele": "autre"})[0]) == 5 and len(appels) == 5


def test_comparaison_sur_les_memes_questions(tmp_path):
    details = {**mesure(True, fidelite=1.0, phrases_citees=1, citations_correctes=1), "id": "IG-1",
               "passages": [{"reference": "X"}],
               "phrases": [{"phrase": "Dose [1].", "cites": [1], "soutenue": True, "citation_correcte": True}]}
    faites = {("rag_naif", "IG-1"): {"mesure": details}, ("agent", "IG-1"): {"mesure": details},
              ("rag_naif", "IG-2"): {"mesure": {**details, "id": "IG-2"}}}
    r = assembler([{"id": "IG-1"}, {"id": "IG-2"}], faites, ["rag_naif", "agent"])
    assert [len(x["details"]) for x in r.values()] == [1, 1]
    chemin = enregistrer(r, {"commit": "abc"}, tmp_path)
    assert json.loads(chemin.read_text(encoding="utf-8"))["configs"]["agent"]["moyennes"]["fidelite"] == 1.0
    assert exporter_verification(r, tmp_path / "v.csv") == 2


def test_jeu_gold_complementaire():
    """30 interactions et 20 questions non répondables, séparées des 100 questions du benchmark de récupération."""
    complement, tout = lire_gold([GOLD_COMPLEMENT]), lire_gold([GOLD, GOLD_COMPLEMENT])
    assert len({q["id"] for q in tout}) == len(tout) == 150
    interactions = [q for q in complement if q["type"] == "interaction"]
    impossibles = [q for q in complement if q["type"] == "non_repondable"]
    assert len(interactions) == 30 and len(impossibles) == 20
    assert all(q["reference_answer"] and q["niveau_attendu"] and len(q["drugs"]) == 2 for q in interactions)
    assert all(not q["answerable"] and q["motif"] for q in impossibles)
    assert len(lire_questions()) == 100


def test_llm_local_pour_le_generateur_et_le_juge():
    """--llm ollama : client local (sans clé ni appel réseau à la création) ; sans --juge, même modèle."""
    from eval.llm_local import LLMOllama

    llm, juge = creer_llms("ollama", "gen-local")
    assert isinstance(llm, LLMOllama) and isinstance(juge, LLMOllama)
    assert llm.modele == juge.modele == "gen-local"
    assert creer_llms("Ollama", "gen-local", "juge-local")[1].modele == "juge-local"


def test_note_quand_le_juge_est_le_generateur():
    faites = {("agent", "IG-1"): {"commit": "abc", "mesure": {**mesure(True, fidelite=1.0), "id": "IG-1",
                                                              "type": "info_generale"}}}
    parametres = {"modele": "m", "juge": "m", "fournisseur": "Ollama (local)", "retriever": "hybride", "mode": "section"}
    _, meta = decrire([{"id": "IG-1"}], faites, ["agent"], parametres, "abc", 0, local=True)
    assert meta["nb_questions"] == 1 and meta["configs"] == ["agent"] and meta["commit"] == "abc"
    assert "même modèle" in meta["note"] and "aucune attente de quota" in meta["note"]
    assert "même modèle" not in decrire([{"id": "IG-1"}], faites, ["agent"], {**parametres, "juge": "autre"},
                                        "abc", 0, local=False)[1]["note"]


def test_sauvegarde_apres_chaque_mesure_et_erreurs_locales(tmp_path):
    questions = [{**Q, "id": f"IG-{i}"} for i in range(6)]
    tailles = []

    def repondre(question):
        if question.endswith("?") and len(tailles) in (1, 2, 3):      # trois erreurs de suite après la 1re mesure
            tailles.append(-1)
            raise ErreurLLM("sortie invalide")
        return etat("La dose est de 1 g par prise [1].")

    faites, fini = executer(questions, {"agent": repondre}, Juge((True, True)), None, {"modele": "m"},
                            tmp_path / "j.jsonl", "abc", max_erreurs=10,
                            apres_mesure=lambda f: tailles.append(len(f)))
    assert not fini and len(faites) == 3                                # pas d'arrêt avant 10 erreurs de suite
    assert [t for t in tailles if t > 0] == [1, 2, 3]                   # une sauvegarde par mesure


def test_resultats_a_nom_fixe_reecrits(tmp_path):
    r = {"agent": {"moyennes": {"fidelite": 0.5}, "details": []}}
    premier = enregistrer(r, {"commit": "abc"}, tmp_path, nom="generation_essai")
    r["agent"]["moyennes"]["fidelite"] = 1.0
    second = enregistrer(r, {"commit": "abc"}, tmp_path, nom="generation_essai")
    assert premier == second == tmp_path / "generation_essai.json"
    assert json.loads(second.read_text(encoding="utf-8"))["configs"]["agent"]["moyennes"]["fidelite"] == 1.0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["generation_essai.csv", "generation_essai.json"]


def test_csv_avec_la_config_et_le_commit(tmp_path):
    r = {"agent": {"moyennes": {"fidelite": 0.5}, "details": []}}
    meta = {"commit": "abc", "modele": "m", "juge": "m", "nb_questions": 3, "date": "2026-12-18"}
    chemin = enregistrer(r, meta, tmp_path, nom="generation_essai")
    lignes = chemin.with_suffix(".csv").read_text(encoding="utf-8").splitlines()
    assert lignes == ["configuration,fidelite,modele,juge,nb_questions,commit", "agent,0.5,m,m,3,abc"]


def test_jeu_de_100_questions():
    from eval.construire_benchmark_100 import construire

    gold, complement = lire_gold([GOLD]), lire_gold([GOLD_COMPLEMENT])
    questions = construire(gold, complement)
    types = [q["type"] for q in questions]
    assert len(questions) == len({q["id"] for q in questions}) == 100
    assert types.count("info_generale") == types.count("effets_indesirables") == 25
    assert [q["id"] for q in questions] == [q["id"] for q in construire(gold, complement)]   # graine fixe
