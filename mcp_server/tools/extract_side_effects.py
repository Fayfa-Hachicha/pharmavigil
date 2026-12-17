"""Outil MCP extract_side_effects : liste structurée des effets indésirables d'un médicament.

Entrée : drug (substance ou nom commercial) + filtres optionnels (source, doc_type).
Sortie : JSON structuré, un élément par effet : libellé, fréquence (très fréquent… fréquence indéterminée),
classe de système d'organes, gravité (règles de classifier/regles.py, en attendant le classifieur fine-tuné)
et passage source (chunk_id, référence, URL) pour la citation.

1. Choix du document : on ne cherche pas par similarité, on prend toute la rubrique « effets indésirables »
   (RCP 4.8, notice 4) d'UN document de la molécule, lue dans les métadonnées des passages. Ordre de
   préférence : substance seule (pas une association), RCP (fréquences normalisées), texte le plus complet.
2. Extraction, par ordre de précision :
   a. RCP ANSM dont la page brute est en cache (data/raw/ansm_html/<CIS>.html) : lecture des TABLEAUX HTML
      (colonnes ou lignes de fréquence, classes d'organes) ; le texte indexé, lui, a perdu les colonnes ;
   b. sinon, lecture ligne à ligne du texte des passages : en-têtes de fréquence (« Fréquent : … »,
      « Effets indésirables rares : … »), classes d'organes (« Affections gastro-intestinales »), listes.
      Dans un tableau linéarisé, la colonne d'un effet est perdue : la fréquence est alors « non précisée »
      plutôt que devinée ;
   c. notices EMA : lecture puce par puce (effets_notice_ema), car le texte du PDF a perdu ses retours à la ligne.
"""
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from classifier.predire import graduer
from classifier.regles import RANG_GRAVITE, Gravite, gravite_par_regles, normaliser
from mcp_server.tools.search_leaflets import ErreurParametre, filtre_medicament
from rag.rubriques import SECTIONS, est_association
from rag.types import Passage, correspond

MIN_EFFETS_TABLEAUX = 5
RAW_ANSM = Path(__file__).resolve().parents[2] / "data" / "raw" / "ansm_html"

Frequence = Literal["très fréquent", "fréquent", "peu fréquent", "rare", "très rare", "fréquence indéterminée",
                    "non précisée"]
FREQUENCES: tuple[Frequence, ...] = ("très fréquent", "fréquent", "peu fréquent", "rare", "très rare",
                                     "fréquence indéterminée", "non précisée")
RANG_FREQUENCE = {f: i for i, f in enumerate(FREQUENCES)}
DEFINITIONS_FREQUENCE = {
    "très fréquent": "≥ 1/10", "fréquent": "≥ 1/100 à < 1/10", "peu fréquent": "≥ 1/1 000 à < 1/100",
    "rare": "≥ 1/10 000 à < 1/1 000", "très rare": "< 1/10 000",
    "fréquence indéterminée": "ne peut être estimée sur la base des données disponibles",
}

# libellé normalisé (sans accents) -> fréquence ; l'ordre compte (« tres frequent » avant « frequent »)
_LIBELLES = [
    (r"tres frequent(?:e|s|es)?|very common", "très fréquent"),
    (r"peu frequent(?:e|s|es)?|uncommon|peu courant(?:e|s|es)?", "peu fréquent"),
    (r"frequent(?:e|s|es)?|common|courant(?:e|s|es)?", "fréquent"),
    (r"tres rare(?:s)?|very rare", "très rare"),
    (r"rare(?:s)?", "rare"),
    ((r"(?:a |de )?frequence (?:indeterminee|inconnue|non connue)|not known|frequency not known|"
      r"indeterminee"), "fréquence indéterminée"),
]
_EN_TETE = re.compile(
    r"^[-•·*\s]*(?:les\s+)?(?:effets?\s+(?:indesirables?\s+|secondaires?\s+)?)?(?:(?:qui\s+sont|sont)\s+)?"
    r"(" + "|".join(m for m, _ in _LIBELLES) + r")\b\s*(.*)$")
_CLASSE_ORGANE = re.compile(
    r"^(affections?|troubles?|infections?|investigations|lesions|tumeurs|caracteristiques|actes medicaux|"
    r"problemes|anomalies|disorders|general disorders|injury|neoplasms|investigations)\b")
_BRUIT = re.compile(
    r"declaration des effets|signalement|https?://|www\.|centres? regionaux|site internet|systeme national|"
    r"comme tous les medicaments|sont classes par|frequences? (?:sont|est) definies?|convention suivante|"
    r"si vous ressentez|parlez-en|en signalant|vous pouvez egalement|ne surviennent pas systematiquement|"
    r"classe de systeme|classes? de systemes|system organ class|^frequence$|^effets? indesirables?$|"
    r"^tableau\b|resume du profil|liste des effets")
# en plus, pour un libellé seul (pas pour une ligne entière, qui peut contenir un renvoi après un effet)
_BRUIT_EFFET = re.compile(r"rubrique|paragraphe|\bvoir\b|informations|etudes? cliniques?|effets? indesirables?|"
                          r"\d\s*/\s*\d|\b(?:19|20)\d\d\b|voies? d'administration|^frequemment$")
_DEFINITION = re.compile(r"^[:(\s]*(?:(?:peu(?:t|vent)|pouvant) (?:affecter|toucher|concerner)|[≥>≤<³]|\d[\d\s]*/|"
                         r"la frequence ne peut|ne peut etre estimee|affecte|plus d.?1|moins d.?1|jusqu)")
_VERBE = re.compile(r"\b(?:a ete|ont ete|impose|imposent|peut|peuvent|doit|doivent|est|sont|ont|"
                    r"survenir|rapporte|rapportes|observe|observes|signale|signales|consultez|arretez|"
                    r"arreter|avertir|prenez|contactez)\b")
_DEBUT_DE_PHRASE = re.compile(r"^(?:leur|il|elle|ils|elles|ce|cet|cette|ces|vous|si|en cas|dans ce cas|voir|"
                              r"chez|lors|pendant|depuis|apres|avant|prenant|utilisant|presentant|ayant|recevant|"
                              r"ceci|cela|susceptibles?|pouvant)\b")
_FIN_INCOMPLETE = re.compile(r"\b(?:de|du|des|et|ou|a|la|le|les|au|aux|par|pour|avec|sans|en)$")
_EN_TETE_TABLEAU = re.compile(r"classe|systeme|organe|meddra|soc\b|^frequence|effets? indesirables?$")
# en-tête au milieu d'une ligne (notices PDF) : « … démangeaisons. Effets indésirables peu fréquents (peuvent
# affecter … » ou « … rapportés : Très rares : pouvant affecter … ». Manqué, il donnerait aux effets qui suivent la
# fréquence du groupe précédent : « choc allergique » deviendrait fréquent au lieu de rare.
_EN_TETE_DANS_LIGNE = re.compile(
    r"(?<=\S)\s+(?="
    r"(?:Très fréquents?|Peu fréquents?|Fréquents?|Très rares?|Rares?|Fréquence (?:indéterminée|inconnue))"
    r"\s*(?:\(|:\s*(?:peu(?:t|vent)|pouvant|la fréquence|chez))"
    r"|Effets (?:indésirables|secondaires) (?:très |peu )?(?:fréquents?|rares?)\s*(?:\(|:)"
    r"|Effets (?:indésirables|secondaires) (?:à|de) fréquence (?:indéterminée|inconnue)"
    r"|Depuis la commercialisation)")
_MOT_FREQUENCE =re.compile(r"\b(?:frequents?|rares?|indetermine[es]?|common|uncommon)\b")
_RENVOI = re.compile(r"\(?\s*(?:voir|cf\.?|see)\s+(?:(?:la|les|aux?|en)\s+)?(?:rubriques?|sections?|paragraphes?)\s*"
                     r"\d{1,2}(?:\.\d{1,2})?(?:\s*(?:,|et|and)\s*\d{1,2}(?:\.\d{1,2})?)*\s*\)?", re.IGNORECASE)
_PREFIXE = re.compile(r"^(?:incluant|y compris|notamment|dont|tels? que|telles? qu[e']|comme|des|une|un|les|la|le)\s+"
                      r"|^(?:l'|l’|d'|d’)", re.IGNORECASE)
_ARTICLE = re.compile(r"^(?:du|de|des|d'|d’|la|le|les|l'|l’|au|aux|a|par|pour|avec|sans|en|dans|sur|chez)\b")
_NOTE = re.compile(r"(?:\s+|(?<=[a-zé)]))(?:\d{1,2}|[*†‡§]+)(?=\s*(?:[,;.]|$))")   # appels de note : « Purpura 2 »


class EffetIndesirable(BaseModel):
    effet: str = Field(description="libellé de l'effet, tel qu'écrit dans la notice")
    frequence: Frequence
    classe_organe: str | None = Field(default=None, description="classe de système d'organes (MedDRA), si donnée")
    gravite: Gravite
    gravite_methode: Literal["regles", "classifieur"] = "regles"
    chunk_id: str = Field(description="passage source, à citer")
    reference: str
    url: str
    page: int | None = None


class SourceEffets(BaseModel):
    chunk_id: str
    reference: str
    url: str
    page: int | None = None


class ResultatEffets(BaseModel):
    drug: str
    drug_name: str | None = Field(default=None, description="spécialité dont la notice a été lue")
    source: str | None = None
    doc_type: str | None = None
    revision_date: str | None = None
    methode: Literal["tableaux_html", "texte", "aucune"] = "aucune"
    nb_effets: int
    effets: list[EffetIndesirable]
    sources: list[SourceEffets]
    definitions_frequence: dict[str, str] = Field(default_factory=lambda: dict(DEFINITIONS_FREQUENCE))
    message: str | None = Field(default=None, description="explication quand rien n'a été trouvé")


# ---------------------------------------------------------------- 1. Choix du document
def passages_effets(payloads: list[dict], drug: str, source: str | None = None,
                    doc_type: str | None = None) -> tuple[list[Passage], str | None]:
    """Passages de la rubrique effets indésirables du meilleur document de ce médicament (ordre du texte)."""
    filtre = filtre_medicament(drug, payloads)
    if filtre is None:
        return [], (f"Médicament « {drug} » introuvable dans le corpus (ANSM, EMA). Essayez la substance active "
                    "(DCI) ou un autre nom commercial.")
    if source:
        filtre = {**filtre, "source": source}
    documents: dict[str, list[dict]] = defaultdict(list)
    for p in payloads:
        dt = p.get("doc_type")
        if doc_type and dt != doc_type:
            continue
        if p.get("section_num") in SECTIONS["effets_indesirables"].get(dt, []) and correspond(p, filtre):
            documents[p["doc_id"]].append(p)
    if not documents:
        return [], f"Aucune rubrique « effets indésirables » trouvée pour « {drug} » avec ces filtres."

    def preference(doc: list[dict]) -> tuple:
        p = doc[0]
        # RCP ANSM (tableaux HTML lisibles) > notice (listes par fréquence) > RCP EMA (tableaux PDF linéarisés)
        if p.get("doc_type") == "rcp":
            lisibilite = 0 if p.get("source") == "ANSM" else 2
        else:
            lisibilite = 1
        return (est_association(Passage.depuis_payload(p, 0)), lisibilite,
                -sum(len(x["text"]) for x in doc), p["doc_id"])

    meilleur = min(documents.values(), key=preference)
    meilleur.sort(key=lambda p: (p.get("char_start", 0), p.get("position", 0)))
    return [Passage.depuis_payload(p, 1.0) for p in meilleur], None


# ---------------------------------------------------------------- 2. Petits outils de texte
def _plier(texte: str) -> str:
    """Minuscules sans accents, caractère pour caractère (même longueur que le texte : les positions d'une
    correspondance valent dans le texte d'origine)."""
    return "".join((unicodedata.normalize("NFD", c)[0] if c.isalpha() else c).lower() for c in texte)


def frequence_de(texte: str) -> tuple[Frequence | None, str]:
    """(fréquence, reste du texte d'origine) s'il commence par un libellé de fréquence ; (None, texte) sinon."""
    texte = " ".join(texte.split())
    m = _EN_TETE.match(_plier(texte))
    if not m:
        return None, texte
    frequence = next(f for motif, f in _LIBELLES if re.fullmatch(motif, m.group(1)))
    return frequence, texte[m.start(2):].strip()


def _sans_parentheses_externes(texte: str) -> list[str]:
    """Découpe sur , ; et « et » au premier niveau (pas dans les parenthèses)."""
    morceaux, niveau, courant = [], 0, ""
    for c in texte:
        if c in "([":
            niveau += 1
        elif c in ")]":
            niveau = max(0, niveau - 1)
        if c in ",;" and niveau == 0:
            morceaux.append(courant)
            courant = ""
        else:
            courant += c
    morceaux.append(courant)
    return morceaux


def nettoyer(effet: str) -> str:
    effet = _RENVOI.sub("", effet)
    effet = _NOTE.sub("", effet)
    effet = re.sub(r"\(\s*\)", "", effet)
    if " : " in effet:                                  # « Très exceptionnelles : thrombopénie »
        effet = effet.rsplit(" : ", 1)[1]
    effet = re.sub(r"\s+", " ", effet).strip(" .:;,-–•·*	")
    if effet.count(")") > effet.count("("):             # « Embolie pulmonaire) » : parenthèse coupée par une virgule
        effet = effet.rstrip(")").strip()
    elif effet.count("(") > effet.count(")"):
        effet = effet.split("(")[0].strip() if effet.rfind("(") > 0 else effet.lstrip("(")
    while (m := _PREFIXE.match(effet)):
        effet = effet[m.end():]
    return effet[:1].upper() + effet[1:] if effet else effet


def _separer_et(morceau: str) -> list[str]:
    """« Diarrhées et nausées » -> 2 effets, seulement si la partie droite est elle-même un effet connu des
    règles de gravité : « Dermatite bulleuse et exfoliative » ou « … du temps de saignement et du temps de
    Quick » restent entiers."""
    hors_parentheses = re.sub(r"\([^()]*\)", lambda m: " " * len(m.group(0)), morceau)
    for m in re.finditer(r"\s+(?:et|ou|and|or)\s+", hors_parentheses):
        droite = morceau[m.end():]
        if not _ARTICLE.match(_plier(droite)) and gravite_par_regles(droite.split("(")[0]) != "non classé":
            return [morceau[:m.start()], *_separer_et(droite)]
    return [morceau]


def libelles(texte: str) -> list[str]:
    """Effets cités dans un morceau de liste : « Diarrhées, douleurs abdominales. » -> 2 effets.

    Seule la première phrase compte (la suite est un conseil : « Il faut arrêter le traitement… »). Un
    morceau trop long pour être un libellé, ou qui est une phrase, garde seulement les termes médicaux entre
    parenthèses (« … gonflement du visage (œdème de Quincke) » -> « Œdème de Quincke »)."""
    phrase = re.split(r"(?<=[a-zéèàù)])\.\s+(?=[A-ZÉÈÀ])|\.\s*$|\s[–—-]\s", _RENVOI.sub("", texte).strip())[0]
    resultat = []
    for morceau in _sans_parentheses_externes(phrase):
        for partie in _separer_et(morceau):
            effet = nettoyer(partie)
            if not effet or not re.search(r"[^\W\d_]{3,}", effet):
                continue
            norm = normaliser(effet)
            if (_BRUIT.search(norm) or _BRUIT_EFFET.search(norm) or _DEFINITION.match(norm)
                    or _DEBUT_DE_PHRASE.match(norm) or _EN_TETE.fullmatch(_plier(effet))):
                continue
            if _FIN_INCOMPLETE.search(norm) or len(_MOT_FREQUENCE.findall(norm)) >= 2:
                continue                                 # « AVC et de », « Fréquent Peu fréquent Fréquent »
            hors_parentheses = re.sub(r"\([^()]*\)", "", norm)
            if len(effet) > 80 or _VERBE.search(hors_parentheses):
                resultat += [nettoyer(t) for p in re.findall(r"\(([^()]{3,60})\)", effet)
                             for t in _sans_parentheses_externes(p) if not _VERBE.search(normaliser(t))]
                continue
            resultat.append(effet)
    return [e for e in resultat if e and not re.fullmatch(r"[\d\W]+", e)]


# ---------------------------------------------------------------- 3a. Tableaux HTML (RCP ANSM)
def _grille(table) -> list[list[str]]:
    """Cellules du tableau en grille (rowspan / colspan dépliés), texte d'un <p> par ligne."""
    lignes: list[list[str]] = []
    en_attente: dict[tuple[int, int], str] = {}
    for i, tr in enumerate(table.find_all("tr")):
        ligne, j = [], 0
        for cellule in tr.find_all(["td", "th"]):
            while (i, j) in en_attente:
                ligne.append(en_attente.pop((i, j)))
                j += 1
            for sup in cellule.find_all("sup"):
                sup.decompose()
            blocs = [" ".join(p.get_text(" ").split()) for p in cellule.find_all(["p", "li"])] \
                or [" ".join(cellule.get_text(" ").split())]
            texte = "\n".join(b for b in blocs if b)
            colspan = int(cellule.get("colspan", 1) or 1)
            rowspan = int(cellule.get("rowspan", 1) or 1)
            for c in range(colspan):
                ligne.append(texte)
                for r in range(1, rowspan):
                    en_attente[(i + r, j + c)] = texte
            j += colspan
        while (i, j) in en_attente:
            ligne.append(en_attente.pop((i, j)))
            j += 1
        lignes.append(ligne)
    return lignes


def _frequence_cellule(texte: str) -> Frequence | None:
    """Fréquence d'une cellule d'en-tête (« Rare (≥ 1/10 000 à < 1/1 000) ») ; None si c'est autre chose."""
    frequence, reste = frequence_de(texte.replace("\n", " "))
    if frequence and (not reste or _DEFINITION.match(normaliser(reste)) or len(reste) < 40):
        return frequence
    return None


def effets_tableau(table) -> list[tuple[str, Frequence, str | None]]:
    """(effet, fréquence, classe d'organes) d'un tableau d'effets indésirables ; [] si ce n'en est pas un."""
    grille = _grille(table)
    resultat: list[tuple[str, Frequence, str | None]] = []
    colonnes: dict[int, Frequence] = {}
    classe_courante: str | None = None            # classe donnée par une ligne sur toute la largeur
    for ligne in grille:
        frequences = {j: f for j, t in enumerate(ligne) if (f := _frequence_cellule(t))}
        premiere = ligne[0].replace("\n", " ").strip() if ligne else ""
        est_classe = bool(_CLASSE_ORGANE.match(normaliser(premiere))) and len(premiere) < 110
        if len(frequences) >= 2:
            if 0 in frequences or not premiere or _EN_TETE_TABLEAU.search(normaliser(premiere)):
                colonnes = frequences                 # ligne d'en-tête : une colonne par fréquence
            else:                                     # « effet | fréquence selon l'indication… » : la plus haute
                f = min(frequences.values(), key=RANG_FREQUENCE.get)
                resultat += [(e, f, classe_courante) for bloc in ligne[0].split("\n") for e in libelles(bloc)]
            continue
        if len(set(ligne)) <= 1 or (est_classe and not any(t.strip() for t in ligne[1:])):
            if est_classe:                            # classe seule sur sa ligne (sinon : ligne vide, notes)
                classe_courante = premiere
            continue
        classe = premiere if est_classe else classe_courante
        if colonnes:
            for j, f in colonnes.items():
                # la 1re colonne est une fréquence (« Très fréquent ») quand les classes ont leur propre ligne
                if j < len(ligne) and not (j == 0 and est_classe):
                    resultat += [(e, f, classe) for bloc in ligne[j].split("\n") for e in libelles(bloc)]
        elif len(frequences) == 1:                    # orientation en lignes : « classe | fréquence | effets »
            (jf, f), = frequences.items()
            for j, texte in enumerate(ligne):
                if j == jf or texte == ligne[jf] or (j == 0 and est_classe):
                    continue
                resultat += [(e, f, classe) for bloc in texte.split("\n") for e in libelles(bloc)]
    return resultat


def effets_html(html: str) -> list[tuple[str, Frequence, str | None]]:
    """Effets des tableaux de la rubrique 4.8 du RCP d'une page ANSM."""
    from bs4 import BeautifulSoup

    panneau = BeautifulSoup(html, "html.parser").find(id="tabpanel-rcp-panel")
    if panneau is None:
        return []
    dans_48, resultat = False, []
    for el in panneau.find_all(["p", "table"]):
        if el.name == "p" and not el.find_parent("table"):
            titre = " ".join(el.get_text(" ").split())
            if re.match(r"^4\.8\.?\s", titre):
                dans_48 = True
            elif dans_48 and re.match(r"^(4\.9|5\.?\d*)\.?\s", titre):
                break
        elif el.name == "table" and dans_48 and not el.find_parent("table"):
            resultat += effets_tableau(el)
    return resultat


# ---------------------------------------------------------------- 3b. Texte des passages
def effets_texte(passages: list[Passage]) -> list[tuple[str, Frequence, str | None, Passage]]:
    """Lecture ligne à ligne du texte indexé (listes « Fréquent : … », notices, tableaux linéarisés)."""
    resultat = []
    frequence: Frequence | None = None
    classe: str | None = None
    en_tete_precedent = False            # deux en-têtes de suite = liste de définitions ou en-tête de tableau
    for passage in passages:
        # notices PDF : puces et en-têtes de fréquence arrivent au milieu d'une ligne
        texte = _EN_TETE_DANS_LIGNE.sub("\n", re.sub(r"\s*[•▪■]\s*", "\n• ", passage.texte))
        for ligne in texte.split("\n"):
            ligne = ligne.strip()
            norm = normaliser(ligne)
            if not ligne or re.fullmatch(r"[\d\W]+", ligne):
                continue
            f, reste = frequence_de(ligne)
            if f and _CLASSE_ORGANE.match(norm) is None:
                items = "" if _DEFINITION.match(normaliser(reste)) else reste.lstrip(":)– -").strip()
                if items.startswith("(") or not re.search(r"[^\W\d_]{3,}", items):
                    items = ""
                if not items and en_tete_precedent:
                    frequence = None             # colonnes perdues : on ne devine pas
                else:
                    frequence = f
                en_tete_precedent = not items
                resultat += [(e, frequence or "non précisée", classe, passage) for e in libelles(items)]
                continue
            if _BRUIT.search(norm):
                continue
            m = _CLASSE_ORGANE.match(norm)
            if m and len(ligne) < 110:
                avant, _, apres = ligne.partition(":")
                classe = avant.strip(" .")
                if apres.strip():
                    resultat += [(e, frequence or "non précisée", classe, passage) for e in libelles(apres)]
                continue
            en_tete_precedent = False
            resultat += [(e, frequence or "non précisée", classe, passage) for e in libelles(ligne)]
    return resultat


# ---------------------------------------------------------------- 3c. Notices EMA
_MOTS_FREQUENCE = r"très fréquente?s?|peu fréquente?s?|fréquente?s?|très rares?|rares?|fréquence (?:indéterminée|inconnue)"
# puce ou en-tête de fréquence, où qu'il soit dans la ligne
_JETON_EMA = re.compile(
    r"(?:^|(?<=\s))(?P<puce>[•▪■·]|-(?=\s))\s*"
    r"|(?:^|(?<=[\s.;)]))(?:Effets (?:indésirables|secondaires) (?:(?:à|de) )?(?P<long>" + _MOTS_FREQUENCE + r")\b"
    r"|(?P<court>(?=[TPFR])(?i:" + _MOTS_FREQUENCE + r"))(?=\s*(?:\(|:|•|-\s|chez\b|$)))")
_DEFINITION_EMA = re.compile(r"^\W*(?:\([^()]*\)|[^•]*?\bsur [\d\s]+\d|la fréquence[^•]*?disponibles)?[\s:.)]*")
_UNE_PERSONNE_SUR = re.compile(r"(plus\s+d[e’']\s*)?(?:une|1)\s+(?:personne|patient|enfant)s?\s+sur\s+(\d[\d\s]*)")
_PAR_NOMBRE: dict[int, Frequence] = {10: "fréquent", 100: "peu fréquent", 1000: "rare", 10000: "très rare"}
_PAR_ADVERBE = re.compile(r"\b(?:vue?s?|observée?s?|constatée?s?) (très )?(rarement|fréquemment)\b")
_EFFET_ET_FREQUENCE = re.compile(r"^(.+?), (" + _MOTS_FREQUENCE + r") \(")          # « Acidocétose, peu fréquent (… »
_ANNONCE_SIGNES = re.compile(r"\b(?:signes?|symptômes?)\b[^.]*:$", re.IGNORECASE)
_FREQUENCE_DU_GROUPE = re.compile(r"fréquence de ces [^.]*? est (" + _MOTS_FREQUENCE + r")\b")
_FREQUENCE_ET_EFFETS = re.compile(r"\b(" + _MOTS_FREQUENCE + r") \(([^();]+);")     # « très rares (choc… ; pouvant… »
_COMPLEMENT = re.compile(r"^(?:dans|de|d[’']|du|des|à|au|aux|en|sur|sous|votre|vos|provenant|survenant)(?:\s|\b(?<=[’']))", re.IGNORECASE)
# ce qui suit explique l'effet (cause, conséquence, circonstances) : hors du libellé
_EXPLICATION = re.compile(
    r"\s*,?\s+(?:qui|pouvant|peut|entraînant|provoquant|lorsque|lors d|se traduisant|mise? en évidence|en cas d|"
    r"en complication|avec parfois|par exemple|y compris|notamment|comme|tel(?:le)?s? que?|dont|"
    r"vue?s?|observée?s?|constatée?s?|chez)(?=[\s’']|$).*$|\s+[–—]\s.*$", re.DOTALL)
_PARENTHESE_EXPLICATIVE = re.compile(
    r"\s*\((?:ce qui|visible|les s|pouvant|peu(?:t|vent)\b|voir|jusqu|dont la|la fréquence|sécrétion|t[aâ]ches)[^()]*\)")
_ANALYSES = re.compile(r"^analyses?\b.{0,30}? pouvant montrer\s*:?\s*", re.IGNORECASE)
_LIEUX = re.compile(r"^(.+?) pouvant survenir (.+)$", re.DOTALL)        # « Saignement pouvant survenir au niveau du nez, … »
# phrase collée à la dernière puce : le PDF a perdu le retour à la ligne
_PHRASE_COLLEE = re.compile(r"\s(?=(?:Depuis la commercialisation|Dans (?:une étude|le programme|les essais|les études)|"
                            r"Les? fréquences? d|La fréquence d)\b)")
_CONSIGNE = re.compile(r"^(?:informez|prevenez|contactez|consultez|arretez)\b")
_SI_REACTION = re.compile(r"^Si vous avez une ([^,(]+) \((" + _MOTS_FREQUENCE + r")\)")
LONGUEUR_MAX_EMA = 100


def _frequence_exacte(mot: str) -> Frequence:
    return frequence_de(mot)[0] or "non précisée"


def frequence_de_phrase(texte: str) -> Frequence | None:
    """Fréquence écrite dans la phrase de l'effet : « vu très rarement (jusqu'à 1 personne sur 10 000) »."""
    if m := _UNE_PERSONNE_SUR.search(texte):
        sur = int(re.sub(r"\s", "", m.group(2)))
        return "très fréquent" if m.group(1) and sur == 10 else _PAR_NOMBRE.get(sur)
    if m := _PAR_ADVERBE.search(texte):
        return _frequence_exacte((m.group(1) or "") + {"rarement": "rare", "fréquemment": "fréquent"}[m.group(2)])
    return None


def libelles_ema(texte: str, enumeration: bool = False) -> list[str]:
    """Libellés d'une puce de notice EMA : « Éruption cutanée pouvant former des cloques (…) (érythème
    polymorphe) ; » -> « Éruption cutanée (érythème polymorphe) ». La virgule sépare deux effets, sauf devant
    un complément (« gonflement du visage, des lèvres ») ou une apposition (« bilirubine, un produit… »).
    `enumeration` : liste sans puces (« Fréquents : grippe, arthrose »), lue jusqu'au bout."""
    texte = _ANALYSES.sub("", _RENVOI.sub("", texte).strip())
    texte = re.split(r"(?<=[\wà-ÿ)])\.\s+(?=[A-ZÉÈÀ])", texte)[0].strip(" .;:,")
    texte = _PARENTHESE_EXPLICATIVE.sub("", texte)
    if "par exemple" not in texte:
        texte = texte.split(" : ")[0]          # « acidocétose diabétique : elle est rare… »
    if m := _LIEUX.match(texte):
        lieux = re.sub(r"\bsurvenir\b", "survenant", re.sub(r"\bprovenir\b", "provenant", m.group(2)))
        return [nettoyer(f"{m.group(1)} {lieu.strip()}") for lieu in _sans_parentheses_externes(lieux)
                if _COMPLEMENT.match(lieu.strip())]
    # le nom médical est souvent donné à la fin, entre parenthèses
    fin = re.search(r"\(([^()]{3,90})\)$", texte)
    effets: list[str] = []
    for i, partie in enumerate(_sans_parentheses_externes(texte)):
        partie = partie.strip()
        if i and re.match(r"(?:une?|la|le|les|ainsi)\s", partie):
            break
        court = _EXPLICATION.sub("", " " + partie).strip()
        if i and _COMPLEMENT.match(partie):
            effets[-1] += ", " + court
        elif court:
            effets.append(court)
        if court != partie and not enumeration:
            break
    if effets and fin and fin.group(1) not in texte[:len(texte) - len(fin.group(0))] \
            and not any(fin.group(0) in e for e in effets):
        effets[-1] += " " + fin.group(0)
    propres = []
    for effet in effets:
        effet = nettoyer(re.sub(r"\s(?:ou|et)$", "", effet))
        if len(effet) > LONGUEUR_MAX_EMA and fin:
            effet = nettoyer(fin.group(1))
        norm = normaliser(effet)
        if re.search(r"[^\W\d_]{3,}", effet) and len(effet) <= LONGUEUR_MAX_EMA and not _BRUIT.search(norm) \
                and not _CONSIGNE.match(norm) and not _DEBUT_DE_PHRASE.match(norm) and not _FIN_INCOMPLETE.search(norm):
            propres.append(effet)
    return propres


def _lignes_ema(texte: str) -> list[str]:
    """Lignes du PDF recollées quand la phrase continue (« … ou une\nodeur anormale »)."""
    lignes: list[str] = []
    for ligne in filter(None, (" ".join(li.split()) for li in texte.split("\n"))):
        if lignes and ligne[0].islower():
            lignes[-1] += " " + ligne
        else:
            lignes.append(ligne)
    return lignes


def effets_notice_ema(passages: list[Passage]) -> list[tuple[str, Frequence, str | None, Passage]]:
    """Lecture puce par puce d'une notice EMA : en-têtes de fréquence, sous-listes (« Saignements : - dans vos
    yeux ; - de votre nez »), fréquence écrite avec l'effet, et signes d'un effet (qui ne sont pas des effets)."""
    resultat: list[tuple[str, Frequence, str | None, Passage]] = []
    frequence: Frequence | None = None
    parent: str | None = None                  # « Saignements », en attente de ses compléments
    ignorer: str | None = None                 # puce des signes à sauter ; "?" : la prochaine
    groupe: tuple[str, list[str]] | None = None   # « • Signes de réactions cutanées sévères » : (puce, sous-puces)
    puce_precedente = ""
    deja_lu = ""                               # passage précédent : le découpage répète ses dernières phrases

    def ajouter(texte: str, f: Frequence | None, passage: Passage, enumeration: bool = False) -> None:
        texte = _PHRASE_COLLEE.split(texte)[0]
        resultat.extend((e, f or "non précisée", None, passage) for e in libelles_ema(texte, enumeration))

    def clore_groupe(passage: Passage) -> None:
        nonlocal groupe
        if groupe:
            entier = " ".join(groupe[1])
            if m := _FREQUENCE_DU_GROUPE.search(entier):
                for texte in groupe[1]:
                    ajouter(texte, _frequence_exacte(m.group(1)), passage)
            for mot, effets in _FREQUENCE_ET_EFFETS.findall(entier):
                for effet in re.split(r", y compris | et ", effets):
                    ajouter(effet, _frequence_exacte(mot), passage)
        groupe = None

    for passage in passages:
        for ligne in _lignes_ema(passage.texte):
            if re.match(r"Déclaration des effets", ligne):
                clore_groupe(passage)
                return resultat
            jetons = list(_JETON_EMA.finditer(ligne))
            avant = ligne[:jetons[0].start()].strip() if jetons else ligne
            if avant and avant not in deja_lu:   # phrase ou titre hors liste
                clore_groupe(passage)
                parent, frequence = None, None
                ignorer = "?" if _ANNONCE_SIGNES.search(avant) else None
                puce_precedente = ""
                titre = avant.rsplit(" : ", 1)[-1]
                if re.match(r"Signes? d", titre) and not titre.endswith((".", ":")):
                    groupe = ("", [])          # titre sans puce : toutes les puces qui suivent en font partie
                if m := _EFFET_ET_FREQUENCE.match(titre) or _SI_REACTION.match(titre):
                    ajouter(m.group(1), _frequence_exacte(m.group(2)), passage)
            for jeton, suivant in zip(jetons, [*jetons, None][1:], strict=True):
                texte = ligne[jeton.end():suivant.start() if suivant else len(ligne)].strip()
                complet, texte = texte, _PHRASE_COLLEE.split(texte)[0].strip()
                puce = jeton.group("puce")
                if not puce:
                    clore_groupe(passage)
                    frequence, parent, ignorer = _frequence_exacte(jeton.group("long") or jeton.group("court")), None, None
                    if reste := _DEFINITION_EMA.sub("", texte):
                        ajouter(reste, frequence, passage, enumeration=True)
                    continue
                if ignorer == "?":
                    ignorer = puce if puce != puce_precedente else None
                if groupe and puce != groupe[0]:
                    groupe[1].append(complet)
                    continue
                clore_groupe(passage)
                if puce == ignorer:
                    continue
                ignorer, puce_precedente = None, puce
                if re.match(r"signes? d", texte, re.IGNORECASE):
                    groupe = (puce, [])
                    continue
                if _ANNONCE_SIGNES.search(texte):
                    ignorer = "?"
                elif texte.endswith(":"):      # « Saignements, notamment : »
                    parent = re.sub(r",? notamment\b", "", texte.rstrip(": ")).strip()
                    parent = None if _ANALYSES.match(parent + " ") else parent
                    continue
                if _COMPLEMENT.match(texte):
                    if not parent:
                        continue               # complément dont on a perdu le début : on ne devine pas
                    texte = f"{parent} {texte}"
                m = _EFFET_ET_FREQUENCE.match(texte)
                if m:
                    ajouter(m.group(1), _frequence_exacte(m.group(2)), passage)
                else:
                    ajouter(texte, frequence_de_phrase(texte) or frequence, passage)
        deja_lu = " ".join(passage.texte.split())
    if passages:
        clore_groupe(passages[-1])
    return resultat


# ---------------------------------------------------------------- 4. Assemblage
def _passage_qui_contient(effet: str, passages: list[Passage]) -> Passage:
    cle = normaliser(effet)
    return next((p for p in passages if cle in normaliser(p.texte)), passages[0])


def html_ansm(passage: Passage, dossier: Path = RAW_ANSM) -> str | None:
    m = re.fullmatch(r"ANSM:(\d+):rcp", passage.meta.get("doc_id", ""))
    chemin = dossier / f"{m.group(1)}.html" if m else None
    return chemin.read_text(encoding="utf-8") if chemin and chemin.exists() else None


def extract_side_effects(payloads: list[dict], drug: str, source: Literal["ANSM", "EMA"] | None = None,
                         doc_type: Literal["rcp", "notice"] | None = None,
                         tri: Literal["gravite", "frequence"] = "gravite",
                         dossier_html: Path = RAW_ANSM, classifieur=None) -> ResultatEffets:
    """`classifieur` : modèle de gravité fine-tuné (classifier.predire.charger_classifieur) ; None = règles."""
    if not drug or not drug.strip():
        raise ErreurParametre("drug est vide.")
    passages, echec = passages_effets(payloads, drug.strip(), source, doc_type)
    if echec:
        return ResultatEffets(drug=drug, nb_effets=0, effets=[], sources=[], message=echec)

    trouves: list[tuple[str, Frequence, str | None, Passage]] = []
    methode = "aucune"
    html = html_ansm(passages[0], dossier_html)
    if html:
        trouves = [(e, f, c, _passage_qui_contient(e, passages)) for e, f, c in effets_html(html)]
        methode = "tableaux_html" if trouves else methode
    if len(trouves) < MIN_EFFETS_TABLEAUX:       # pas de tableau, ou un petit tableau dans une rubrique rédigée
        notice_ema = (passages[0].meta.get("source"), passages[0].meta.get("doc_type")) == ("EMA", "notice")
        du_texte = (effets_notice_ema(passages) if notice_ema else []) or effets_texte(passages)
        if len(du_texte) > len(trouves):
            trouves, methode = du_texte, "texte"

    uniques, vus = [], set()
    for effet, frequence, classe, passage in trouves:
        cle = (normaliser(effet), frequence)
        if cle not in vus:
            vus.add(cle)
            uniques.append((effet, frequence, classe, passage))
    gravites = graduer([{"effet": e, "classe_organe": c} for e, _, c, _ in uniques], classifieur)
    effets = []
    for (effet, frequence, classe, passage), (gravite, methode_gravite) in zip(uniques, gravites, strict=True):
        m = passage.meta
        effets.append(EffetIndesirable(
            effet=effet, frequence=frequence, classe_organe=classe, gravite=gravite, gravite_methode=methode_gravite,
            chunk_id=passage.chunk_id, reference=passage.reference(), url=m.get("url", ""), page=m.get("page")))
    cle_tri = (lambda e: (RANG_GRAVITE[e.gravite], RANG_FREQUENCE[e.frequence])) if tri == "gravite" else \
        (lambda e: (RANG_FREQUENCE[e.frequence], RANG_GRAVITE[e.gravite]))
    effets.sort(key=cle_tri)    # tri stable : l'ordre de la notice est gardé à égalité

    m = passages[0].meta
    cites = {e.chunk_id for e in effets} or {p.chunk_id for p in passages}
    return ResultatEffets(
        drug=drug, drug_name=m.get("drug_name"), source=m.get("source"), doc_type=m.get("doc_type"),
        revision_date=str(m["revision_date"]) if m.get("revision_date") else None, methode=methode,
        nb_effets=len(effets), effets=effets,
        sources=[SourceEffets(chunk_id=p.chunk_id, reference=p.reference(), url=p.meta.get("url", ""),
                              page=p.meta.get("page")) for p in passages if p.chunk_id in cites],
        message=None if effets else "La rubrique a été trouvée mais aucun effet n'a pu en être extrait.",
    )
