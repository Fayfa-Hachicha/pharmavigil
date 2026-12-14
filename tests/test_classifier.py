"""Classifieur de gravité : métriques, découpage et pré-annotation, sans modèle ni LLM."""
from collections import Counter

import pytest

from classifier.dataset import COLONNES
from classifier.metriques import matrice_confusion, rapport
from classifier.preannoter import Annotation, Annotations, ecrire, lire, message_du_lot, preannoter
from classifier.train import comparer, decouper, exemples_etiquetes, poids_des_classes, segments


def test_matrice_et_rapport():
    vrais = ["grave", "grave", "modéré", "bénin", "bénin", "bénin"]
    predits = ["grave", "non classé", "grave", "bénin", "bénin", "modéré"]
    assert matrice_confusion(vrais, predits) == [[1, 0, 0, 1], [1, 0, 0, 0], [0, 1, 2, 0]]
    m = rapport(vrais, predits)
    assert m["exactitude"] == pytest.approx(3 / 6)
    assert m["rappel_grave"] == 0.5 and m["precision_grave"] == 0.5        # « non classé » = erreur
    assert m["f1_modéré"] == 0.0
    assert m["f1_bénin"] == pytest.approx(0.8)
    assert m["f1_macro"] == pytest.approx((0.5 + 0.0 + 0.8) / 3)
    assert rapport([], [])["f1_macro"] == 0.0


def ligne(i: int, **champs) -> dict:
    return {c: "" for c in COLONNES} | {"id": f"G-{i:04d}", "effet": f"effet {i}"} | champs


def test_exemples_et_decoupage():
    lignes = ([ligne(i, gravite="grave") for i in range(20)] + [ligne(i, gravite=" Modéré ") for i in range(20, 60)]
              + [ligne(i, gravite="bénin") for i in range(60, 100)] + [ligne(100, gravite="écarter"), ligne(101)])
    exemples = exemples_etiquetes(lignes)
    assert len(exemples) == 100 and exemples[20]["etiquette"] == "modéré"
    train, val, test = decouper(exemples)
    assert (len(train), len(val), len(test)) == (70, 15, 15)
    assert Counter(ex["etiquette"] for ex in test) == {"grave": 3, "modéré": 6, "bénin": 6}       # stratifié
    assert not {ex["id"] for ex in train} & {ex["id"] for ex in test}
    assert [ex["id"] for ex in decouper(exemples)[2]] == [ex["id"] for ex in test]               # déterministe
    poids = poids_des_classes(train)
    assert poids[0] > poids[1] == poids[2]                                  # « grave », minoritaire, pèse plus
    assert segments(ligne(1, classe_organe="Affections oculaires")) == ("effet 1", "Affections oculaires")
    assert segments(ligne(1)) == ("effet 1", None)


def test_comparer():
    test = [{"etiquette": "grave"}, {"etiquette": "bénin"}]
    r = comparer(test, {"regles": ["grave", "non classé"], "fine_tune": ["grave", "bénin"]})
    assert r["configs"]["fine_tune"]["moyennes"]["f1_macro"] == pytest.approx(2 / 3)   # aucune ligne « modéré »
    assert r["configs"]["regles"]["matrice_confusion"]["lignes"][2] == [0, 0, 0, 1]


class FauxLLM:
    """Répond « grave » à tout, oublie le dernier id du premier appel et ajoute un id inconnu."""

    def __init__(self):
        self.messages: list[str] = []

    def structurer(self, systeme, message, schema):
        self.messages.append(message)
        ids = [li.split(" | ")[0] for li in message.splitlines()]
        if len(self.messages) == 1:
            ids = ids[:-1] + ["G-9999"]
        return Annotations(annotations=[Annotation(id=i, gravite="grave") for i in ids])


def test_preannotation(tmp_path):
    lignes = [ligne(1, classe_organe="Affections oculaires"), ligne(2, gravite_llm="bénin", gravite="bénin"),
              ligne(3), ligne(4)]
    assert message_du_lot(lignes[:1]) == "G-0001 | effet 1 | Affections oculaires"
    llm, sauvegardes = FauxLLM(), []
    assert preannoter(lignes, llm, taille_lot=2, apres_lot=lambda: sauvegardes.append(1)) == 3
    assert [x["gravite_llm"] for x in lignes] == ["grave", "bénin", "grave", "grave"]   # déjà rempli : gardé
    assert lignes[1]["gravite"] == "bénin" and "G-0002" not in "".join(llm.messages)
    assert len(llm.messages) == 3 and llm.messages[1] == "G-0003 | effet 3"            # ligne oubliée redemandée
    assert len(sauvegardes) == 2

    chemin = tmp_path / "effets.csv"
    ecrire(lignes, chemin)
    assert lire(chemin) == lignes
    # un fichier d'avant l'ajout de la colonne gravite_llm se lit aussi
    chemin.write_text("id,effet,gravite\nG-0001,Nausées,bénin\n", encoding="utf-8-sig")
    assert lire(chemin)[0] == ligne(1, effet="Nausées", gravite="bénin")
