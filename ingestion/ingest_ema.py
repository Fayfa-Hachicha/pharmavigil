"""
Ingestion des « Product information » de l'EMA (PDF des EPAR : annexe I = RCP, annexe IIIB = notice).

Entrées : data/sources/ema/<produit>-epar-product-information_<fr|en>.pdf
          data/sources/ema/medicines-output-medicines-report_en.xlsx (URL EPAR, DCI, code ATC, date)
À lancer depuis la racine du dépôt :
    python -m ingestion.ingest_ema
Sortie :
  data/processed/chunks_ema.jsonl      un passage par rubrique numérotée, au format ingestion.schema.Chunk

Structure d'un PDF : ANNEXE I (un ou plusieurs RCP, un par présentation, chacun recommençant à « 1. »),
ANNEXE II (conditions de l'AMM, ignorée), ANNEXE III = A. ÉTIQUETAGE (ignoré) puis B. NOTICE (une ou
plusieurs notices, chacune commençant par « Notice : Information du patient »).
Un titre de rubrique est une ligne en gras : soit le numéro seul (« 4.8 ») suivi de l'intitulé en gras
sur la ou les lignes suivantes, soit « 1. Qu'est-ce que … » sur une seule ligne. Le sommaire en tête de
notice n'est pas en gras, il n'est donc pas pris pour des titres.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import pymupdf

from ingestion.dci_cibles import DCI_CIBLES
from ingestion.ingest_ansm import extraire_atc
from ingestion.schema import Chunk, assembler, ecrire_jsonl

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SRC = DATA / "sources" / "ema"
PROCESSED = DATA / "processed"
RAPPORT_EMA = SRC / "medicines-output-medicines-report_en.xlsx"
# Les PDF ne contiennent pas de date de révision (gabarit « {MM/AAAA} ») : on prend la date de dernière
# mise à jour de la page EPAR du produit dans le rapport EMA (format jj/mm/aaaa).
COLONNE_DATE = "Last updated date"
EPAR_URL = "https://www.ema.europa.eu/en/medicines/human/EPAR/{slug}"
NOM_PDF = re.compile(r"^(?P<slug>[a-z0-9-]+)-epar-product-information_(?P<lang>fr|en)\.pdf$")

NUM_SEUL = re.compile(r"^(\d{1,2}(?:\.\d{1,2})?)\.?$")             # « 4.8 », « 1. »
NUM_TITRE = re.compile(r"^(\d{1,2}(?:\.\d{1,2})?)\.?\s+(\S.*)$")     # « 1. Qu'est-ce que … »
PUCES = {"-", "–", "•", "o", "▪", "·"}
PREAMBULE = "Préambule"

# Intitulés imposés par le gabarit QRD de l'EMA (FR | EN), comparés sans accents ni majuscules.
# Ils évitent de prendre pour des titres les cellules en gras des tableaux (« 1 » + « mg »).
INTITULES = {
    "rcp": {
        "1": r"denomination|name of the medicinal", "2": r"composition", "3": r"forme pharm|pharmaceutical form",
        "4": r"donnees cliniques|clinical particulars", "4.1": r"indications", "4.2": r"posologie|posology",
        "4.3": r"contre-?indications|contraindications", "4.4": r"mises? en garde|special warnings",
        "4.5": r"interactions", "4.6": r"fertilite|grossesse|fertility|pregnancy",
        "4.7": r"aptitude a conduire|ability to drive", "4.8": r"effets indesirables|undesirable effects",
        "4.9": r"surdosage|overdose", "5": r"proprietes pharmacologiques|pharmacological properties",
        "5.1": r"pharmacodynamique|pharmacodynamic", "5.2": r"pharmacocinetique|pharmacokinetic",
        # gabarit récent : « Données de sécurité non-clinique » / « Non-clinical safety data »
        "5.3": r"preclinique|non-clinique|preclinical|non-clinical",
        "6": r"donnees pharmaceutiques|pharmaceutical particulars",
        "6.1": r"excipients", "6.2": r"incompatibilit", "6.3": r"duree de conservation|shelf life",
        "6.4": r"precautions particulieres de conservation|precautions for storage",
        "6.5": r"nature et contenu|nature and contents", "6.6": r"elimination|disposal",
        "7": r"titulaire|marketing authorisation holder", "8": r"numero|marketing authorisation number",
        "9": r"premiere autorisation|first authorisation", "10": r"mise a jour du texte|revision of the text",
        "11": r"dosimetrie|dosimetry", "12": r"radiopharmaceutique|radiopharmaceutical",
    },
    "notice": {
        # « ’ » disparaît à la normalisation : « Qu’est-ce qu’Eliquis » -> « quest-ce queliquis »
        "1": r"^qu.?est-ce qu|^what .* is and", "2": r"informations a connaitre|need to know",
        "3": r"^comment (?!conserver)|^how to (?!store)", "4": r"effets indesirables|side effects",
        "5": r"^comment conserver|^how to store", "6": r"contenu de l.?emballage|contents of the pack",
    },
}


def _cle(texte: str) -> str:
    """Majuscules sans accents ni espaces superflus, pour reconnaître les repères d'annexe."""
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().upper()


REPERES = {
    "ANNEXE I": "rcp", "ANNEX I": "rcp",
    "ANNEXE II": None, "ANNEX II": None,
    "ANNEXE III": None, "ANNEX III": None,
    "B. NOTICE": "notice", "B. PACKAGE LEAFLET": "notice",
}
DEBUT_NOTICE = re.compile(r"^(NOTICE|PACKAGE LEAFLET)\s*:\s*INFORMATION")
SURVEILLANCE = re.compile(r"^(CE MEDICAMENT FAIT L.OBJET D.UNE SURVEILLANCE|THIS MEDICINAL PRODUCT IS SUBJECT)")
TITRES_ANNEXE = {"RESUME DES CARACTERISTIQUES DU PRODUIT", "SUMMARY OF PRODUCT CHARACTERISTICS"}
SOMMAIRE_NOTICE = re.compile(r"^(QUE CONTIENT CETTE NOTICE|WHAT IS IN THIS LEAFLET)")


@dataclass
class Ligne:
    page: int        # numéro de page (1 = première page du PDF)
    texte: str
    gras: bool
    x: float         # abscisse du début de la ligne
    bloc: tuple      # (page, n° de bloc) : un bloc PyMuPDF ≈ un paragraphe
    souligne: bool = False  # intertitre souligné (convention du gabarit QRD)


@dataclass
class Section:
    titre: str
    num: str | None
    page: int
    lignes: list[Ligne] = field(default_factory=list)


@dataclass
class Document:
    doc_type: str
    sections: list[Section] = field(default_factory=list)


def traits_horizontaux(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """Traits fins horizontaux dessinés sur la page (soulignements, mais aussi bordures de tableau)."""
    traits = []
    for dessin in page.get_drawings():
        for item in dessin["items"]:
            if item[0] == "re":
                r = pymupdf.Rect(item[1])
            elif item[0] == "l":
                r = pymupdf.Rect(item[1], item[2]).normalize()
            else:
                continue
            if r.height <= 1.5 and r.width >= 5:
                traits.append(r)
    return traits


def est_souligne(bbox, traits: list[pymupdf.Rect]) -> bool:
    """Un trait juste sous la ligne et de la même largeur que le texte (une bordure de tableau, qui
    couvre toute la cellule, est en général bien plus large que le texte qu'elle contient)."""
    x0, _, x1, y1 = bbox
    return any(y1 - 3.5 <= t.y0 <= y1 + 1.5 and abs(t.x0 - x0) <= 3 and abs(t.x1 - x1) <= 6
               for t in traits)


def lire_lignes(pdf: pymupdf.Document) -> list[Ligne]:
    """Lignes de texte du PDF dans l'ordre de lecture, sans les numéros de page."""
    lignes = []
    for pno, page in enumerate(pdf):
        traits = traits_horizontaux(page)
        for b, bloc in enumerate(page.get_text("dict")["blocks"]):
            for ligne in bloc.get("lines", []):
                spans = [s for s in ligne["spans"] if s["text"].strip()]
                if not spans:
                    continue
                texte, fin_prec = "", None
                for s in ligne["spans"]:
                    # espace manquant entre deux morceaux séparés visuellement (« Forxiga » + « 10 mg »)
                    if fin_prec is not None and s["bbox"][0] - fin_prec > 1.0 and texte and not texte[-1].isspace() \
                            and not s["text"][:1].isspace():
                        texte += " "
                    texte += s["text"]
                    fin_prec = s["bbox"][2]
                texte = re.sub(r"\s+", " ", texte.replace("\xa0", " ")).strip()
                if texte == str(pno + 1):  # numéro de page
                    continue
                gras = all("Bold" in s["font"] or s["flags"] & 16 for s in spans)
                bbox = (spans[0]["bbox"][0], ligne["bbox"][1], spans[-1]["bbox"][2], ligne["bbox"][3])
                lignes.append(Ligne(pno + 1, texte, gras, spans[0]["bbox"][0], (pno, b),
                                    est_souligne(bbox, traits)))
    return lignes


def _ordre(num: str) -> tuple[int, int]:
    major, _, minor = num.partition(".")
    return int(major), int(minor or 0)


def titre_en(lignes: list[Ligne], i: int, doc_type: str) -> tuple[str, str, int] | None:
    """Si la ligne i ouvre une rubrique numérotée : (numéro, intitulé, nb de lignes consommées)."""
    ligne = lignes[i]
    if not ligne.gras:
        return None
    m = NUM_SEUL.match(ligne.texte)
    if m:
        morceaux, j, x_titre = [], i + 1, None
        while j < len(lignes) and len(morceaux) < 3:
            suivante = lignes[j]
            if not suivante.gras or NUM_SEUL.match(suivante.texte) or suivante.page != ligne.page:
                break
            if x_titre is not None and abs(suivante.x - x_titre) > 3:  # retour à la marge = autre paragraphe
                break
            x_titre = suivante.x if x_titre is None else x_titre
            morceaux.append(suivante.texte)
            j += 1
        if not morceaux:
            return None
        num, titre, n = m.group(1), " ".join(morceaux), j - i
    else:
        m = NUM_TITRE.match(ligne.texte)
        if not m:
            return None
        num, titre, n = m.group(1), m.group(2), 1
    motif = INTITULES[doc_type].get(num)
    if motif is None or not re.search(motif, _cle(titre).lower()):
        return None
    return num, titre.rstrip(" :"), n


def decouper(lignes: list[Ligne]) -> list[Document]:
    """Parcourt le PDF et renvoie ses documents (RCP et notices), découpés en rubriques."""
    documents: list[Document] = []
    zone, doc, dernier = None, None, None
    i = 0
    while i < len(lignes):
        ligne = lignes[i]
        cle = _cle(ligne.texte)
        if cle in REPERES:
            zone, doc, dernier = REPERES[cle], None, None
            i += 1
            continue
        if zone is None:
            i += 1
            continue
        if zone == "notice" and DEBUT_NOTICE.match(cle):
            doc, dernier = Document("notice", [Section(PREAMBULE, None, ligne.page)]), None
            documents.append(doc)
        titre = titre_en(lignes, i, zone)
        if titre:
            num, intitule, n = titre
            if zone == "rcp" and num == "1" and (dernier is None or _ordre(dernier) >= (2, 0)):
                nouveau = Document("rcp", [Section(PREAMBULE, None, ligne.page)])
                if doc is not None:
                    # le début de page avant « 1. » (triangle noir…) appartient au nouveau RCP
                    fin = doc.sections[-1].lignes
                    while fin and fin[-1].page == ligne.page:
                        nouveau.sections[0].lignes.insert(0, fin.pop())
                doc, dernier = nouveau, None
                documents.append(doc)
            # numéros croissants (l'intitulé est déjà vérifié par INTITULES) : une rubrique manquée
            # dans le PDF ne bloque pas les suivantes
            attendu = (dernier is None and (zone == "rcp" or num == "1")) or (
                dernier is not None and _ordre(num) > _ordre(dernier))
            if doc is not None and attendu:
                doc.sections.append(Section(f"{num}. {intitule}", num, ligne.page))
                dernier = num
                i += n
                continue
        if doc is not None:
            doc.sections[-1].lignes.append(ligne)
        i += 1
    return documents


# Une ligne d'environ 75 caractères ou plus remplit la colonne : la ligne suivante en est la suite.
LIGNE_PLEINE = 75


def _emphase(ligne: Ligne) -> bool:
    return ligne.gras or ligne.souligne


def texte_de(lignes: list[Ligne]) -> str:
    """Un paragraphe par bloc PDF ; les lignes d'un même bloc sont recollées.

    PyMuPDF met parfois un intertitre (« Résumé du profil de sécurité », en gras ou souligné selon les
    PDF) dans le même bloc que le paragraphe qui suit : on passe à la ligne à chaque changement
    d'emphase dans un bloc, ce qui isole l'intertitre (sur une ou plusieurs lignes) sans couper les phrases.
    """
    morceaux = []
    for k, ligne in enumerate(lignes):
        if k:
            precedente = lignes[k - 1]
            if precedente.texte.strip() in PUCES:
                separateur = " "            # « - » + texte de la puce
            elif ligne.bloc != precedente.bloc or _emphase(ligne) != _emphase(precedente):
                separateur = "\n"
            elif _emphase(ligne) and len(precedente.texte) < LIGNE_PLEINE and not ligne.texte[:1].islower():
                separateur = "\n"            # deux intertitres courts qui se suivent (pas une suite de phrase)
            else:
                separateur = " "
            morceaux.append(separateur)
        morceaux.append(ligne.texte)
    texte = "".join(morceaux)
    return "\n".join(re.sub(r"\s+", " ", ln).strip() for ln in texte.split("\n") if ln.strip())


def _lignes_utiles(s: Section) -> list[Ligne]:
    """Lignes de la section sans les titres d'annexe ; le préambule s'arrête au sommaire de la notice
    (« Que contient cette notice : 1. … 6. ») qui ne fait que lister les rubriques."""
    lignes = []
    for ln in s.lignes:
        if s.titre == PREAMBULE and SOMMAIRE_NOTICE.match(_cle(ln.texte)):
            break
        if _cle(ln.texte) not in TITRES_ANNEXE:
            lignes.append(ln)
    return lignes


def sections_utiles(doc: Document) -> list[tuple[Section, str]]:
    """Sections avec leur texte, sans les titres d'annexe ni les sections vides."""
    resultat = []
    for s in doc.sections:
        texte = texte_de(_lignes_utiles(s))
        if texte:
            resultat.append((s, texte))
    return resultat


def carte_des_pages(s: Section, texte: str) -> list[tuple[int, int]]:
    """[(position dans texte, page)] à chaque changement de page ; la première entrée est en position 0.

    Chaque ligne du PDF se retrouve telle quelle dans le texte (espaces déjà normalisés), on la
    recherche donc dans l'ordre à partir de la position de la ligne précédente.
    """
    carte, curseur = [], 0
    for ln in _lignes_utiles(s):
        i = texte.find(ln.texte, curseur)
        if i < 0:
            continue
        if not carte:
            carte.append((0, ln.page))
        elif ln.page != carte[-1][1]:
            carte.append((i, ln.page))
        curseur = i + len(ln.texte)
    return carte


def nom_du_medicament(doc: Document, produit: str) -> str:
    """Dénomination(s) : rubrique 1 du RCP, ou lignes de titre de la notice contenant le nom du produit."""
    if doc.doc_type == "rcp":
        rubrique1 = next((s for s in doc.sections if s.num == "1"), None)
        lignes = [ln.texte for ln in rubrique1.lignes] if rubrique1 else []
    else:
        lignes = [ln.texte for ln in doc.sections[0].lignes[:8]]
    noms = [ln for ln in lignes if ln.lower().startswith(produit.lower()) and len(ln) < 120]
    return " / ".join(dict.fromkeys(noms)) or produit


def charger_rapport() -> pd.DataFrame:
    rapport = pd.read_excel(RAPPORT_EMA, header=8)
    rapport = rapport[rapport["Category"] == "Human"]
    return rapport.assign(cle=rapport["Name of medicine"].str.lower().str.strip())


def dci_cible(inn: str) -> str:
    """DCI anglaise de l'EMA (« dabigatran etexilate ») -> clé française de DCI_CIBLES (« DABIGATRAN »)."""
    for cle_fr, en in DCI_CIBLES.items():
        if re.search(rf"\b{re.escape(en)}\b", inn, re.IGNORECASE):
            return cle_fr
    return _cle(inn)


def traiter_pdf(chemin: Path, rapport: pd.DataFrame) -> tuple[list[Chunk], dict]:
    m = NOM_PDF.match(chemin.name)
    slug, lang = m.group("slug"), m.group("lang")
    infos = rapport[rapport["cle"] == slug.replace("-", " ")]
    produit = infos["Name of medicine"].iloc[0] if len(infos) else slug.capitalize()
    inn = infos["International non-proprietary name (INN) / common name"].iloc[0] if len(infos) else slug
    url = infos["Medicine URL"].iloc[0] if len(infos) else EPAR_URL.format(slug=slug)
    date = infos[COLONNE_DATE].iloc[0] if len(infos) and COLONNE_DATE in infos else None
    date = date if isinstance(date, str) and re.fullmatch(r"\d{2}/\d{2}/\d{4}", date.strip()) else None

    with pymupdf.open(chemin) as pdf:
        documents = decouper(lire_lignes(pdf))

    rcps = [d for d in documents if d.doc_type == "rcp"]
    atc = next((a for d in rcps if (a := extraire_atc([(s.titre, t) for s, t in sections_utiles(d)]))), None)
    if not atc and len(infos) and isinstance(infos["ATC code (human)"].iloc[0], str):
        atc = infos["ATC code (human)"].iloc[0].strip()

    chunks, compteur = [], {"rcp": 0, "notice": 0}
    for doc in documents:
        compteur[doc.doc_type] += 1
        doc_id = f"EMA:{slug}:{lang}:{doc.doc_type}:{compteur[doc.doc_type]}"
        sections = sections_utiles(doc)
        _, positions = assembler([(s.titre, t) for s, t in sections])
        nom = nom_du_medicament(doc, produit)
        for (s, texte), (debut, fin) in zip(sections, positions, strict=True):
            chunks.append(Chunk.creer(
                drug_name=nom, dci=dci_cible(inn), atc_code=atc, source="EMA", doc_type=doc.doc_type,
                section=s.titre, lang=lang, revision_date=date and date.strip(), url=url, page=s.page,
                char_start=debut, char_end=fin, text=texte, doc_id=doc_id, position=0,
                section_num=s.num or ("0" if s.titre == PREAMBULE else None),
                page_map=carte_des_pages(s, texte),
            ))
    pages = sorted({ln.page for d in documents for s in d.sections for ln in s.lignes})
    stats = {"produit": produit, "lang": lang, "documents": compteur, "pages": pages, "atc": atc, "date": date,
             "avant_fusion": chunks}
    return fusionner_variantes(chunks, produit), stats


def _cle_texte(texte: str) -> str:
    return re.sub(r"\s+", " ", texte).strip()


def fusionner_variantes(chunks: list[Chunk], produit: str) -> list[Chunk]:
    """Un seul passage quand une rubrique a exactement le même texte dans plusieurs présentations.

    Pour chaque (doc_type, rubrique), les passages sont regroupés par texte (espaces normalisés). Un texte
    présent dans au moins deux présentations donne un seul passage : drug_name = nom du produit sans
    dosage, variants = présentations concernées ; il garde doc_id, page et positions de la première
    présentation qui le contient. Un texte propre à une présentation est gardé tel quel.
    """
    groupes: dict[tuple, list[Chunk]] = {}
    for c in chunks:
        groupes.setdefault((c.doc_type, c.section_num or c.section, _cle_texte(c.text)), []).append(c)
    resultat = []
    for c in chunks:
        groupe = groupes[(c.doc_type, c.section_num or c.section, _cle_texte(c.text))]
        if len({g.doc_id for g in groupe}) < 2:
            resultat.append(c)
        elif c is groupe[0]:
            presentations = list(dict.fromkeys(n for g in groupe for n in g.drug_name.split(" / ")))
            champs = c.model_dump(exclude={"chunk_id"}) | {"drug_name": produit, "variants": presentations}
            resultat.append(Chunk.creer(**champs))
    return resultat


RUBRIQUES_RCP_PRINCIPALES = ["4.2", "4.3", "4.5", "4.8"]


def _compte(chunks: list[Chunk], doc_type: str) -> int:
    return sum(c.doc_type == doc_type for c in chunks)


def main() -> None:
    PROCESSED.mkdir(parents=True, exist_ok=True)
    rapport = charger_rapport()
    pdfs = sorted(p for p in SRC.glob("*.pdf") if NOM_PDF.match(p.name))
    tous, manques, n_avant = [], [], 0
    print(f"{'produit':10} {'lang':4} {'RCP':>3} {'not.':>4} {'pass. rcp':>12} {'pass. not.':>12} "
          f"{'pages':>9} {'rubr. rcp':>9} {'ATC':8} {'màj EPAR':10}")
    for pdf in pdfs:
        chunks, st = traiter_pdf(pdf, rapport)
        tous += chunks
        avant = st["avant_fusion"]
        n_avant += len(avant)
        rcp = [c for c in avant if c.doc_type == "rcp"]
        pages = f"{st['pages'][0]}-{st['pages'][-1]}" if st["pages"] else "-"
        p_rcp = f"{_compte(avant, 'rcp')} -> {_compte(chunks, 'rcp')}"
        p_not = f"{_compte(avant, 'notice')} -> {_compte(chunks, 'notice')}"
        print(f"{st['produit']:10} {st['lang']:4} {st['documents']['rcp']:>3} {st['documents']['notice']:>4} "
              f"{p_rcp:>12} {p_not:>12} {pages:>9} {len({c.section_num for c in rcp}):>9} "
              f"{st['atc']:8} {st['date'] or '-':10}")
        # contrôle avant fusion : chaque présentation doit avoir ses rubriques principales
        for doc_id in sorted({c.doc_id for c in rcp}):
            nums = {c.section_num for c in rcp if c.doc_id == doc_id}
            absentes = [r for r in RUBRIQUES_RCP_PRINCIPALES if r not in nums]
            if absentes:
                manques.append((doc_id, absentes))

    sortie = PROCESSED / "chunks_ema.jsonl"
    n = ecrire_jsonl(tous, sortie)
    print(f"\n{n} passages écrits dans {sortie.relative_to(ROOT).as_posix()} (tous validés par le schéma "
          f"Chunk) ; {n_avant} avant fusion des présentations, dont {sum(c.variants is not None for c in tous)} "
          f"passages fusionnés")
    print("rubriques principales du RCP manquantes :", manques or "aucune")
    if not (SRC / "aerius-epar-product-information_fr.pdf").exists():
        print("PDF Aerius (desloratadine) absent : "
              "https://www.ema.europa.eu/fr/documents/product-information/aerius-epar-product-information_fr.pdf")


if __name__ == "__main__":
    main()
