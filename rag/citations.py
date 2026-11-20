"""Citations au format [n] : extraction et vérification structurelle.

Vérification structurelle (sans LLM) : chaque [n] renvoie à un passage fourni (1 <= n <= nombre de
passages) et chaque phrase de la réponse porte au moins une citation. La vérification « l'affirmation
est-elle vraiment dans le passage ? » est faite par le nœud verify_citations de l'agent, avec le LLM.
"""
import re
from dataclasses import dataclass, field

# [1], [2, 3], [2,3] ; [1][2] est lu comme deux citations
MOTIF_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
# fin de phrase : . ! ? suivi d'un espace, ou retour à la ligne (listes à puces)
_FIN_PHRASE = re.compile(r"(?<=[.!?])\s+|\n+")
# titre markdown en gras seul sur sa ligne : « **Effets gastro-intestinaux** », « - **Fréquents** : »
_TITRE_GRAS = re.compile(r"[-*•· ]*\*\*[^*]+\*\*\s*:?")
# citations en début de morceau : elles appartiennent à la phrase précédente (« … 1 g. [1] Elle … »)
_CITATIONS_EN_TETE = re.compile(r"(?:\[\d+(?:\s*,\s*\d+)*\]\s*)+[.!?]?\s*")


def numeros_cites(texte: str) -> list[int]:
    """Numéros cités, dans l'ordre de première apparition, sans doublon."""
    vus: list[int] = []
    for groupe in MOTIF_CITATION.findall(texte):
        for n in groupe.split(","):
            n = int(n)
            if n not in vus:
                vus.append(n)
    return vus


def decouper_phrases(texte: str) -> list[str]:
    """Phrases et lignes non vides. Une citation placée après le point (« … adulte. [1] ») est rattachée
    à la phrase qui la précède."""
    morceaux = [m.strip() for m in _FIN_PHRASE.split(texte) if m.strip()]
    phrases: list[str] = []
    for m in morceaux:
        tete = _CITATIONS_EN_TETE.match(m)
        if phrases and tete:
            phrases[-1] += " " + tete.group(0).strip()
            m = m[tete.end():].strip()
        if m:
            phrases.append(m)
    return phrases


def _a_verifier(phrase: str) -> bool:
    """Les titres et introductions de liste (« Posologie : ») et les morceaux sans mot n'affirment rien."""
    if _TITRE_GRAS.fullmatch(phrase.strip()):
        return False
    sans_puce = phrase.lstrip("-*•· ").strip()
    if sans_puce.endswith(":") or len(re.findall(r"[^\W\d_]{2,}", sans_puce)) < 3:
        return False
    return not sans_puce.startswith("#")


@dataclass
class ControleCitations:
    numeros: list[int] = field(default_factory=list)
    hors_limites: list[int] = field(default_factory=list)
    phrases_sans_citation: list[str] = field(default_factory=list)

    @property
    def valide(self) -> bool:
        return bool(self.numeros) and not self.hors_limites and not self.phrases_sans_citation

    def probleme(self) -> str:
        """Explication donnée au LLM pour corriger sa réponse."""
        lignes = []
        if not self.numeros:
            lignes.append("La réponse ne contient aucune citation [n].")
        if self.hors_limites:
            lignes.append(f"Citations vers des passages inexistants : {', '.join(f'[{n}]' for n in self.hors_limites)}.")
        for p in self.phrases_sans_citation:
            lignes.append(f"Phrase sans citation : « {p} »")
        return "\n".join(lignes)


def controler(reponse: str, nb_passages: int) -> ControleCitations:
    numeros = numeros_cites(reponse)
    return ControleCitations(
        numeros=numeros,
        hors_limites=[n for n in numeros if not 1 <= n <= nb_passages],
        phrases_sans_citation=[p for p in decouper_phrases(reponse)
                               if _a_verifier(p) and not MOTIF_CITATION.search(p)],
    )
