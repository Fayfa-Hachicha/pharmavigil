"""Accès au Thésaurus ANSM pour les scripts d'évaluation.

La lecture du PDF est dans ingestion/thesaurus.py et la règle du niveau dans interactions/thesaurus.py
(partagées avec l'outil check_interaction) ; ce module garde les noms utilisés par eval/.
"""
from ingestion.thesaurus import (
    ABREVIATIONS,
    INDEX_SUBSTANCES,
    NIVEAUX,
    ROOT,
    THESAURUS,
    Entree,
    cle,
    lire_index_substances,
    lire_thesaurus,
    niveaux_de,
)
from interactions.thesaurus import (
    entree_index,
    gravite,
    interaction_retenue,
    interactions,
    specificite,
    sujets_de,
)

__all__ = ["ABREVIATIONS", "INDEX_SUBSTANCES", "NIVEAUX", "ROOT", "THESAURUS", "Entree", "cle", "entree_index",
           "gravite", "interaction_retenue", "interactions", "lire_index_substances", "lire_thesaurus",
           "niveaux_de", "specificite", "sujets_de"]
