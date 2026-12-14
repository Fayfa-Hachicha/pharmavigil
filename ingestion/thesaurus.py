"""
Lecture du Thésaurus des interactions médicamenteuses de l'ANSM (PDF, septembre 2023) et de ses deux index.

Structure d'une page du thésaurus : un sujet (substance ou classe) en gras corps 10, suivi éventuellement de
« Voir aussi : classe 1 - classe 2 … » (classes auxquelles il appartient), puis des entrées « + PARTENAIRE »
(gras corps 8). Chaque entrée a deux colonnes :
- à gauche (x ≈ 97) le mécanisme (« Augmentation du risque hémorragique… ») ;
- à droite (x ≈ 317) le niveau en gras (« CONTRE-INDICATION », « Association DECONSEILLEE », « Précaution
  d'emploi », « A prendre en compte », ou une combinaison « CI - ASDEC - PE - APEC » quand le niveau dépend de
  la dose), puis la conduite à tenir (« Si l'association ne peut être évitée, surveillance… »).

Index des substances : substance (gras) -> « en propre » (sujet du thésaurus) et/ou « Voir : classe 1 - … ».
Index des classes : classe (gras corps 13) -> « (substance 1, substance 2, …) ».
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf
from unidecode import unidecode

ROOT = Path(__file__).resolve().parents[1]
DOSSIER = ROOT / "data" / "sources" / "ansm" / "interactions"
THESAURUS = DOSSIER / "thesaurus_interactions_2023.pdf"
INDEX_SUBSTANCES = DOSSIER / "thesaurus_index_substances_2023-09.pdf"
INDEX_CLASSES = DOSSIER / "thesaurus_index_classes_2023-09.pdf"
URL_THESAURUS = "https://ansm.sante.fr/documents/reference/thesaurus-des-interactions-medicamenteuses-1"
URL_PDF_THESAURUS = ("https://ansm.sante.fr/uploads/2023/09/15/"
                     "20230915-thesaurus-interactions-medicamenteuses-septembre-2023.pdf")
NIVEAUX = ["contre-indiquée", "déconseillée", "précaution d'emploi", "à prendre en compte"]  # du plus grave au moins
ABREVIATIONS = {"CI": "contre-indiquée", "ASDEC": "déconseillée", "PE": "précaution d'emploi",
                "APEC": "à prendre en compte"}
X_COLONNE_DROITE = 250      # au-delà : niveau et conduite à tenir ; en deçà : mécanisme


def cle(texte: str) -> str:
    """Majuscules sans accents (« œ » -> « OE »), espaces réduits, sans pied de page « Page n sur m »."""
    t = re.sub(r"page \d+ sur \d+", " ", unidecode(texte), flags=re.IGNORECASE)
    return " ".join(t.upper().split())


def niveaux_de(libelle: str) -> list[str]:
    """« Association DECONSEILLEE » -> [déconseillée] ; « CI - ASDEC - APEC » -> [contre-indiquée, …]."""
    c = cle(libelle)
    if c.startswith("CONTRE-INDICATION"):
        return ["contre-indiquée"]
    if c.startswith("ASSOCIATION DECONSEILLEE"):
        return ["déconseillée"]
    if c.startswith("PRECAUTION D'EMPLOI"):
        return ["précaution d'emploi"]
    if c.startswith("A PRENDRE EN COMPTE"):
        return ["à prendre en compte"]
    morceaux = [m.strip() for m in c.split("-")]
    if morceaux and all(m in ABREVIATIONS for m in morceaux):
        return [ABREVIATIONS[m] for m in morceaux]
    return []


def _joindre(lignes: list[str]) -> str:
    return " ".join(" ".join(lignes).split())


def _suite(texte: str, ligne: str) -> str:
    """Ajoute une ligne de suite : un mot coupé en fin de ligne (« BÊTA- » + « BLOQUANTS ») est recollé sans
    espace ; le séparateur de liste « classe 1 - classe 2 » garde ses espaces (« - » précédé d'une espace)."""
    if re.search(r"\w-$", texte):
        return texte + ligne
    return texte + " " + ligne


@dataclass
class Entree:
    sujet: str              # substance ou classe (en majuscules, tel qu'écrit)
    partenaire: str
    niveaux: list[str]
    page: int               # numéro de page du PDF (1 = première page)
    texte: list[str] = field(default_factory=list)       # les deux colonnes, dans l'ordre de lecture du PDF
    mecanisme: list[str] = field(default_factory=list)   # colonne de gauche
    conduite: list[str] = field(default_factory=list)    # colonne de droite, sous le niveau

    @property
    def extrait(self) -> str:
        return _joindre(self.texte)

    @property
    def mecanisme_texte(self) -> str:
        return _joindre(self.mecanisme)

    @property
    def conduite_texte(self) -> str:
        return _joindre(self.conduite)

    # noms utilisés par mcp_server/tools/check_interaction.py
    texte_mecanisme = mecanisme_texte
    texte_conduite = conduite_texte

    def en_dict(self) -> dict:
        return {"sujet": self.sujet, "partenaire": self.partenaire, "niveaux": self.niveaux, "page": self.page,
                "mecanisme": self.mecanisme_texte, "conduite_a_tenir": self.conduite_texte}

    @classmethod
    def depuis_dict(cls, d: dict) -> "Entree":
        mecanisme = [d["mecanisme"]] if d.get("mecanisme") else []
        conduite = [d["conduite_a_tenir"]] if d.get("conduite_a_tenir") else []
        return cls(d["sujet"], d["partenaire"], list(d["niveaux"]), d["page"], texte=mecanisme + conduite,
                   mecanisme=mecanisme, conduite=conduite)


def _lignes(page) -> list[tuple[str, bool, float, float]]:
    """(texte, gras, corps, x) de chaque ligne non vide de la page."""
    resultat = []
    for bloc in page.get_text("dict")["blocks"]:
        for ligne in bloc.get("lines", []):
            spans = [s for s in ligne["spans"] if s["text"].strip()]
            if spans:
                texte = " ".join("".join(s["text"] for s in spans).split())
                gras = all("Bold" in s["font"] or s["flags"] & 16 for s in spans)
                resultat.append((texte, gras, spans[0]["size"], spans[0]["bbox"][0]))
    return resultat


def lire_thesaurus(chemin: Path = THESAURUS) -> tuple[list[Entree], dict[str, list[str]]]:
    """Entrées du thésaurus et classes de chaque sujet (« Voir aussi »)."""
    entrees: list[Entree] = []
    classes: dict[str, list[str]] = {}
    sujet, courante, voir_aussi = None, None, None
    precedente = None       # "sujet" ou "partenaire" quand la ligne précédente était ce nom en gras
    with pymupdf.open(chemin) as pdf:
        for pno, page in enumerate(pdf):
            for texte, gras, taille, x in _lignes(page):
                suite_de = precedente
                precedente = None
                if gras and taille >= 9.5 and x < 60 and suite_de == "sujet":       # sujet sur 2 lignes
                    ancien = cle(sujet)
                    sujet = _suite(sujet, texte)
                    classes[cle(sujet)] = classes.pop(ancien, [])
                    precedente = "sujet"
                elif (gras and x < 60 and suite_de == "partenaire" and not texte.startswith("+")
                      and courante is not None):                                     # partenaire sur 2 lignes
                    courante.partenaire = _suite(courante.partenaire, texte)
                    precedente = "partenaire"
                elif gras and taille >= 9.5 and x < 60:                     # nouveau sujet
                    sujet, courante, voir_aussi = texte, None, None
                    classes.setdefault(cle(sujet), [])
                    precedente = "sujet"
                elif sujet and texte.startswith("Voir aussi"):
                    voir_aussi = texte.split(":", 1)[1] if ":" in texte else ""
                    classes[cle(sujet)] = [c for c in (cle(x) for x in voir_aussi.split(" - ")) if c]
                elif voir_aussi is not None and courante is None and not gras and x < 60:
                    voir_aussi = _suite(voir_aussi, texte)                 # suite de « Voir aussi »
                    classes[cle(sujet)] = [c for c in (cle(x) for x in voir_aussi.split(" - ")) if c]
                elif gras and texte.startswith("+") and sujet:            # nouvelle entrée
                    courante = Entree(sujet, texte.lstrip("+ ").strip(), [], pno + 1)
                    entrees.append(courante)
                    voir_aussi = None
                    precedente = "partenaire"
                elif courante is not None and gras and x > X_COLONNE_DROITE and not courante.niveaux:
                    courante.niveaux = niveaux_de(texte)
                elif courante is not None and not gras and len(texte) > 1 and not texte.isdigit():
                    courante.texte.append(texte)
                    (courante.conduite if x > X_COLONNE_DROITE else courante.mecanisme).append(texte)
    return entrees, classes


def lire_index_substances(chemin: Path = INDEX_SUBSTANCES) -> dict[str, dict]:
    """{substance: {"propre": bool, "classes": [...]}} : une substance a des interactions « en propre » (elle
    est un sujet du thésaurus) et/ou via ses classes (« Voir : classe 1 - classe 2 »)."""
    index, courante, texte = {}, None, ""

    def fermer():
        if courante is not None:
            propre = "EN PROPRE" in cle(texte)
            classes = texte.split(":", 1)[1] if ":" in texte else ""
            index[courante] = {"propre": propre, "classes": [c for c in (cle(x) for x in classes.split(" - ")) if c]}

    with pymupdf.open(chemin) as pdf:
        for page in pdf:
            for t, gras, _, x in _lignes(page):
                if gras and x < 35:
                    fermer()
                    courante, texte = cle(t), ""
                elif courante is not None and not t.isdigit():
                    texte = _suite(texte, t)
    fermer()
    return index


def _separer_substances(liste: str) -> list[str]:
    """« (a, b (c, d), e) » -> [a, b (c, d), e] : virgules hors parenthèses internes. Le pied de page
    « Page n sur m » est retiré ; la parenthèse fermante manque parfois (« (adrenaline »)."""
    liste = re.sub(r"page \d+ sur \d+", " ", liste, flags=re.IGNORECASE).strip()
    liste = liste.removeprefix("(")
    if liste.endswith(")") and liste.count("(") < liste.count(")"):
        liste = liste[:-1]
    morceaux, profondeur, courant = [], 0, ""
    for car in liste:
        if car == "(":
            profondeur += 1
        elif car == ")":
            profondeur = max(0, profondeur - 1)
        if car == "," and profondeur == 0:
            morceaux.append(courant)
            courant = ""
        else:
            courant += car
    morceaux.append(courant)
    return [c for c in (cle(m) for m in morceaux) if c]


def lire_index_classes(chemin: Path = INDEX_CLASSES) -> dict[str, list[str]]:
    """{classe: [substances]} (noms normalisés par cle)."""
    index, courante, texte = {}, None, ""

    def fermer():
        if courante is not None:
            index[courante] = _separer_substances(texte)

    with pymupdf.open(chemin) as pdf:
        for page in pdf:
            for t, gras, taille, x in _lignes(page):
                if gras and taille >= 12 and x < 40:
                    fermer()
                    courante, texte = cle(t), ""
                elif courante is not None and not gras and not t.isdigit():
                    texte = _suite(texte, t)
    fermer()
    return index
