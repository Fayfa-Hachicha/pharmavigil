from rag.citations import controler, decouper_phrases, numeros_cites


def test_numeros_cites_formats():
    assert numeros_cites("A [1]. B [2, 3]. C [3][4].") == [1, 2, 3, 4]


def test_citation_apres_le_point_rattachee_a_la_phrase():
    assert decouper_phrases("La dose est de 1 g. [1] Elle est renouvelable.") == \
        ["La dose est de 1 g. [1]", "Elle est renouvelable."]


def test_reponse_valide():
    c = controler("La dose usuelle chez l'adulte est de 1 g [1]. Ne pas dépasser 3 g par jour [1, 2].", 2)
    assert c.valide
    assert c.numeros == [1, 2]


def test_citation_hors_limites():
    c = controler("La dose usuelle chez l'adulte est de 1 g [3].", 2)
    assert not c.valide
    assert c.hors_limites == [3]
    assert "[3]" in c.probleme()


def test_phrase_sans_citation():
    c = controler("La dose usuelle chez l'adulte est de 1 g [1]. Ce médicament est très sûr.", 1)
    assert not c.valide
    assert c.phrases_sans_citation == ["Ce médicament est très sûr."]


def test_titres_de_liste_non_verifies():
    reponse = "Chez l'adulte :\n- prendre 1 g par prise [1]\n- espacer les prises de 4 heures au moins [1]"
    assert controler(reponse, 1).valide


def test_aucune_citation():
    c = controler("Je ne sais pas.", 3)
    assert not c.valide


def test_titres_en_gras_non_verifies():
    reponse = ("**Effets gastro-intestinaux**\n- diarrhée, nausées [1]\n"
               "- **Fréquents** :\n- éruption cutanée chez l'adulte [2]")
    assert controler(reponse, 2).valide
