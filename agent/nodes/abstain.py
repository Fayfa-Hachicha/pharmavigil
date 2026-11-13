"""abstain : réponse explicite quand l'agent ne peut pas répondre à partir des notices."""
from agent.state import EtatAgent
from ingestion.dci_cibles import NOMS_FR

MESSAGES = {
    "hors_sujet": ("Je ne peux répondre qu'aux questions sur les médicaments (posologie, contre-indications, "
                   "effets indésirables, interactions), à partir de leurs notices officielles."),
    "personnalise": ("Je ne peux pas donner de posologie adaptée à votre situation ni poser de diagnostic. "
                     "Pour cela, adressez-vous à votre médecin ou à votre pharmacien. Je peux en revanche "
                     "vous indiquer ce que dit la notice d'un médicament de façon générale."),
    "citations_invalides": ("Je n'ai pas pu rédiger une réponse dont chaque affirmation est vérifiée dans les "
                            "notices. Reformulez la question de façon plus précise, ou demandez conseil à votre "
                            "pharmacien."),
    "erreur_llm": "Le service de réponse est momentanément indisponible. Merci de réessayer dans quelques instants.",
}
PAS_DANS_LE_CORPUS = "Cette information ne figure pas dans les notices disponibles."


def suggestions(etat: EtatAgent) -> list[str]:
    liste = []
    if not etat.get("molecules"):
        liste.append("Précisez le nom du médicament (nom commercial ou substance active).")
    else:
        noms = ", ".join(NOMS_FR.get(m, m.lower()) for m in etat["molecules"])
        liste.append(f"Reformulez la question en précisant la rubrique recherchée pour : {noms}.")
    liste.append("Pour une question sur votre traitement, demandez conseil à votre pharmacien ou à votre médecin.")
    return liste


def abstain(etat: EtatAgent) -> EtatAgent:
    if etat.get("type_question") == "hors_sujet":
        raison = "hors_sujet"
    elif etat.get("demande_personnalisee"):
        raison = "personnalise"
    else:
        raison = etat.get("abstention") or "preuves_insuffisantes"

    if raison in MESSAGES:
        texte = MESSAGES[raison]
    else:
        texte = PAS_DANS_LE_CORPUS + "\n\n" + "\n".join(f"- {s}" for s in suggestions(etat))
    return {"reponse": texte, "abstention": raison, "sources": []}
