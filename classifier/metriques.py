"""Métriques de classification de la gravité (plan, section 9) : F1 macro, matrice de confusion, rappel « grave ».

Sans dépendance (pas de scikit-learn). Une prédiction hors des classes (« non classé » pour les règles,
« écarter » pour le LLM) compte comme une erreur : elle retire du rappel à la vraie classe et n'apporte de
précision à aucune.
"""
CLASSES = ("grave", "modéré", "bénin")


def matrice_confusion(vrais: list[str], predits: list[str], classes: tuple[str, ...] = CLASSES) -> list[list[int]]:
    """matrice[i][j] = exemples de vraie classe i prédits j ; dernière colonne = prédiction hors classes."""
    rang = {c: i for i, c in enumerate(classes)}
    matrice = [[0] * (len(classes) + 1) for _ in classes]
    for vrai, predit in zip(vrais, predits, strict=True):
        matrice[rang[vrai]][rang.get(predit, len(classes))] += 1
    return matrice


def rapport(vrais: list[str], predits: list[str], classes: tuple[str, ...] = CLASSES) -> dict[str, float]:
    """exactitude, f1_macro, puis precision_/rappel_/f1_ par classe (0 quand le dénominateur est nul)."""
    matrice = matrice_confusion(vrais, predits, classes)
    n = len(vrais)
    resultat = {"exactitude": sum(matrice[i][i] for i in range(len(classes))) / n if n else 0.0, "f1_macro": 0.0}
    f1s = []
    for i, classe in enumerate(classes):
        vp = matrice[i][i]
        predits_classe = sum(ligne[i] for ligne in matrice)
        vrais_classe = sum(matrice[i])
        precision = vp / predits_classe if predits_classe else 0.0
        rappel = vp / vrais_classe if vrais_classe else 0.0
        f1 = 2 * precision * rappel / (precision + rappel) if precision + rappel else 0.0
        f1s.append(f1)
        resultat |= {f"precision_{classe}": precision, f"rappel_{classe}": rappel, f"f1_{classe}": f1}
    resultat["f1_macro"] = sum(f1s) / len(f1s)
    return resultat
