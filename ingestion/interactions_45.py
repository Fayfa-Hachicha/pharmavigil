"""
Découpage des rubriques 4.5 ANSM rédigées au format du thésaurus des interactions : un segment par entrée
« + PARTENAIRE », avec le niveau du sous-titre qui la précède.

    Associations déconseillées          <- sous-titre de niveau : va dans le champ niveau, pas dans le texte
    + AINS                              <- début d'une entrée : interaction_avec = « AINS »
    Augmentation du risque hémorragique ...

Règles :
- le texte avant la première entrée forme un segment d'introduction (sans niveau ni partenaire) ;
- une entrée va de sa ligne « + » jusqu'à la ligne « + » suivante, au prochain sous-titre de niveau ou au
  prochain intertitre de fin (« Interactions avec les examens paracliniques », « Autres formes
  d'interactions », …), qui ouvre un segment sans niveau ni partenaire ;
- les sous-titres de niveau (et la ligne « (voir rubrique 4.x) » qui les suit parfois) ne sont dans aucun
  segment ; un intertitre de groupe (« LIEES A LA CODEINE ») remet le niveau courant à zéro ;
- un segment réduit à un intertitre isolé est ignoré ;
- partenaire : voir partenaire_de (la ligne « + » elle-même reste dans le texte de l'entrée).
Les segments sont des positions (début, fin) dans le texte : leur texte est une sous-chaîne exacte.
"""
import re
from dataclasses import dataclass

from unidecode import unidecode

# Sous-titre de niveau -> niveau (vocabulaire de schema.NIVEAUX_INTERACTION)
_NIVEAU = re.compile(
    r"^associations?\s+(?:"
    r"(?P<ci>contre[-\s]?indiquees?)|(?P<asdec>deconseillees?)|"
    r"(?P<pe>faisant\s+l'objet\s+(?:de|d'une)\s+precautions?\s+d'emploi)|(?P<apec>a\s+prendre\s+en\s+compte)"
    r")\s*(?:\(voir\s+rubriques?[^)]*\))?\s*\.?$")
_CODES = {"ci": "contre-indiquée", "asdec": "déconseillée", "pe": "précaution d'emploi",
          "apec": "à prendre en compte"}
_VOIR = re.compile(r"^\(voir\s+rubriques?\s+4\.\d[^)]*\)\.?$")
_GROUPE = re.compile(r"^liees?\s+(?:a|au|aux)\b")
_FIN = re.compile(r"^(?:interactions?\s+avec\s+les\s+examens\s+paracliniques|interferences?\s+avec\s+les\s+"
                  r"(?:analyses|examens)|autres\s+formes\s+d'interactions?|"
                  r"problemes\s+particuliers\s+du\s+desequilibre\s+de\s+l'inr)\b")


@dataclass(frozen=True)
class Segment:
    debut: int
    fin: int
    niveau: str | None
    partenaire: str | None


def _cle(ligne: str) -> str:
    return re.sub(r"\s+", " ", unidecode(ligne.replace("’", "'")).lower()).strip()


def niveau_de(ligne: str) -> str | None:
    """« Associations faisant l’objet de précautions d’emploi » -> « précaution d'emploi » ; sinon None."""
    m = _NIVEAU.match(_cle(ligne))
    return next(_CODES[k] for k, v in m.groupdict().items() if v) if m else None


MAX_PARTENAIRE = 150


def partenaire_de(ligne: str) -> str:
    """Nom du partenaire d'une ligne « + … ».

    « + AINS » -> « AINS » ; la liste entre parenthèses d'une classe est gardée (« Diurétiques hyperkaliémiants
    (amiloride, …) ») ; une phrase écrite sur la même ligne après « : » est retirée (« + Voriconazole : … Le
    risque … . » -> « Voriconazole ») ; au-delà de MAX_PARTENAIRE caractères, coupé sur un mot avec « … ».
    """
    nom = ligne.strip().lstrip("+").strip()
    avant, deux_points, apres = nom.partition(":")
    if deux_points and avant.strip() and apres.strip().endswith("."):
        nom = avant.strip()
    if len(nom) > MAX_PARTENAIRE:
        nom = nom[:MAX_PARTENAIRE].rsplit(" ", 1)[0].rstrip(" ,;:(") + " …"
    return nom


def _lignes(texte: str):
    """(début, fin, contenu) de chaque ligne ; début et fin encadrent le contenu sans espaces de bordure."""
    debut = 0
    for ligne in texte.split("\n"):
        contenu = ligne.strip()
        a = debut + len(ligne) - len(ligne.lstrip())
        yield a, a + len(contenu), contenu
        debut += len(ligne) + 1


def est_format_thesaurus(texte: str) -> bool:
    """Au moins une entrée « + … » en début de ligne."""
    return any(c.startswith("+") and len(c) > 1 for _, _, c in _lignes(texte))


def segments(texte: str) -> list[Segment]:
    """Segments d'une rubrique 4.5 au format thésaurus (voir le docstring du module)."""
    resultat: list[Segment] = []
    courant: dict | None = None      # segment en cours : debut, fin, niveau, partenaire, lignes
    niveau: str | None = None
    apres_titre = False

    def fermer():
        nonlocal courant
        if courant and courant["fin"] is not None:
            isole = courant["lignes"] == 1 and courant["partenaire"] is None and courant["intertitre"]
            if not isole:
                resultat.append(Segment(courant["debut"], courant["fin"], courant["niveau"], courant["partenaire"]))
        courant = None

    def ouvrir(debut, niveau_segment, partenaire, intertitre=False):
        nonlocal courant
        fermer()
        courant = {"debut": debut, "fin": None, "niveau": niveau_segment, "partenaire": partenaire,
                   "lignes": 0, "intertitre": intertitre}

    for debut, fin, contenu in _lignes(texte):
        if not contenu:
            continue
        cle = _cle(contenu)
        if (n := niveau_de(contenu)) is not None:
            fermer()
            niveau, apres_titre = n, True
            continue
        if apres_titre and _VOIR.match(cle):
            continue
        apres_titre = False
        if contenu.startswith("+") and len(contenu) > 1:
            ouvrir(debut, niveau, partenaire_de(contenu))
        elif _GROUPE.match(cle):
            niveau = None
            ouvrir(debut, None, None, intertitre=True)
        elif _FIN.match(cle):
            ouvrir(debut, None, None, intertitre=True)
        elif courant is None:
            ouvrir(debut, niveau, None)
        courant["fin"] = fin
        courant["lignes"] += 1
    fermer()
    return resultat
