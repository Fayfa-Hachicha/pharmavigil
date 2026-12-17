"""Nœud effets_indesirables de l'agent : outil et LLM factices (ni index, ni réseau)."""
import pytest

from agent.graph import construire_graphe, repondre
from agent.llm import ErreurLLM
from agent.nodes.effets_indesirables import effets_indesirables, passage_liste
from agent.nodes.grade_evidence import Evaluation
from agent.nodes.router import Routage
from agent.nodes.verify_citations import frequences_deplacees
from mcp_server.tools.extract_side_effects import EffetIndesirable, ResultatEffets, SourceEffets
from rag.types import correspond
from tests.test_agent import OK, FauxLLM, FauxRetriever, passage

QUESTION = "Quels sont les effets indésirables de l'amoxicilline ?"
ROUTAGE = Routage(type_question="effets_indesirables", demande_personnalisee=False, dci=["amoxicilline"])
REPONSE = "Les effets fréquents sont la diarrhée et les nausées [1]."
ETAT = {"question": QUESTION, "molecules": ["AMOXICILLINE"]}


def resultat(effets, methode="tableaux_html", chunk="r" * 16):
    return ResultatEffets(
        drug="AMOXICILLINE", drug_name="AMOXICILLINE ALMUS 1 g", source="ANSM", doc_type="rcp", methode=methode,
        nb_effets=len(effets), sources=[SourceEffets(chunk_id=chunk, reference="RCP", url="https://exemple.fr/rcp")],
        effets=[EffetIndesirable(effet=e, frequence=f, gravite="non classé", chunk_id=chunk, reference="RCP",
                                 url="https://exemple.fr/rcp") for e, f in effets])


EFFETS = [("Anaphylaxie", "très rare"), ("Diarrhée", "fréquent"), ("Nausées", "fréquent")]


class RetrieverComplet(FauxRetriever):
    """Respecte tous les filtres, chunk_id compris."""
    def rechercher(self, requete, filtres=None, k=5):
        return [p for p in self.passages if correspond(p.meta, filtres)][:k]


def test_liste_par_frequence_citee_en_premier():
    llm = FauxLLM([ROUTAGE, Evaluation(pertinents=[1], suffisant=True), OK], [REPONSE])
    recherche = passage("z" * 16, "Colite hémorragique.", molecule="AMOXICILLINE", section_num="4.8")
    etat = repondre(construire_graphe(llm, FauxRetriever([recherche]), outil_effets=lambda m: resultat(EFFETS)), QUESTION)
    assert etat["reponse"].startswith(REPONSE)
    [source] = etat["sources"]
    assert (source["drug_name"], source["url"]) == ("AMOXICILLINE ALMUS 1 g", "https://exemple.fr/rcp")
    lignes = etat["passages"][0].texte.splitlines()
    assert lignes[1].startswith("Fréquent (") and lignes[1].endswith(": Diarrhée ; Nausées.")
    assert lignes[2].startswith("Très rare (") and etat["passages"][1].chunk_id == "z" * 16


def test_liste_longue_annonce_ce_qui_manque():
    effets = [("Diarrhée", "fréquent")] + [(f"Effet numéro {i}", "rare") for i in range(300)]
    texte = passage_liste(resultat(effets), "AMOXICILLINE", 1000).texte
    assert "Diarrhée." in texte and "Effet numéro 0 ;" in texte
    gardes = texte.count("Effet numéro")
    assert f"et {300 - gardes} autres effets non repris ici" in texte and 900 < len(texte) < 1400


def test_sans_tableau_les_passages_d_origine_passent_devant():
    """Fréquences lues dans un texte : moins sûres, donc pas de liste, mais le texte de la notice lui-même."""
    origine, autre = passage("r" * 16, "Fréquent : nausées."), passage("z" * 16, "Rare : purpura.")
    etat = effets_indesirables({**ETAT, "passages": [autre, origine]}, lambda m: resultat(EFFETS, "texte"),
                               RetrieverComplet([autre, origine]))
    assert [p.chunk_id for p in etat["passages"]] == ["r" * 16, "z" * 16]


@pytest.mark.parametrize("outil", [lambda m: resultat([]), lambda m: 1 / 0])
def test_outil_vide_ou_en_panne(outil):
    trouve = passage("z" * 16, "Passage de la recherche.")
    assert effets_indesirables({**ETAT, "passages": [trouve]}, outil, RetrieverComplet([trouve]))["passages"] == [trouve]


def test_frequence_inventee_refusee_sans_llm():
    fausse = "Les effets très fréquents sont la diarrhée et les nausées [1]."
    llm = FauxLLM([ROUTAGE, Evaluation(pertinents=[1], suffisant=True), OK], [fausse, REPONSE])
    etat = repondre(construire_graphe(llm, FauxRetriever([]), outil_effets=lambda m: resultat(EFFETS)), QUESTION)
    assert etat["tentatives"] == 2 and etat["reponse"].startswith(REPONSE)
    assert llm.appels.count("Verification") == 1


@pytest.mark.parametrize(("phrase", "fautifs"), [
    ("- Anaphylaxie et nausées (très rare) [1]", ["nausee"]),                          # nausées : fréquent
    ("Les effets fréquents sont la diarrhée et les nausées [1].", []),
    ("Fréquents : diarrhée ; très rares : anaphylaxie [1].", []),                      # deux catégories : non contrôlé
    ("Dans de rares cas, une diarrhée peut durer [1].", []),
    ("La diarrhée sévère est très rare [1].", []),                                     # autre effet que « diarrhée »
])
def test_effet_avec_la_frequence_d_un_autre(phrase, fautifs):
    etat = {"type_question": "effets_indesirables", "passages_retenus": [passage_liste(resultat(EFFETS), "AMOXICILLINE")]}
    problemes = frequences_deplacees(etat, phrase)
    assert len(problemes) == len(fautifs) and all(f"« {f} »" in p for f, p in zip(fautifs, problemes, strict=True))


def test_frequence_deplacee_corrigee_sans_llm():
    llm = FauxLLM([ROUTAGE, Evaluation(pertinents=[1], suffisant=True), OK],
                  ["Les effets fréquents sont la diarrhée et l'anaphylaxie [1].", REPONSE])
    etat = repondre(construire_graphe(llm, FauxRetriever([]), outil_effets=lambda m: resultat(EFFETS)), QUESTION)
    assert etat["tentatives"] == 2 and llm.appels.count("Verification") == 1


def test_repli_sur_le_tableau_officiel():
    llm = FauxLLM([ROUTAGE, Evaluation(pertinents=[1], suffisant=True)])

    def en_panne(systeme, message):
        raise ErreurLLM("panne")
    llm.rediger = en_panne
    etat = repondre(construire_graphe(llm, FauxRetriever([]), outil_effets=lambda m: resultat(EFFETS)), QUESTION)
    assert etat["abstention"] is None and "Diarrhée ; Nausées. [1]" in etat["reponse"]
    assert "substance :" not in etat["reponse"]          # l'introduction remplace le titre de la liste


def test_outil_par_le_protocole_mcp():
    from mcp.shared.memory import create_connected_server_and_client_session

    from agent.mcp_client import RetrieverMCP
    from mcp_server import server
    from tests.test_check_interaction import PAYLOADS

    server.definir_retriever(FauxRetriever([]), PAYLOADS)
    with RetrieverMCP(ouvrir_session=lambda: create_connected_server_and_client_session(server.mcp._mcp_server),
                      delai_demarrage=20, delai_appel=20) as retriever:
        assert isinstance(retriever.extract_side_effects("IBUPROFENE"), ResultatEffets)
