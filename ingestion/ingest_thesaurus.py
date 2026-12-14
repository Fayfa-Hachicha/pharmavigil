"""
Thésaurus ANSM des interactions médicamenteuses (PDF) -> data/processed/thesaurus.json.

    python -m ingestion.ingest_thesaurus

Contenu du JSON :
- source : fichiers PDF lus et URL ;
- entrees : une entrée par (sujet, partenaire) : niveaux (un seul, ou plusieurs quand le niveau dépend de la
  dose ou du contexte), mécanisme (colonne de gauche), conduite à tenir (colonne de droite), page du PDF ;
- classes_des_sujets : sujet -> classes auxquelles il appartient (« Voir aussi ») ;
- index_substances : substance -> {propre, classes} (index des substances du thésaurus) ;
- index_classes : classe -> substances (index des classes pharmaco-thérapeutiques) ;
- statistiques.
"""
import json
from collections import Counter
from pathlib import Path

from ingestion.dci_cibles import DCI_CIBLES
from ingestion.thesaurus import (
    INDEX_CLASSES,
    INDEX_SUBSTANCES,
    THESAURUS,
    URL_PDF_THESAURUS,
    URL_THESAURUS,
    Entree,
    cle,
    lire_index_classes,
    lire_index_substances,
    lire_thesaurus,
)

ROOT = Path(__file__).resolve().parents[1]
SORTIE = ROOT / "data" / "processed" / "thesaurus.json"


def statistiques(entrees: list[Entree], classes_des_sujets: dict[str, list[str]], index_substances: dict,
                 index_classes: dict[str, list[str]]) -> dict:
    from interactions.thesaurus import entree_index

    paires = Counter((cle(e.sujet), cle(e.partenaire)) for e in entrees)
    classes_citees = {c for infos in index_substances.values() for c in infos["classes"]}
    return {
        "entrees": len(entrees),
        "sujets": len(classes_des_sujets),
        "sujets_avec_voir_aussi": sum(bool(v) for v in classes_des_sujets.values()),
        "entrees_multi_niveaux": sum(len(e.niveaux) > 1 for e in entrees),
        "entrees_sans_niveau": sum(not e.niveaux for e in entrees),
        "entrees_sans_mecanisme": sum(not e.mecanisme for e in entrees),
        "entrees_sans_conduite": sum(not e.conduite for e in entrees),
        "paires_sujet_partenaire_en_double": sum(n > 1 for n in paires.values()),
        "niveaux": dict(Counter(n for e in entrees for n in e.niveaux)),
        "substances_index": len(index_substances),
        "classes_index": len(index_classes),
        "classes_de_l_index_des_substances_absentes_de_l_index_des_classes": sorted(classes_citees - set(index_classes)),
        "substances_absentes_de_leur_classe": sorted(
            f"{s} / {c}" for s, infos in index_substances.items() for c in infos["classes"]
            if c in index_classes and s not in index_classes[c]),
        "molecules_cibles_absentes": sorted(m for m in DCI_CIBLES if entree_index(m, index_substances) is None),
    }


def main() -> None:
    entrees, classes_des_sujets = lire_thesaurus()
    index_substances = lire_index_substances()
    index_classes = lire_index_classes()
    stats = statistiques(entrees, classes_des_sujets, index_substances, index_classes)
    donnees = {
        "source": {"fichier": THESAURUS.name, "index_substances": INDEX_SUBSTANCES.name,
                   "index_classes": INDEX_CLASSES.name, "url": URL_THESAURUS, "url_pdf": URL_PDF_THESAURUS,
                   "version": "15/09/2023 (plus mis à jour, en ligne jusqu'au 15/06/2027)"},
        "entrees": [e.en_dict() for e in entrees],
        "classes_des_sujets": classes_des_sujets,
        "index_substances": index_substances,
        "index_classes": index_classes,
        "statistiques": stats,
    }
    SORTIE.parent.mkdir(parents=True, exist_ok=True)
    SORTIE.write_text(json.dumps(donnees, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{stats['entrees']} entrées, {stats['sujets']} sujets, {stats['classes_index']} classes, "
          f"{stats['substances_index']} substances -> {SORTIE.relative_to(ROOT)}")
    for k, v in stats.items():
        print(f"  {k} : {v}")


if __name__ == "__main__":
    main()
