"""
Ingestion des notices et RCP de la Base de données publique des médicaments (ANSM).

Entrées : data/sources/ansm/CIS_bdpm.txt et CIS_COMPO_bdpm.txt. À lancer depuis la racine du dépôt :
    python -m ingestion.ingest_ansm
Sorties :
  data/raw/ansm_html/<CIS>.html        page brute (cache, on ne retélécharge pas)
  data/processed/chunks_ansm.jsonl     un passage par section (RCP 4.2, 4.3... / notice 1. à 6.),
                                       au format du schéma ingestion.schema.Chunk
  data/processed/ansm_sans_rcp.csv     spécialités sans RCP/notice sur la BDPM (autorisation EMA, import parallèle)
"""
import re
import time
import unicodedata
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

from ingestion.dci_cibles import cibles_de
from ingestion.schema import Chunk, assembler, ecrire_jsonl

# Chemins construits à partir de la racine du projet (indépendants du dossier courant)
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SRC = DATA / "sources" / "ansm"
RAW = DATA / "raw" / "ansm_html"
PROCESSED = DATA / "processed"

BASE = "https://base-donnees-publique.medicaments.gouv.fr/medicament/{cis}/extrait"
HEADERS = {"User-Agent": "Mozilla/5.0 (projet etudiant AI Engineering)"}


# ---------------------------------------------------------------- 1. Choisir les médicaments
def sans_accents(x: str) -> str:
    """PARACÉTAMOL -> PARACETAMOL, pour que la recherche par DCI marche."""
    return unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode().strip().upper()


def selectionner() -> pd.DataFrame:
    """Spécialités commercialisées contenant une molécule cible, une seule par (molécules, forme)."""
    spec = pd.read_csv(SRC / "CIS_bdpm.txt", sep="\t", header=None, encoding="latin-1", dtype=str)
    spec = spec.rename(columns={0: "cis", 1: "nom", 2: "forme", 3: "voie", 6: "commercialisation",
                                10: "titulaire"})
    compo = pd.read_csv(SRC / "CIS_COMPO_bdpm.txt", sep="\t", header=None, encoding="latin-1", dtype=str)
    compo = compo.rename(columns={0: "cis", 3: "substance", 6: "nature"})
    compo = compo[compo["nature"] == "SA"]  # substances actives uniquement

    dci = (compo.groupby("cis")["substance"]
           .apply(lambda s: " / ".join(sorted({sans_accents(x) for x in s})))
           .rename("dci").reset_index())
    spec = spec.merge(dci, on="cis", how="left")
    spec = spec[spec["commercialisation"].str.contains("Commercialis", na=False)]

    # molécules cibles trouvées par mot entier (« ETHYLMORPHINE » ne compte pas pour « MORPHINE »)
    sel = spec.assign(cible=spec["dci"].fillna("").apply(lambda d: " + ".join(cibles_de(d))))
    sel = sel[sel["cible"] != ""]
    # une seule spécialité par (molécules cibles, forme) pour éviter des dizaines de génériques identiques
    # (les sels s'écrivent de plusieurs façons : "BESILATE D'AMLODIPINE" / "AMLODIPINE (BESILATE D')",
    #  donc on regroupe sur les molécules cibles trouvées, pas sur le texte brut de la DCI)
    return sel.drop_duplicates(subset=["cible", "forme"]).reset_index(drop=True)


# ---------------------------------------------------------------- 2. Télécharger (avec cache)
def get_page(cis: str) -> str | None:
    f = RAW / f"{cis}.html"
    if f.exists():
        return f.read_text(encoding="utf-8")
    r = requests.get(BASE.format(cis=cis), headers=HEADERS, timeout=30)
    time.sleep(1)  # politesse envers le site
    if not r.ok:
        print("échec", cis, r.status_code)
        return None
    f.write_text(r.text, encoding="utf-8")
    return r.text

# ---------------------------------------------------------------- 3. Découper par section
# Structure réelle d'une page /extrait (vérifiée sur les 309 pages en cache) :
#   <button id="tab-rcp">            = le BOUTON de l'onglet (il ne contient que son libellé)
#   <div id="tabpanel-rcp-panel">    = le CONTENU de l'onglet (idem tab-notice / tabpanel-notice-panel)
#       <nav class="fr-sidemenu"> ... <a class="fr-sidemenu__link" href="#4.3._Contre-indications">
#       <div id="contenu">
#           <p class="DateNotif">ANSM - Mis à jour le : 10/08/2026</p>
#           <p class="AmmAnnexeTitre2"><a name="..."><span id="4.3._Contre-indications">4.3. Contre-indications</span></a></p>
#           <p class="AmmCorpsTexte">...</p>
# Médicaments autorisés par la Commission européenne : un seul onglet "tab-rcp-et-notice" qui ne
# contient qu'un lien vers le PDF de l'EMA. Importations parallèles : seulement l'onglet "Fiche info".
RCP_TITRE = re.compile(r"^(\d{1,2}(?:\.\d{1,2})?)\.\s+[A-ZÀ-Ü]")           # "4.3. Contre-indications"
NOTICE_TITRE = re.compile(r"^(\d)\.\s+[A-ZÀ-Ü'’\- ]{8,}")                    # "1. QU’EST-CE QUE...", "4. QUELS SONT..."
NOTICE_AUTRES = {"Dénomination du médicament", "Encadré", "Que contient cette notice ?"}
DATE = re.compile(r"Mis à jour le\s*:?\s*(\d{2}/\d{2}/\d{4})")
NUM = re.compile(r"^(\d{1,2}(?:\.\d{1,2})?)\.?\s")
PREAMBULE = "Préambule"
SOMMAIRE = "Que contient cette notice ?"  # simple liste des rubriques 1 à 6 : pas de contenu propre


def normaliser_entete(sections: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Retire le sommaire de la notice et réunit les rubriques non numérotées du début du document
    (avertissement « ATTENTION », « Dénomination du médicament », « Encadré ») en une seule rubrique
    « Préambule » (section_num « 0 »). Leurs titres restent dans le texte, qui garde ainsi la même forme
    que dans le document assemblé.
    """
    sections = [(t, x) for t, x in sections if t != SOMMAIRE]
    tete = []
    while sections and not NUM.match(sections[0][0]):
        tete.append(sections.pop(0))
    if not tete:
        return sections
    morceaux = [x if t == PREAMBULE else f"{t}\n{x}" for t, x in tete[:1]]
    morceaux += [f"{t}\n{x}" for t, x in tete[1:]]
    return [(PREAMBULE, "\n\n".join(morceaux)), *sections]


# éléments d'interface à ignorer dans le texte (infobulles, flèches "haut de page", bouton imprimer)
BRUIT = ".fr-tooltip, .lien-retour-hautdepage, .print-div, .sr-only, script, style, head, title"
BLOCS = {"p", "li", "div", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "table"}


def norm(x: str) -> str:
    """Clé de comparaison tolérante : sans accents, sans ponctuation ni espaces, en minuscules."""
    x = unicodedata.normalize("NFKD", x).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", x.lower())


def propre(x: str) -> str:
    return re.sub(r"\s+", " ", x.replace("\xa0", " ")).strip()


def est_bloc_titre(p) -> bool:
    return p is not None and any("Titre" in c for c in p.get("class", []))


def texte_titre(bloc) -> str:
    """Texte d'un titre sans l'infobulle "Redirection vers le haut de page"."""
    morceaux = [s for s in bloc.find_all(string=True)
                if not any(p.get("class") and ({"fr-tooltip", "lien-retour-hautdepage"} & set(p["class"]))
                           for p in s.parents)]
    return propre(" ".join(morceaux))


def reperer_titres(panel, contenu, doc_type: str) -> tuple[list, int]:
    """Éléments titres (le <p> qui contient le titre), dans l'ordre du document.

    1. Titres désignés par les liens du sommaire (href="#id"), retrouvés par id puis par texte.
    2. Complétés par les paragraphes de classe "Titre" que la regex reconnaît : le sommaire est
       parfois incomplet (ex. CIS 61681702 : 4.1 et 4.5 à 4.9 n'ont ni id ni lien).
    Pour la notice, seules les rubriques reconnues par la regex comptent (1. à 6., Dénomination, Encadré,
    Que contient cette notice ?) : les sous-titres ("Ce que contient X", "Autres médicaments et X")
    restent dans leur rubrique, même quand le sommaire les liste (ex. CIS 68217804).
    Renvoie aussi le nombre de liens du sommaire retrouvés, pour décider s'il faut la regex de secours.
    """
    paragraphes_titres = [p for p in contenu.find_all("p") if est_bloc_titre(p)]

    def accepte(p) -> bool:
        return doc_type == "rcp" or EST_TITRE["notice"](texte_titre(p))

    trouves, nb_liens_ok = [], 0
    for a in panel.select("a.fr-sidemenu__link"):
        cible = a.get("href", "")[1:]
        if not cible:
            continue
        bloc = None
        # 1a) par l'id. Attention, un même id peut apparaître deux fois : sur le vrai titre ET sur un
        #     renvoi dans le texte ("voir rubrique 4. QUELS SONT..."). On garde celui qui est un vrai titre.
        for el in contenu.find_all(id=cible):
            p = el.find_parent("p") or el
            if est_bloc_titre(p) or norm(texte_titre(p)) == norm(el.get_text()):
                bloc = p
                break
        # 1b) sinon par le texte du lien (id absent, ou href légèrement différent de l'id : "__", "‑", etc.)
        if bloc is None:
            cle = norm(a.get_text())
            bloc = next((p for p in paragraphes_titres if cle and norm(texte_titre(p)) == cle), None)
        if bloc is not None:
            nb_liens_ok += 1
            if accepte(bloc) and bloc not in trouves:
                trouves.append(bloc)
    # 2) titres présents dans le texte mais absents du sommaire (+ en-têtes de notice parfois
    #    balisés comme du texte normal : <p class="AmmCorpsTexte">Encadré</p>)
    if doc_type == "notice":
        paragraphes_titres += [p for p in contenu.find_all("p") if texte_titre(p) in NOTICE_AUTRES]
    for p in paragraphes_titres:
        if p not in trouves and EST_TITRE[doc_type](texte_titre(p)) and accepte(p):
            trouves.append(p)
    ordre = {id(el): i for i, el in enumerate(contenu.find_all(True))}
    return sorted(trouves, key=lambda p: ordre[id(p)]), nb_liens_ok


def decouper_par_sommaire(panel, doc_type: str) -> list[tuple[str, str]] | None:
    """Rattache chaque morceau de texte au dernier titre rencontré dans l'ordre du document."""
    contenu = panel.find(id="contenu") or panel
    titres, nb_liens_ok = reperer_titres(panel, contenu, doc_type)
    liens = [a for a in panel.select("a.fr-sidemenu__link") if a.get("href", "#") != "#"]
    if not liens or nb_liens_ok < len(liens) / 2:
        return None  # sommaire absent ou inexploitable -> on passe à la regex
    ids_titres = {id(t) for t in titres}
    ids_bruit = {id(t) for t in contenu.select(BRUIT)}

    sections, titre, buf, bloc_prec = [], "Préambule", [], None
    for s in contenu.find_all(string=True):
        if type(s).__name__ != "NavigableString":  # commentaires, doctype...
            continue
        parents = list(s.parents)
        if any(id(p) in ids_bruit for p in parents):
            continue
        dans_titre = next((p for p in parents if id(p) in ids_titres), None)
        if dans_titre is not None:
            nouveau = texte_titre(dans_titre)
            if nouveau != titre:
                sections.append((titre, buf))
                titre, buf, bloc_prec = nouveau, [], None
            continue
        bloc = next((p for p in parents if p.name in BLOCS), None)
        if buf and bloc is not bloc_prec:
            buf.append("\n")  # un paragraphe / une cellule = une ligne
        buf.append(str(s))
        bloc_prec = bloc
    sections.append((titre, buf))

    resultat = []
    for t, morceaux in sections:
        texte = "\n".join(propre(l) for l in "".join(morceaux).split("\n"))
        texte = re.sub(r"\n{2,}", "\n", texte).strip()
        if t == "Préambule":
            texte = DATE.sub("", texte).replace("ANSM -", "").strip()
        if texte:  # les titres "parents" sans texte propre (ex. "4. DONNEES CLINIQUES") sont ignorés
            resultat.append((t, texte))
    return resultat


def decouper_par_regex(panel, est_titre) -> list[tuple[str, str]]:
    """Méthode de secours : repérer les titres ligne par ligne avec une expression régulière."""
    for el in panel.select("nav, .fr-sidemenu, " + BRUIT):
        el.decompose()
    sections, titre, buf = [], "Préambule", []
    for ligne in (propre(l) for l in panel.get_text("\n").split("\n")):
        if not ligne or DATE.search(ligne):
            continue
        if len(ligne) < 200 and est_titre(ligne):
            if buf:
                sections.append((titre, "\n".join(buf)))
            titre, buf = ligne, []
        else:
            buf.append(ligne)
    if buf:
        sections.append((titre, "\n".join(buf)))
    return sections


def pourquoi_pas_de_rcp(soup) -> tuple[str, str | None]:
    """Explique l'absence d'onglets RCP/notice et renvoie un lien utile."""
    combine = soup.find(id="tabpanel-rcp-et-notice-panel")
    if combine is not None:
        a = combine.find("a", href=re.compile(r"ema\.europa\.eu"))
        return "autorisation européenne (RCP et notice sur le site de l'EMA)", a["href"] if a else None
    fiche = soup.find(id="tabpanel-fiche-info-panel")
    if fiche is not None and "importation parall" in fiche.get_text().lower():
        a = fiche.find("a", href=re.compile(r"^/medicament/\d+/extrait"))
        ref = re.search(r"\d{8}", a["href"]).group() if a else None
        return "importation parallèle (voir la spécialité de référence)", ref and BASE.format(cis=ref)
    return "RCP et notice absents de la page", None


EST_TITRE = {
    "rcp": lambda l: bool(RCP_TITRE.match(l)),
    "notice": lambda l: bool(NOTICE_TITRE.match(l)) or l in NOTICE_AUTRES,
}


# ---------------------------------------------------------------- 4. Code ATC
# Le RCP l'indique en 5.1 (« Classe pharmacothérapeutique : …, code ATC : B01AC06 »), mais avec des
# écritures variées : « NO2B », « G04B E03 », « B01AC-04 », « N 06 AB 10 », ou seulement la classe
# (« N : système nerveux central »). Les codes partiels sont gardés tels que le RCP les donne.
ATC_MOT = re.compile(r"\bATC\b")
ATC_CODE = re.compile(
    r"^[\s:(]*([A-Z])(?:\s*([0-9O]{2})(?:\s*([A-Z])(?:\s*-?\s*([A-Z])(?:\s*-?\s*([0-9O]{2}))?)?)?)?"
    r"(?![A-Za-zÀ-ÿ0-9])")


def extraire_atc(sections: list[tuple[str, str]]) -> str | None:
    """Code ATC le plus précis trouvé dans le RCP (la rubrique 5.1 est lue en premier)."""
    ordre = sorted(sections, key=lambda s: not s[0].startswith("5.1"))
    codes = []
    for _, texte in ordre:
        for m in ATC_MOT.finditer(texte):
            c = ATC_CODE.match(texte[m.end():m.end() + 30])
            if c:
                code = "".join(g or "" for g in c.groups())
                codes.append(code[0] + code[1:].replace("O", "0"))  # « NO2B » -> « N02B »
    complets = [c for c in codes if len(c) == 7]
    return complets[0] if complets else max(codes, key=len, default=None)


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    PROCESSED.mkdir(parents=True, exist_ok=True)
    sel = selectionner()
    print(f"{len(sel)} spécialités retenues")

    # 1re passe : découper chaque document en sections
    documents, sans_rcp, methodes = [], [], {"sommaire": 0, "regex": 0}
    for _, m in sel.iterrows():
        html = get_page(m["cis"])
        if not html:
            continue
        soup = BeautifulSoup(html, "html.parser")
        if soup.find(id="tabpanel-rcp-panel") is None and soup.find(id="tabpanel-notice-panel") is None:
            motif, lien = pourquoi_pas_de_rcp(soup)
            sans_rcp.append({"cis": m["cis"], "drug_name": m["nom"], "dci": m["dci"], "motif": motif,
                             "lien": lien})
            continue
        for doc_type in ("rcp", "notice"):
            panel = soup.find(id=f"tabpanel-{doc_type}-panel")  # et non id="tab-rcp", qui est le bouton
            if panel is None:
                print("onglet introuvable", doc_type, m["cis"])
                continue
            d = DATE.search(panel.get_text(" "))
            sections = decouper_par_sommaire(panel, doc_type)
            if sections is None:
                sections = decouper_par_regex(panel, EST_TITRE[doc_type])
                methodes["regex"] += 1
            else:
                methodes["sommaire"] += 1
            documents.append({"m": m, "doc_type": doc_type, "sections": normaliser_entete(sections),
                              "date": d.group(1) if d else None})

    # 2e passe : code ATC par spécialité, lu dans son RCP ; à défaut, le code complet le plus
    # fréquent parmi les spécialités ayant exactement les mêmes substances ET la même voie
    # (le code dépend aussi de la voie et des associations : ibuprofène oral M01AE01, gel M02AA13 ;
    #  paracétamol N02BE01, paracétamol + caféine N02BE51). Sinon, pas de code plutôt qu'un code faux.
    atc = {d["m"]["cis"]: extraire_atc(d["sections"]) for d in documents if d["doc_type"] == "rcp"}
    connus = sel.assign(atc=sel["cis"].map(atc)).dropna(subset=["atc"])
    connus = connus[connus["atc"].str.len() == 7]
    par_produit = connus.groupby(["dci", "voie"])["atc"].agg(lambda s: s.value_counts().index[0])
    origine_atc = {"RCP": 0, "mêmes substances et voie": 0, "absent": 0}
    for _, m in sel.iterrows():
        if m["cis"] not in atc:
            continue
        if atc[m["cis"]]:
            origine_atc["RCP"] += 1
        elif (m["dci"], m["voie"]) in par_produit.index:
            atc[m["cis"]] = par_produit[(m["dci"], m["voie"])]
            origine_atc["mêmes substances et voie"] += 1
        else:
            origine_atc["absent"] += 1

    # 3e passe : un Chunk validé par section, avec sa position dans le document reconstitué
    chunks = []
    for d in documents:
        m, doc_type = d["m"], d["doc_type"]
        _, positions = assembler(d["sections"])
        for (section, contenu), (debut, fin) in zip(d["sections"], positions, strict=True):
            num = NUM.match(section)
            chunks.append(Chunk.creer(
                drug_name=m["nom"],
                dci=m["dci"],
                atc_code=atc.get(m["cis"]),
                source="ANSM",
                doc_type=doc_type,
                section=section,
                lang="fr",
                revision_date=d["date"],
                url=BASE.format(cis=m["cis"]) + f"#tab-{doc_type}",
                page=None,
                char_start=debut,
                char_end=fin,
                text=contenu,
                doc_id=f"ANSM:{m['cis']}:{doc_type}",
                section_num=num.group(1) if num else ("0" if section == PREAMBULE else None),
                position=0,
            ))

    sortie = PROCESSED / "chunks_ansm.jsonl"
    n = ecrire_jsonl(chunks, sortie)
    pd.DataFrame(sans_rcp, columns=["cis", "drug_name", "dci", "motif", "lien"]).to_csv(
        PROCESSED / "ansm_sans_rcp.csv", index=False, encoding="utf-8")
    print(f"{n} passages écrits dans {sortie.relative_to(ROOT).as_posix()} (tous validés par le schéma Chunk)")
    print(f"documents découpés : {methodes['sommaire']} via le sommaire, "
          f"{methodes['regex']} via la regex de secours")
    print(f"code ATC des {len(atc)} spécialités : {origine_atc['RCP']} lus dans le RCP, "
          f"{origine_atc['mêmes substances et voie']} repris d'une spécialité aux mêmes substances "
          f"et même voie, "
          f"{origine_atc['absent']} absents")
    print(f"{len(sans_rcp)} spécialités sans RCP/notice sur la BDPM -> data/processed/ansm_sans_rcp.csv")
    for motif, n in pd.Series([s["motif"] for s in sans_rcp], dtype=str).value_counts().items():
        print(f"  {n:3d}  {motif}")


if __name__ == "__main__":
    main()
