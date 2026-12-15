"""Benchmark de génération : sélection, réponse naïve, jugement, reprise et métriques, sans réseau."""
import json

import pytest

from agent.llm import ErreurLLM
from agent.prompts import AVERTISSEMENT
from eval.run_generation import (
    ArretQuota,
    Jugement,
    ajouter,
    choisir,
    echantillon,
    enregistrer,
    lire_en_cours,
    repondre_agent,
    repondre_naif,
    resumer,
    sans_avertissement,
    traiter,
)
from rag.types import Passage


class Compteur:
    def releve(self):
        return 0, 0, 0


COMPTEURS = {"gen": Compteur(), "juge": Compteur()}
PASSAGE = Passage(chunk_id="a" * 16, texte="Chez l'adulte, 1 g par prise.", score=1.0, meta={
    "chunk_id": "a" * 16, "text": "Chez l'adulte, 1 g par prise.", "drug_name": "DOLIPRANE 1000 mg", "source": "ANSM",
    "doc_type": "rcp", "section": "4.2. Posologie", "section_num": "4.2", "url": "https://exemple.test/x"})
JUGE_OK = Jugement(refus=False, affirmations=2, affirmations_soutenues=1, citations=2, citations_soutenues=2,
                   pertinence=2, niveau_annonce="non précisé")


class FauxJuge:
    def __init__(self, jugement=JUGE_OK):
        self.jugement, self.messages = jugement, []

    def structurer(self, systeme, message, schema):
        self.messages.append(message)
        if isinstance(self.jugement, Exception):
            raise self.jugement
        return self.jugement


class FauxRetriever:
    def rechercher(self, requete, filtres=None, k=5):
        return [PASSAGE]


class FauxLLM:
    def rediger(self, systeme, message):
        return "La posologie est de 1 g par prise [1]."


def question(i, type_="info_generale", answerable=True, **autres):
    return {"id": i, "question": "Posologie du paracétamol ?", "type": type_, "answerable": answerable, **autres}


def test_choisir_a_tour_de_role():
    qs = [question("IG-1"), question("IG-2"), question("IG-3"), question("HC-1", "hors_corpus", False),
          question("IN-1", "interactions")]
    assert [q["id"] for q in choisir(qs, 4)] == ["IG-1", "HC-1", "IN-1", "IG-2"]
    assert len(choisir(qs, 100)) == 5                                  # un type épuisé est sauté


def test_sans_avertissement():
    assert sans_avertissement(f"Réponse [1].\n\n{AVERTISSEMENT}") == "Réponse [1]."


def test_traiter_rag_naif():
    juge = FauxJuge()
    ligne = traiter(question("IG-1"), "rag_naif", lambda t: repondre_naif(t, FauxRetriever(), FauxLLM()), juge,
                    COMPTEURS)
    assert ligne["reponse"] == "La posologie est de 1 g par prise [1]." and not ligne["abstention"]
    assert ligne["citations_struct"] == 1 and ligne["citations_hors_limites"] == 0
    assert ligne["passages_cites"][0]["numero"] == 1 and ligne["jugement"]["affirmations"] == 2
    assert "Chez l'adulte" in juge.messages[0] and ligne["erreur"] is None


def test_passages_pour_juge():
    from eval.run_generation import passages_pour_juge
    long = Passage(chunk_id="b" * 16, texte="mot " * 3000, score=1.0, meta=PASSAGE.meta)
    texte, coupe = passages_pour_juge("Phrase [2].", [PASSAGE, long], limite=1000)
    assert texte.startswith("[2] ") and "Chez l'adulte" not in texte and coupe and len(texte) < 1200
    texte, coupe = passages_pour_juge("Sans citation.", [PASSAGE], limite=1000)
    assert texte.startswith("[1] ") and not coupe


def test_traiter_abstention_explicite_sans_juge():
    juge = FauxJuge()
    sortie = {"reponse": "Je ne trouve pas cette information.", "passages": [], "abstention": "preuves_insuffisantes"}
    ligne = traiter(question("HC-1", "hors_corpus", False), "agent", lambda t: sortie, juge, COMPTEURS)
    assert ligne["abstention"] and ligne["jugement"] is None and not juge.messages


def test_refus_constate_par_le_juge_compte_comme_abstention():
    juge = FauxJuge(JUGE_OK.model_copy(update={"refus": True}))
    ligne = traiter(question("HC-1", "hors_corpus", False), "rag_naif",
                    lambda t: repondre_naif(t, FauxRetriever(), FauxLLM()), juge, COMPTEURS)
    assert ligne["abstention"]


def test_quota_arrete_les_autres_erreurs_sont_enregistrees():
    with pytest.raises(ArretQuota):
        traiter(question("IG-1"), "rag_naif", lambda t: repondre_naif(t, FauxRetriever(), FauxLLM()),
                FauxJuge(ErreurLLM("Groq : requête rejetée ou service indisponible (HTTP 429).")), COMPTEURS)
    ligne = traiter(question("IG-1"), "rag_naif", lambda t: repondre_naif(t, FauxRetriever(), FauxLLM()),
                    FauxJuge(ErreurLLM("Groq : requête rejetée ou service indisponible (HTTP 400).")), COMPTEURS)
    assert "HTTP 400" in ligne["erreur"]


def test_reponse_tronquee_signalee():
    from agent.llm import MARQUE_TRONQUEE

    class LLMTronque:
        def rediger(self, systeme, message):
            raise ErreurLLM(f"Groq : {MARQUE_TRONQUEE} (budget de sortie de 1000 tokens atteint).")

    ligne = traiter(question("IG-1"), "rag_naif", lambda t: repondre_naif(t, FauxRetriever(), LLMTronque()),
                    FauxJuge(), COMPTEURS)
    assert ligne["tronquee"] and ligne["etape_erreur"] == "generation"
    ligne_juge = traiter(question("IG-1"), "rag_naif", lambda t: repondre_naif(t, FauxRetriever(), FauxLLM()),
                         FauxJuge(ErreurLLM(f"Groq : {MARQUE_TRONQUEE}.")), COMPTEURS)
    assert ligne_juge["tronquee"] and ligne_juge["etape_erreur"] == "jugement" and ligne_juge["reponse"]
    resume = resumer([ligne, ligne_juge], {}, {})
    assert (resume["nb_tronquees_generation"], resume["nb_tronquees_jugement"], resume["nb_erreurs"]) == (1, 1, 2)


def test_agent_erreur_llm_n_est_pas_une_abstention():
    class Graphe:
        def invoke(self, etat):
            return {"abstention": "erreur_llm", "erreur": "Groq : (HTTP 429)."}
    with pytest.raises(ErreurLLM):
        repondre_agent("q", Graphe())


def test_reprise(tmp_path):
    chemin = tmp_path / "en_cours.jsonl"
    ajouter(chemin, {"id": "IG-1", "config": "agent"})
    ajouter(chemin, {"id": "IG-2", "config": "agent"})
    assert [x["id"] for x in lire_en_cours(chemin)] == ["IG-1", "IG-2"]
    assert lire_en_cours(tmp_path / "absent.jsonl") == []


def ligne(i, answerable=True, abstention=False, jugement=JUGE_OK, latence=1.0, erreur=None, **autres):
    return {"id": i, "config": "agent", "answerable": answerable, "abstention": abstention, "erreur": erreur,
            "jugement": None if abstention else jugement.model_dump(), "latence_s": latence, "tokens_entree": 10,
            "tokens_sortie": 5, "tokens_juge": 3, "citations_struct": 0 if abstention else 2,
            "citations_hors_limites": 0, **autres}


def test_resumer():
    lignes = [
        ligne("IG-1"),                                                              # répond, fidélité 1/2
        ligne("IG-2", abstention=True),                                             # fausse abstention
        ligne("HC-1", answerable=False, abstention=True),                           # abstention correcte
        ligne("HC-2", answerable=False),                                            # répond à tort
        ligne("IN-1", jugement=JUGE_OK.model_copy(update={"niveau_annonce": "déconseillée"})),
        ligne("IN-2", abstention=True),                                             # IN sans couverture RCP
        ligne("IG-3", erreur="HTTP 400"),
    ]
    m = resumer(lignes, {"IN-1": "déconseillée", "IN-2": "contre-indiquée"}, {"IN-1": True, "IN-2": False})
    assert m["nb_questions"] == 7 and m["nb_erreurs"] == 1
    assert m["abstention_precision"] == pytest.approx(1 / 3) and m["abstention_rappel"] == 0.5
    assert m["taux_fausses_abstentions"] == 0.5                                     # IG-2, IN-2 sur 4 répondables
    assert m["taux_fausses_abstentions_couverture_rcp"] == pytest.approx(1 / 3)     # sans IN-2
    assert m["fidelite"] == 0.5 and m["exactitude_citations"] == 1.0 and m["pertinence"] == 1.0
    assert m["exactitude_niveau_repondues"] == 1.0 and m["exactitude_niveau_toutes"] == 0.5
    assert m["latence_p50_s"] == 1.0 and m["citations_valides"] == 1.0


def test_resumer_sans_reponse_donne_none():
    m = resumer([ligne("HC-1", answerable=False, abstention=True)], {}, {})
    assert m["fidelite"] is None and m["taux_fausses_abstentions"] is None and m["abstention_rappel"] == 1.0


def test_enregistrer_et_echantillon(tmp_path):
    lignes = [ligne(f"IG-{i}", passages_cites=[{"numero": 1, "reference": "réf", "texte": "t"}], reponse="r [1].")
              for i in range(40)]
    assert len(echantillon(lignes)) == 30 and echantillon(lignes) == echantillon(lignes)   # graine fixe
    resultats = {"configs": {"agent": {"moyennes": resumer(lignes, {}, {}), "details": lignes}}}
    chemin = enregistrer(resultats, {"commit": "abc1234"}, lignes, tmp_path)
    assert json.loads(chemin.read_text(encoding="utf-8"))["meta"]["commit"] == "abc1234"
    assert chemin.with_suffix(".csv").exists()
    assert len((tmp_path / f"{chemin.stem}_echantillon.csv").read_text(encoding="utf-8").splitlines()) > 30
