"""check_interaction : pour une question d'interaction, ajoute aux passages le verdict du thésaurus ANSM.

Passe après `retrieve`, seulement si la question est de type « interaction », qu'au moins deux molécules sont
reconnues et qu'un outil a été injecté dans le graphe. Pour chaque paire de molécules, l'outil MCP
check_interaction (appelé directement ou par le protocole, voir agent/mcp_client.py) donne :

1. l'entrée du thésaurus qui fixe le niveau, transformée en `Passage` : elle est numérotée, citée [n] et
   vérifiée par verify_citations comme n'importe quel passage de notice ;
2. les passages des RCP / notices de chaque médicament qui nomment l'autre.

Ils passent devant les résultats de la recherche, qui complètent jusqu'à K_TOTAL. L'outil est un complément :
s'il échoue ou ne trouve rien, les passages de `retrieve` sont gardés tels quels.
"""
import logging
import re
from collections.abc import Callable
from itertools import combinations

from agent.state import EtatAgent
from ingestion.dci_cibles import NOMS_FR
from ingestion.schema import empreinte_texte
from mcp_server.tools.check_interaction import (
    URL_THESAURUS,
    EntreeThesaurus,
    PassageInteraction,
    ResultatInteraction,
)
from rag.rubriques import fusionner
from rag.types import Passage

K_TOTAL = 8
MAX_PAIRES = 3          # trois médicaments cités = trois paires ; au-delà, on garde les premières

OutilInteraction = Callable[[str, str], ResultatInteraction]

journal = logging.getLogger("pharmavigil.agent")


# « Contre-indication avec : - … Association déconseillée avec : - … » : un cas par niveau, sur une seule ligne du PDF
_CAS = re.compile(r"\s+(?=(?:Contre-indication|Association déconseillée|Précaution d['’]emploi|A prendre en compte)\b)")


def conduite_par_cas(conduite: str) -> list[str]:
    """Une ligne par niveau, quand le niveau dépend de la dose ou de la situation."""
    lignes = []
    for cas in _CAS.split(conduite):
        tete, *points = re.split(r"\s+-\s+", cas)
        lignes.append(f"{tete} {' ; '.join(points)}".strip())
    return lignes


def passage_thesaurus(resultat: ResultatInteraction, a: str, b: str) -> Passage:
    """Entrée du thésaurus sous forme de passage citable. Le texte nomme la paire : l'entrée porte souvent sur
    des classes (« AINS + anticoagulants oraux »), que le LLM doit pouvoir relier aux médicaments demandés."""
    e: EntreeThesaurus = resultat.entrees_thesaurus[0]      # la première fixe le niveau de la paire
    noms = " et ".join(NOMS_FR.get(m, m.lower()) for m in (a, b))
    lignes = [f"Entrée du thésaurus qui s'applique à {noms} : {e.sujet} + {e.partenaire}.",
              f"Niveau : {', '.join(e.niveaux)}" + (" (selon la dose ou la situation)." if len(e.niveaux) > 1 else ".")]
    if e.mecanisme:
        lignes.append(f"Mécanisme ou risque : {e.mecanisme}")
    plusieurs = len(e.niveaux) > 1
    if e.conduite and plusieurs:
        lignes += conduite_par_cas(e.conduite)
    elif e.conduite:
        lignes.append(f"Conduite à tenir : {e.conduite}")
    texte = "\n".join(lignes)
    empreinte = empreinte_texte(texte)
    return Passage(chunk_id=f"thesaurus-{empreinte[:16]}", texte=texte, score=1.0, meta={
        "text": texte, "text_hash": empreinte, "drug_name": f"{e.sujet} + {e.partenaire}", "molecules": [a, b],
        "source": "ANSM", "doc_type": "thesaurus", "section": "Interactions médicamenteuses (09/2023)",
        "page": e.page, "url": URL_THESAURUS,
        # affichés par le chat au-dessus de la réponse
        "niveau": resultat.niveau, "libelle_niveau": resultat.libelle_niveau, "paire": noms,
        # texte repris tel quel si la rédaction échoue (nodes/repli_officiel.py)
        "niveau_selon_cas": plusieurs,
        "repli": ("Le niveau dépend de la dose ou de la situation. " if plusieurs else "") + "Voici ce qu'indique le thésaurus des interactions médicamenteuses de l'ANSM :",
    })


def passage_notice(p: PassageInteraction) -> Passage:
    meta = p.model_dump(exclude={"rang", "score", "texte", "reference", "extrait"})
    return Passage(chunk_id=p.chunk_id, texte=p.texte, score=p.score,
                   meta={**meta, "text": p.texte, "text_hash": empreinte_texte(p.texte)})


def check_interaction(etat: EtatAgent, outil: OutilInteraction) -> EtatAgent:
    entrees: list[Passage] = []
    notices: list[list[Passage]] = []
    for a, b in list(combinations(etat["molecules"], 2))[:MAX_PAIRES]:
        try:
            resultat = outil(a, b)
        except Exception:  # noqa: BLE001 (complément : une panne de l'outil ne doit pas faire échouer la question)
            journal.warning("check_interaction a échoué pour %s + %s", a, b, exc_info=True)
            continue
        if resultat.entrees_thesaurus:
            entrees.append(passage_thesaurus(resultat, a, b))
        notices.append([passage_notice(p) for p in resultat.passages])
    recherche = etat.get("passages") or []
    return {"passages": entrees + fusionner([*notices, recherche], K_TOTAL - len(entrees))}
