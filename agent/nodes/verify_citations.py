"""verify_citations : chaque [n] doit exister et soutenir réellement la phrase qui le cite.

1. contrôle structurel, sans LLM (rag.citations.controler) : numéros valides, aucune phrase sans citation ;
2. question d'interaction dont la paire est dans le thésaurus ANSM : la réponse doit donner le niveau officiel et
   citer l'entrée (« non recommandé » ne remplace pas « contre-indiquée ») ;
   question sur les effets indésirables : pas de fréquence (« très fréquent ») absente des passages cités, ni d'effet
   donné avec la fréquence d'un autre ;
3. contrôle du contenu par le LLM, seulement si les premiers passent ; il ne reçoit que les passages cités.
En cas d'échec, `retour_verification` explique le problème à la génération suivante : generate est relancé
au plus MAX_REGENERATIONS fois, puis l'agent s'abstient (« citations_invalides »).
"""
import re

from pydantic import BaseModel, Field

from agent import prompts
from agent.llm import LLM
from agent.state import EtatAgent
from classifier.regles import normaliser
from rag.citations import controler, decouper_phrases, numeros_cites

MAX_REGENERATIONS = 2


# début du mot attendu dans la réponse pour chaque niveau du thésaurus
MOTS_NIVEAU = {"contre-indiquée": "contre-indiq", "déconseillée": "déconseill",
               "précaution d'emploi": "précaution", "à prendre en compte": "prendre en compte"}


def niveaux_absents(etat: EtatAgent, reponse: str) -> list[str]:
    """Problèmes à corriger : niveaux officiels que la réponse ne donne pas, ou sans citer l'entrée."""
    if etat.get("type_question") != "interaction":
        return []
    texte = re.sub(r"[\u2010\u2011]", "-", reponse.lower()).replace("’", "'").replace("contre indiq", "contre-indiq")
    cites, problemes = numeros_cites(reponse), []
    for n, p in enumerate(etat["passages_retenus"], start=1):
        if p.meta.get("doc_type") != "thesaurus":       # les passages de notices ont parfois aussi un « niveau »
            continue
        mot = MOTS_NIVEAU.get(p.meta.get("niveau") or "")
        if mot and (mot not in texte or n not in cites):
            problemes.append(f"La réponse doit donner le niveau officiel de l'interaction entre {p.meta['paire']}, "
                             f"avec ce mot exact : « {p.meta['niveau']} » [{n}].")
    return problemes


_FREQUENCE = re.compile(r"\b(tres|peu)\s+(frequent|rare)")


def frequences_inventees(etat: EtatAgent, reponse: str) -> list[str]:
    """« très fréquent » dans la réponse alors qu'aucun passage cité n'emploie cette catégorie. Le LLM confond
    facilement « fréquent » et « très fréquent », et sa propre relecture ne le voit pas toujours."""
    if etat.get("type_question") != "effets_indesirables":
        return []
    passages = etat["passages_retenus"]
    cites = normaliser(" ".join(passages[n - 1].texte for n in numeros_cites(reponse)))
    connues = set(_FREQUENCE.findall(cites))
    noms = {("tres", "frequent"): "très fréquent", ("peu", "frequent"): "peu fréquent", ("tres", "rare"): "très rare",
            ("peu", "rare"): "peu rare"}
    return [f"La catégorie « {noms[f]} » n'existe pas dans les passages cités : reprends la fréquence exacte."
            for f in sorted(set(_FREQUENCE.findall(normaliser(reponse))) - connues)]


_CATEGORIE = re.compile(r"\b(?:(tres|peu) )?(frequent|rare)(?:e?s?)\b(?! cas)|frequence (?:indeterminee|inconnue)")


def _mots(texte: str) -> str:
    """Comparaison sans accent ni pluriel : « Conjonctivites » et « conjonctivite » sont le même effet."""
    return re.sub(r"\b([a-z]{3,})s\b", r"\1", normaliser(texte))


def frequences_par_effet(texte: str) -> dict[str, set[str]]:
    """{effet: catégories} d'une liste officielle (nodes/effets_indesirables.py), une ligne par catégorie."""
    effets: dict[str, set[str]] = {}
    for ligne in texte.splitlines()[1:]:
        tete, _, reste = ligne.partition(" : ")
        if categorie := _CATEGORIE.match(normaliser(tete)):
            for effet in reste.rstrip(".").split(" ; "):
                # « Hypotension et choc » : la réponse peut citer l'un des deux
                for nom in {_mots(effet), *re.split(r" et ", _mots(effet))}:
                    effets.setdefault(nom, set()).add(_categorie(categorie))
    return effets


def _categorie(m: re.Match) -> str:
    return " ".join(x for x in m.groups() if x) if m.group(2) else "indeterminee"


def frequences_deplacees(etat: EtatAgent, reponse: str) -> list[str]:
    """Effet donné avec la fréquence d'un autre : « troubles de la conduction (très rare) » alors que la liste
    officielle citée dit « rare ». Seules les phrases à une seule catégorie sont contrôlées, et seuls les effets
    isolés entre deux séparateurs : dans le doute, la phrase est laissée au LLM."""
    if etat.get("type_question") != "effets_indesirables":
        return []
    officiels: dict[str, set[str]] = {}
    for n in numeros_cites(reponse):
        p = etat["passages_retenus"][n - 1]
        if p.chunk_id.startswith("effets-"):
            for effet, categories in frequences_par_effet(p.texte).items():
                officiels.setdefault(effet, set()).update(categories)
    problemes = []
    for phrase in decouper_phrases(reponse) if officiels else []:
        texte = normaliser(phrase)
        categories = {_categorie(m) for m in _CATEGORIE.finditer(texte)}
        if len(categories) != 1:
            continue
        for effet in re.split(r"[,;:()\[\].*]|\b(?:et|ou|sont|comprennent|incluent)\b", texte):
            effet = re.sub(r"^(?:(?:les?|la|des?|une?|du)\b|l'|d'|-|\s)+", "", _mots(effet)).strip()
            if effet in officiels and not officiels[effet] & categories:
                problemes.append(f"« {effet} » n'a pas cette fréquence dans la liste officielle : reprends la catégorie "
                                 f"exacte de chaque effet (phrase : « {phrase} »).")
    return problemes


def echec(etat: EtatAgent, retour: str) -> EtatAgent:
    if etat.get("tentatives", 1) > MAX_REGENERATIONS:
        return {"retour_verification": retour, "abstention": "citations_invalides"}
    return {"retour_verification": retour}


class Verification(BaseModel):
    affirmations_non_soutenues: list[str] = Field(description="phrases dont la citation ne soutient pas le contenu")
    raisons: list[str] = Field(description="raison de chaque refus, dans le même ordre")


def verify_citations(etat: EtatAgent, llm: LLM) -> EtatAgent:
    reponse, passages = etat["reponse"], etat["passages_retenus"]

    controle = controler(reponse, len(passages))
    if not controle.valide:
        return echec(etat, controle.probleme())
    if problemes := niveaux_absents(etat, reponse) + frequences_inventees(etat, reponse) + frequences_deplacees(etat, reponse):
        return echec(etat, "\n".join(problemes))

    verification = llm.structurer(prompts.VERIFY,
                                  prompts.message_verify(reponse, passages, controle.numeros), Verification)
    if verification.affirmations_non_soutenues:
        raisons = verification.raisons + [""] * len(verification.affirmations_non_soutenues)
        lignes = [f"Affirmation non soutenue par sa citation : « {a} »" + (f" ({r})" if r else "")
                  for a, r in zip(verification.affirmations_non_soutenues, raisons)]
        return echec(etat, "\n".join(lignes))

    sources = [passages[n - 1].source_ui(n) for n in sorted(controle.numeros)]
    return {"retour_verification": None, "sources": sources}
