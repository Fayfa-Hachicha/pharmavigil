"""Types partagés entre le retriever, l'agent et les outils MCP.

Un `Passage` est un résultat de recherche : le texte exact du chunk (à citer), son score et le payload
complet de l'index (métadonnées décrites dans docs/index.md). Tout retriever (dense, BM25, hybride, ou
l'outil MCP search_leaflets) respecte le protocole `Retriever`, ce qui permet à l'agent de changer de
retriever sans changer de code.
"""
from dataclasses import dataclass, field
from typing import Protocol

# {champ du payload: valeur exacte, ou liste de valeurs acceptées (« l'une de »)}
Filtres = dict[str, str | list[str]]


@dataclass(frozen=True, eq=False)
class Passage:
    chunk_id: str
    texte: str
    score: float
    meta: dict = field(default_factory=dict)

    @classmethod
    def depuis_payload(cls, payload: dict, score: float) -> "Passage":
        return cls(chunk_id=payload["chunk_id"], texte=payload["text"], score=float(score), meta=dict(payload))

    def reference(self) -> str:
        """Référence lisible pour une citation : « DOLIPRANE 1000 mg · ANSM RCP · 4.2. Posologie · p. 3 »."""
        m = self.meta
        doc = {"rcp": "RCP", "thesaurus": "Thésaurus"}.get(m.get("doc_type"), "Notice")
        parties = [m.get("drug_name", "?"), f"{m.get('source', '?')} {doc}", m.get("section", "?")]
        if m.get("page"):
            parties.append(f"p. {m['page']}")
        return " · ".join(parties)

    def source_ui(self, numero: int, longueur_extrait: int = 300) -> dict:
        """Ce que l'interface affiche pour la citation [numero] : extrait, page, lien vers la notice."""
        m = self.meta
        extrait = " ".join(self.texte.split())
        if len(extrait) > longueur_extrait:
            extrait = extrait[:longueur_extrait].rsplit(" ", 1)[0] + " …"
        source = {
            "numero": numero,
            "chunk_id": self.chunk_id,
            "reference": self.reference(),
            "extrait": extrait,
            "drug_name": m.get("drug_name"),
            "source": m.get("source"),
            "doc_type": m.get("doc_type"),
            "section": m.get("section"),
            "page": m.get("page"),
            "url": m.get("url"),
        }
        if m.get("doc_type") == "thesaurus":       # niveau d'interaction de la paire, affiché par le chat
            source.update({cle: m[cle] for cle in ("niveau", "libelle_niveau", "paire") if m.get(cle)})
        return source


class Retriever(Protocol):
    def rechercher(self, requete: str, filtres: Filtres | None = None, k: int = 5) -> list[Passage]:
        """Renvoie au plus k passages triés par score décroissant, qui respectent tous les filtres."""
        ...


def correspond(meta: dict, filtres: Filtres | None) -> bool:
    """Vrai si le payload respecte les filtres (un champ liste, comme molecules, doit contenir la valeur)."""
    for champ, attendu in (filtres or {}).items():
        valeurs = attendu if isinstance(attendu, list) else [attendu]
        v = meta.get(champ)
        if isinstance(v, list):
            if not any(x in v for x in valeurs):
                return False
        elif v not in valeurs:
            return False
    return True
