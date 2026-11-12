"""Tests du découpage des rubriques 4.5 ANSM au format du thésaurus (ne dépendent d'aucune donnée)."""
import itertools

import pytest

from ingestion.interactions_45 import MAX_PARTENAIRE, est_format_thesaurus, niveau_de, partenaire_de, segments

TEXTE_45 = """Les médicaments susceptibles d'interagir avec les AVK sont très nombreux.
Associations contre-indiquées (voir rubrique 4.3)
(voir rubrique 4.3)
+ Miconazole (voie générale et gel buccal)
Hémorragies imprévisibles.
Associations déconseillées
+ AINS
Augmentation du risque hémorragique.
Si l'association ne peut être évitée, surveillance étroite.

+ Noscapine
Augmentation de l'effet de l'anticoagulant oral.
Associations faisant l’objet de précautions d’emploi
+ Fluconazole, itraconazole, voriconazole
Augmentation de l'effet de l'anticoagulant oral.
Interactions avec les examens paracliniques
Le produit peut fausser le dosage.
LIEES A LA CODEINE
Association à prendre en compte
+ Morphiniques
Dépression respiratoire."""


@pytest.mark.parametrize(("ligne", "attendu"), [
    ("Associations contre-indiquées", "contre-indiquée"),
    ("Association contre indiquée", "contre-indiquée"),
    ("ASSOCIATIONS CONTRE-INDIQUEES (voir rubrique 4.3)", "contre-indiquée"),
    ("Associations déconseillées (voir rubrique 4.4)", "déconseillée"),
    ("Associations faisant l’objet de précautions d’emploi", "précaution d'emploi"),
    ("Associations faisant l'objet d'une précaution d'emploi", "précaution d'emploi"),
    ("Associations à prendre en compte", "à prendre en compte"),
    ("Association a prendre en compte.", "à prendre en compte"),
    ("Associations déconseillées avec la warfarine chez le sujet âgé", None),   # phrase, pas un sous-titre
    ("+ AINS", None),
    ("Risque lié à l'hyperkaliémie", None),
])
def test_niveau_de(ligne, attendu):
    assert niveau_de(ligne) == attendu


@pytest.mark.parametrize(("ligne", "attendu"), [
    ("+ AINS", "AINS"),
    ("+  Miconazole (voie générale et gel buccal) ", "Miconazole (voie générale et gel buccal)"),
    ("+ Diurétiques hyperkaliémiants (amiloride, spironolactone, triamtérène)",
     "Diurétiques hyperkaliémiants (amiloride, spironolactone, triamtérène)"),       # liste de la classe gardée
    ("+ Hormones thyroïdiennes: levothyroxine, liothyronine", "Hormones thyroïdiennes: levothyroxine, liothyronine"),
    ("+ Voriconazole : (inhibiteur du CYP3A4) : L'administration concomitante augmente l'exposition.",
     "Voriconazole"),                                                                # phrase après « : » retirée
])
def test_partenaire_de(ligne, attendu):
    assert partenaire_de(ligne) == attendu


def test_partenaire_trop_long_coupe_sur_un_mot():
    nom = partenaire_de("+ " + "substances actives augmentant la kaliémie " * 10)
    assert len(nom) <= MAX_PARTENAIRE + 2 and nom.endswith(" …") and not nom[:-2].endswith(" ")
    assert nom.startswith("substances actives augmentant")


def test_est_format_thesaurus():
    assert est_format_thesaurus(TEXTE_45)
    assert est_format_thesaurus("Intro.\n   + AINS\nRisque.")
    assert not est_format_thesaurus("Associations déconseillées\nDiurétiques épargneurs de potassium : risque.")
    assert not est_format_thesaurus("Une dose de 5 + 10 mg.\n+\nRien.")


def test_segments_par_entree():
    segs = segments(TEXTE_45)
    lus = [(s.niveau, s.partenaire, TEXTE_45[s.debut:s.fin]) for s in segs]
    assert [(n, p) for n, p, _ in lus] == [
        (None, None),                                               # introduction
        ("contre-indiquée", "Miconazole (voie générale et gel buccal)"),
        ("déconseillée", "AINS"),
        ("déconseillée", "Noscapine"),
        ("précaution d'emploi", "Fluconazole, itraconazole, voriconazole"),
        (None, None),                                               # examens paracliniques
        ("à prendre en compte", "Morphiniques"),                    # « LIEES A LA CODEINE » isolé : ignoré
    ]
    assert lus[0][2] == "Les médicaments susceptibles d'interagir avec les AVK sont très nombreux."
    # l'entrée commence à sa ligne « + », s'arrête avant le sous-titre suivant, sans espaces en bordure
    assert lus[2][2] == ("+ AINS\nAugmentation du risque hémorragique.\n"
                         "Si l'association ne peut être évitée, surveillance étroite.")
    assert lus[5][2] == "Interactions avec les examens paracliniques\nLe produit peut fausser le dosage."
    textes = "\n".join(t for _, _, t in lus)
    for titre in ("Associations contre-indiquées", "(voir rubrique 4.3)", "Associations déconseillées",
                  "précautions d’emploi", "LIEES A LA CODEINE", "Association à prendre en compte"):
        assert titre not in textes, titre                           # sous-titres hors des passages
    for a, b in itertools.pairwise(segs):
        assert a.fin <= b.debut                                     # pas de chevauchement


def test_intertitre_de_groupe_remet_le_niveau_a_zero():
    texte = ("LIEES A LA SPIRONOLACTONE\nAssociations déconseillées\n+ Potassium\nHyperkaliémie.\n"
             "LIEES A L'ALTIZIDE\nTexte commun aux diurétiques.\n+ Lithium\nAugmentation de la lithémie.")
    assert [(s.niveau, s.partenaire) for s in segments(texte)] == [
        ("déconseillée", "Potassium"), (None, None), (None, "Lithium")]


def test_entree_avant_tout_sous_titre_sans_niveau():
    texte = "Intro.\n+ Interactions avec le CYP 450\nLe CYP2C9 est impliqué.\nAssociations déconseillées\n+ AINS\nRisque."
    assert [(s.niveau, s.partenaire) for s in segments(texte)] == [
        (None, None), (None, "Interactions avec le CYP 450"), ("déconseillée", "AINS")]
