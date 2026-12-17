"""effets_indesirables : pour une question sur les effets d'un médicament, ajoute leur liste par fréquence.

Passe après `retrieve`, seulement si la question est de type « effets_indesirables », qu'une molécule est reconnue
et qu'un outil a été injecté dans le graphe (outil MCP extract_side_effects, appelé directement ou par le
protocole). La recherche seule ramène souvent la fin de la rubrique 4.8 (effets rares, longues descriptions) : la
réponse oubliait alors les effets fréquents, « diarrhée » ou « nausées » pour l'amoxicilline.

- Tableau officiel lu dans la page de l'ANSM : il devient un `Passage` citable, du plus fréquent au plus rare.
- Sinon (fréquences extraites d'un texte, moins sûres) : pas de liste, mais les passages d'origine de la rubrique
  passent devant les résultats de la recherche.

L'outil est un complément : s'il échoue ou ne trouve rien, les passages de `retrieve` sont gardés tels quels.
"""
import logging
from collections.abc import Callable

from agent.state import EtatAgent
from ingestion.dci_cibles import NOMS_FR
from ingestion.schema import empreinte_texte
from mcp_server.tools.extract_side_effects import ResultatEffets
from rag.rubriques import fusionner
from rag.types import Passage, Retriever

K_TOTAL = 8
MAX_MOLECULES = 2
MAX_CARACTERES_LISTE = 3200     # toutes molécules confondues (sertraline : plus de 200 effets)
ORDRE = ["très fréquent", "fréquent", "peu fréquent", "rare", "très rare", "fréquence indéterminée", "non précisée"]

OutilEffets = Callable[[str], ResultatEffets]

journal = logging.getLogger("pharmavigil.agent")


def passage_liste(r: ResultatEffets, molecule: str, max_caracteres: int = MAX_CARACTERES_LISTE) -> Passage:
    """Une ligne par fréquence. Si la place manque, les effets estimés les plus graves de chaque groupe passent
    d'abord et la ligne dit combien d'effets ne sont pas repris : la liste ne doit pas paraître complète."""
    groupes = {f: [e.effet for e in r.effets if e.frequence == f] for f in ORDRE}      # r.effets : triés par gravité
    groupes = {f: effets for f, effets in groupes.items() if effets}
    # part de chaque groupe : les petits groupes d'abord, la place qu'ils laissent revient aux grands
    reste, place = max_caracteres, {}
    for i, f in enumerate(sorted(groupes, key=lambda f: len("; ".join(groupes[f])))):
        place[f] = reste // (len(groupes) - i)
        reste -= min(place[f], len("; ".join(groupes[f])))

    nom = NOMS_FR.get(molecule, molecule.lower())
    lignes = [f"Effets indésirables de {r.drug_name} (substance : {nom}), selon le tableau du RCP :"]
    for f, effets in groupes.items():
        gardes: list[str] = []
        for e in effets:
            if gardes and len("; ".join([*gardes, e])) > place[f]:
                break
            gardes.append(e)
        definition = r.definitions_frequence.get(f)
        ligne = f"{f.capitalize()}" + (f" ({definition})" if definition else "") + " : " + " ; ".join(gardes)
        if len(gardes) < len(effets):
            ligne += f" ; et {len(effets) - len(gardes)} autres effets non repris ici (voir la notice)"
        lignes.append(ligne + ".")
    texte = "\n".join(lignes)
    empreinte = empreinte_texte(texte)
    source = r.sources[0]
    return Passage(chunk_id=f"effets-{empreinte[:16]}", texte=texte, score=1.0, meta={
        "text": texte, "text_hash": empreinte, "drug_name": r.drug_name, "molecules": [molecule],
        "source": r.source, "doc_type": r.doc_type, "section": "4.8. Effets indésirables", "page": source.page,
        "url": source.url, "repli": f"Voici les effets indésirables indiqués dans le RCP de {r.drug_name} :",
    })


def passages_d_origine(r: ResultatEffets, retriever: Retriever, question: str) -> list[Passage]:
    ids = [s.chunk_id for s in r.sources]
    trouves = {p.chunk_id: p for p in retriever.rechercher(question, {"chunk_id": ids}, k=len(ids))}
    return [trouves[i] for i in ids if i in trouves]          # ordre du document


def effets_indesirables(etat: EtatAgent, outil: OutilEffets, retriever: Retriever) -> EtatAgent:
    listes: list[Passage] = []
    origine: list[list[Passage]] = []
    molecules = etat["molecules"][:MAX_MOLECULES]
    for molecule in molecules:
        try:
            r = outil(molecule)
            if not r.nb_effets:
                continue
            if r.methode == "tableaux_html":
                listes.append(passage_liste(r, molecule, MAX_CARACTERES_LISTE // len(molecules)))
            else:
                origine.append(passages_d_origine(r, retriever, etat["question"]))
        except Exception:  # noqa: BLE001 (complément : une panne de l'outil ne doit pas faire échouer la question)
            journal.warning("extract_side_effects a échoué pour %s", molecule, exc_info=True)
    recherche = etat.get("passages") or []
    devant = listes + fusionner(origine, K_TOTAL) if origine else listes
    vus = {p.chunk_id for p in devant}
    return {"passages": (devant + [p for p in recherche if p.chunk_id not in vus])[:K_TOTAL]}
