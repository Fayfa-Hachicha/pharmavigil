"""
Redécoupage des passages sous une limite de tokens (tokenizer de BAAI/bge-m3), avant le calcul des embeddings.

Entrées : data/processed/chunks_ansm.jsonl et chunks_ema.jsonl (une rubrique par passage)
Sorties : data/processed/chunks_{mode}.jsonl, pour --mode section, 512 et/ou 1024
    python -m ingestion.rechunk                      # les trois modes
    python -m ingestion.rechunk --mode 512

- section : une rubrique reste entière si texte_pour_embedding(passage) tient en 1024 tokens, sinon elle
            est redécoupée sous cette limite (contrainte de mémoire de la RTX 3050, 4 Go).
- 512       : une rubrique reste entière si elle tient en 512 tokens, sinon elle est redécoupée.
- 1024      : taille fixe ; dans un même document, les rubriques voisines sont regroupées jusqu'à 1024 tokens
              (section / section_num = rubrique de départ, sections = toutes les rubriques couvertes).
La limite s'applique au texte réellement donné au modèle : en-tête de contexte + text, tokens spéciaux compris.

Modes section et 512 : une rubrique 4.5 ANSM rédigée au format du thésaurus des interactions (entrées
« + … ») donne un passage par entrée, avec les champs niveau et interaction_avec (ingestion.interactions_45) ;
les autres rubriques 4.5 sont traitées comme les autres rubriques. Le mode 1024 n'est pas concerné.

Découpage d'une rubrique trop longue, par ordre de préférence des points de coupe : intertitres (lignes
courtes isolées), paragraphes, phrases, mots ; en dernier recours, au milieu d'un mot. Les morceaux voisins
sont regroupés jusqu'à la limite. Entre deux sous-passages d'une même rubrique, environ 10 % de
chevauchement en phrases entières ; jamais entre deux rubriques. Chaque sous-passage est une sous-chaîne
exacte du document assemblé (text == document[char_start:char_end]).

Comptage : chaque rubrique est tokenisée une seule fois avec la position des tokens dans le texte ; la taille
d'un extrait se lit alors dans ces positions. Chaque sous-passage final est recompté exactement et redécoupé
s'il dépasse, la limite est donc garantie.
"""
import argparse
import bisect
import itertools
import re
import statistics
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from ingestion.dci_cibles import DCI_CIBLES, cibles_de
from ingestion.interactions_45 import est_format_thesaurus, segments
from ingestion.schema import (
    SEPARATEUR_SECTIONS,
    Chunk,
    ecrire_jsonl,
    entete,
    lire_jsonl,
    texte_pour_embedding,
)

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
ENTREES = ["chunks_ansm.jsonl", "chunks_ema.jsonl"]
MODELE = "BAAI/bge-m3"
LIMITES = {"section": 1024, "512": 512, "1024": 1024}
REGROUPEMENT = {"1024"}    # modes à taille fixe : rubriques voisines regroupées jusqu'à la limite
MIN_TOKENS = 50            # en dessous, un morceau est fusionné avec son voisin si la limite le permet
CHEVAUCHEMENT = 0.10       # part de la limite réservée au chevauchement entre sous-passages
MARGE = 2                  # tokens de marge sur le comptage par positions (frontières de tokens)
VIDES = {"", "sans objet", "non applicable", "not applicable"}
FORMULE_ENTRE_CROCHETS = re.compile(r"\[[^\[\]]*\]")  # tout le texte = un seul bloc entre crochets

Span = tuple[int, int]     # (début, fin) dans le texte de la rubrique


# ---------------------------------------------------------------- comptage des tokens
class Tokeniseur(Protocol):
    def compter(self, texte: str) -> int:
        """Nombre exact de tokens, tokens spéciaux compris."""

    def positions(self, texte: str) -> list[Span]:
        """(début, fin) de chaque token dans le texte, sans les tokens spéciaux."""


class TokeniseurHF:
    def __init__(self, modele: str = MODELE):
        from ingestion.build_index import passer_hors_ligne_si_en_cache
        hors_ligne = passer_hors_ligne_si_en_cache(modele)
        from transformers import AutoTokenizer
        self.tok = AutoTokenizer.from_pretrained(modele, local_files_only=hors_ligne)
        self.tok.model_max_length = 10**9  # on ne tronque pas : on veut la longueur réelle
        self._cache: dict[str, int] = {}

    def compter(self, texte: str) -> int:
        if texte not in self._cache:
            self._cache[texte] = len(self.tok(texte, add_special_tokens=True)["input_ids"])
        return self._cache[texte]

    def positions(self, texte: str) -> list[Span]:
        return self.tok(texte, add_special_tokens=False, return_offsets_mapping=True)["offset_mapping"]


class TokeniseurApprox:
    """Repli si transformers est indisponible : 1 token ≈ 4 caractères."""

    def compter(self, texte: str) -> int:
        return -(-len(texte) // 4) + 2

    def positions(self, texte: str) -> list[Span]:
        return [(i, min(i + 4, len(texte))) for i in range(0, len(texte), 4)]


def charger_tokeniseur() -> tuple[Tokeniseur, str]:
    try:
        return TokeniseurHF(), f"tokenizer {MODELE}"
    except (ImportError, OSError, ValueError) as erreur:  # transformers absent, pas de réseau ni de cache…
        print(f"ATTENTION : tokenizer {MODELE} indisponible ({erreur}) ; approximation 1 token ≈ 4 caractères")
        return TokeniseurApprox(), "approximation 1 token ≈ 4 caractères"


class Mesure:
    """Taille en tokens d'un extrait texte[a:b] précédé de l'en-tête, lue dans les positions des tokens."""

    def __init__(self, tok: Tokeniseur, texte: str, en_tete: str):
        positions = tok.positions(texte)
        self.debuts = [p[0] for p in positions]
        self.fins = [p[1] for p in positions]
        self.fixe = tok.compter(en_tete)  # en-tête + tokens spéciaux

    def brut(self, a: int, b: int) -> int:
        return max(0, bisect.bisect_right(self.fins, b) - bisect.bisect_left(self.debuts, a))

    def total(self, a: int, b: int) -> int:
        return self.fixe + self.brut(a, b)


# ---------------------------------------------------------------- filtrage
def est_vide(texte: str) -> bool:
    """Passage sans contenu, à la casse et aux espaces près : « Sans objet. », « Non applicable. »,
    « Not applicable. », vide, ou formule entre crochets laissée par le titulaire
    (« [à compléter ultérieurement par le titulaire] » et ses variantes)."""
    norme = re.sub(r"\s+", " ", texte).strip().rstrip(".").strip().lower()
    return norme in VIDES or bool(FORMULE_ENTRE_CROCHETS.fullmatch(norme))


# ---------------------------------------------------------------- points de coupe
def _coupes_intertitres(texte: str, a: int, b: int) -> list[int]:
    """Début des lignes courtes isolées qui ressemblent à un intertitre (« Résumé du profil de sécurité »)."""
    coupes = []
    for m in re.finditer(r"\n([^\n]*)", texte[a:b]):
        ligne = m.group(1).strip()
        if (0 < len(ligne) <= 80 and ligne[0].isupper() and not ligne.endswith((".", ",", ";"))
                and m.end() < b - a):  # une ligne suit
            coupes.append(a + m.start(1))
    return coupes


def _coupes_paragraphes(texte: str, a: int, b: int) -> list[int]:
    return [a + m.end() for m in re.finditer(r"\n+", texte[a:b])]


def _coupes_phrases(texte: str, a: int, b: int) -> list[int]:
    return [a + m.end() for m in re.finditer(r"(?<=[.!?…])\s+(?=\S)", texte[a:b])]


def _coupes_mots(texte: str, a: int, b: int) -> list[int]:
    return [a + m.end() for m in re.finditer(r"\s+(?=\S)", texte[a:b])]


NIVEAUX = [_coupes_intertitres, _coupes_paragraphes, _coupes_phrases, _coupes_mots]


def _resserrer(texte: str, a: int, b: int) -> Span:
    """Retire les espaces en bordure : le sous-passage commence et finit sur du texte."""
    while a < b and texte[a].isspace():
        a += 1
    while b > a and texte[b - 1].isspace():
        b -= 1
    return a, b


def _regrouper(morceaux: list[Span], tient: Callable[[int, int], bool]) -> list[Span]:
    """Fusionne les morceaux voisins tant que le résultat tient dans la limite."""
    resultat: list[Span] = []
    for a, b in morceaux:
        if resultat and tient(resultat[-1][0], b):
            resultat[-1] = (resultat[-1][0], b)
        else:
            resultat.append((a, b))
    return resultat


def decouper(texte: str, a: int, b: int, tient: Callable[[int, int], bool], niveau: int = 0) -> list[Span]:
    """Découpe texte[a:b] en morceaux qui tiennent, en coupant au niveau le plus « gros » possible."""
    a, b = _resserrer(texte, a, b)
    if a >= b:
        return []
    if tient(a, b):
        return [(a, b)]
    if b - a == 1:
        raise ValueError("limite trop petite : même un caractère ne tient pas avec l'en-tête")
    if niveau == len(NIVEAUX):  # dernier recours : au milieu d'un mot
        m = (a + b) // 2
        return _regrouper(decouper(texte, a, m, tient, niveau) + decouper(texte, m, b, tient, niveau), tient)
    coupes = [p for p in NIVEAUX[niveau](texte, a, b) if a < p < b]
    if not coupes:
        return decouper(texte, a, b, tient, niveau + 1)
    morceaux: list[Span] = []
    for debut, fin in zip([a, *coupes], [*coupes, b], strict=True):
        morceaux += decouper(texte, debut, fin, tient, niveau + 1)
    return _regrouper(morceaux, tient)


def _absorber_petits(morceaux: list[Span], tient: Callable[[int, int], bool], brut: Callable[[int, int], int]
                     ) -> list[Span]:
    """Un morceau de moins de MIN_TOKENS est fusionné avec le précédent (ou le suivant) si ça tient."""
    resultat = list(morceaux)
    i = 0
    while i < len(resultat) and len(resultat) > 1:
        a, b = resultat[i]
        if brut(a, b) < MIN_TOKENS:
            if i > 0 and tient(resultat[i - 1][0], b):
                resultat[i - 1:i + 1] = [(resultat[i - 1][0], b)]
                continue
            if i + 1 < len(resultat) and tient(a, resultat[i + 1][1]):
                resultat[i:i + 2] = [(a, resultat[i + 1][1])]
                continue
        i += 1
    return resultat


def _ajouter_chevauchement(texte: str, morceaux: list[Span], reserve: int, mesure: Mesure,
                           limite: int) -> list[Span]:
    """Chaque sous-passage reprend la fin du précédent : des phrases entières, au plus ~10 % de la limite."""
    resultat = morceaux[:1]
    for (a_prec, b_prec), (a, b) in itertools.pairwise(morceaux):
        debuts = sorted({*_coupes_phrases(texte, a_prec, b_prec), *_coupes_paragraphes(texte, a_prec, b_prec)},
                        reverse=True)  # du plus court chevauchement au plus long
        nouveau = a
        for p in debuts:
            p, _ = _resserrer(texte, p, b_prec)
            if not a_prec < p < b_prec or mesure.brut(p, b_prec) > reserve:
                break
            if mesure.total(p, b) + MARGE > limite:
                break
            nouveau = p
        resultat.append((nouveau, b))
    return resultat


def sous_passages(texte: str, en_tete: str, limite: int, tok: Tokeniseur, garder_entier: bool = True
                  ) -> list[Span]:
    """Spans des sous-passages d'une rubrique, chacun avec en-tête ≤ limite tokens (vérifié exactement)."""
    def tient_exact(a: int, b: int) -> bool:
        return tok.compter(en_tete + texte[a:b]) <= limite

    if garder_entier and tient_exact(0, len(texte)):
        return [_resserrer(texte, 0, len(texte))]

    mesure = Mesure(tok, texte, en_tete)
    reserve = int(limite * CHEVAUCHEMENT)
    cible = limite - reserve - MARGE  # on laisse la place du chevauchement

    def tient(a: int, b: int) -> bool:
        return mesure.total(a, b) <= cible

    morceaux = decouper(texte, 0, len(texte), tient)
    morceaux = _absorber_petits(morceaux, tient, mesure.brut)
    morceaux = _ajouter_chevauchement(texte, morceaux, reserve, mesure, limite)
    # vérification exacte ; un sous-passage qui dépasse (rare) est redécoupé avec le comptage exact
    resultat = []
    for a, b in morceaux:
        resultat += [(a, b)] if tient_exact(a, b) else decouper(texte, a, b, tient_exact)
    return resultat


def _page(parent: Chunk, debut: int) -> int | None:
    """Page où commence le sous-passage (PDF), d'après page_map ; None pour le HTML."""
    if not parent.page_map:
        return parent.page
    positions = [p for p, _ in parent.page_map]
    return parent.page_map[max(bisect.bisect_right(positions, debut) - 1, 0)][1]


def redecouper(parent: Chunk, limite: int, tok: Tokeniseur, garder_entier: bool = True) -> list[Chunk]:
    """Sous-passages d'une rubrique : champs recopiés ; positions, page, identifiant et n_tokens recalculés."""
    spans = sous_passages(parent.text, entete(parent), limite, tok, garder_entier)
    base = parent.model_dump(exclude={"chunk_id"})
    enfants = []
    for i, (a, b) in enumerate(spans):
        champs = base | {
            "text": parent.text[a:b],
            "char_start": parent.char_start + a,
            "char_end": parent.char_start + b,
            "position": i,
            "page": _page(parent, a),
            "page_map": None,
            "parent_id": parent.chunk_id,
            "n_tokens": None,
        }
        champs["n_tokens"] = tok.compter(texte_pour_embedding(Chunk.creer(**champs)))
        enfants.append(Chunk.creer(**champs))
    return enfants


def decoupe_par_entree(parent: Chunk) -> bool:
    """Rubrique 4.5 ANSM rédigée au format du thésaurus (entrées « + … »)."""
    return parent.source == "ANSM" and parent.section_num == "4.5" and est_format_thesaurus(parent.text)


def decouper_interactions(parent: Chunk, limite: int, tok: Tokeniseur) -> list[Chunk]:
    """Un passage par entrée « + … » (plus l'introduction et les compléments), avec niveau et interaction_avec ;
    une entrée trop longue est redécoupée comme une rubrique, chaque morceau gardant ces champs."""
    base = parent.model_dump(exclude={"chunk_id"})
    enfants: list[Chunk] = []
    for seg in segments(parent.text):
        champs = base | {"niveau": seg.niveau, "interaction_avec": seg.partenaire, "page_map": None,
                         "parent_id": parent.chunk_id, "n_tokens": None}
        texte = parent.text[seg.debut:seg.fin]
        modele = Chunk.creer(**champs | {"text": texte, "char_start": parent.char_start + seg.debut,
                                        "char_end": parent.char_start + seg.fin})
        for a, b in sous_passages(texte, entete(modele), limite, tok):
            debut, fin = seg.debut + a, seg.debut + b
            morceau = champs | {"text": parent.text[debut:fin], "char_start": parent.char_start + debut,
                                "char_end": parent.char_start + fin, "position": len(enfants),
                                "page": _page(parent, debut)}
            morceau["n_tokens"] = tok.compter(texte_pour_embedding(Chunk.creer(**morceau)))
            enfants.append(Chunk.creer(**morceau))
    return enfants


# ---------------------------------------------------------------- programme principal
def lire_entrees() -> list[Chunk]:
    chunks = []
    for nom in ENTREES:
        chemin = PROCESSED / nom
        if not chemin.exists():
            raise SystemExit(f"{chemin} absent : lancer d'abord ingest_ansm / ingest_ema")
        chunks += lire_jsonl(chemin)
    return chunks


def contigues(a: Chunk, b: Chunk) -> bool:
    """b suit immédiatement a dans le document assemblé, avec les mêmes métadonnées de présentation."""
    return (a.doc_id == b.doc_id and a.drug_name == b.drug_name and a.variants == b.variants
            and b.char_start == a.char_end + len(SEPARATEUR_SECTIONS) + len(b.section) + 1)


def texte_regroupe(rubriques: list[Chunk]) -> str:
    """Extrait du document assemblé qui va du texte de la première rubrique à la fin de la dernière."""
    texte = rubriques[0].text
    for r in rubriques[1:]:
        texte += SEPARATEUR_SECTIONS + r.section + "\n" + r.text
    return texte


def passage_regroupe(rubriques: list[Chunk], tok: Tokeniseur) -> Chunk:
    """Un passage qui couvre plusieurs rubriques voisines : métadonnées de la première."""
    premiere = rubriques[0]
    champs = premiere.model_dump(exclude={"chunk_id"}) | {
        "text": texte_regroupe(rubriques),
        "char_end": rubriques[-1].char_end,
        "position": 0,
        "page_map": None,
        "parent_id": premiere.chunk_id,
        "sections": [r.section for r in rubriques] if len(rubriques) > 1 else None,
        "n_tokens": None,
    }
    champs["n_tokens"] = tok.compter(texte_pour_embedding(Chunk.creer(**champs)))
    return Chunk.creer(**champs)


def regrouper_document(rubriques: list[Chunk], limite: int, tok: Tokeniseur) -> tuple[list[Chunk], int]:
    """Mode à taille fixe : regroupe les rubriques voisines d'un document jusqu'à la limite (en-tête compris).

    Les rubriques sont prises dans l'ordre du document (« Sans objet » compris, pour savoir ce qui est
    contigu) ; une rubrique vide n'ouvre ni ne ferme jamais un passage. Une rubrique trop longue à elle
    seule est redécoupée comme dans les autres modes. Pas de chevauchement entre passages regroupés.
    Renvoie les passages et le nombre de rubriques redécoupées.
    """
    sortie, groupe, redecoupees = [], [], 0

    def fermer():
        while groupe and est_vide(groupe[-1].text):  # pas de « Sans objet » en fin de passage
            groupe.pop()
        if groupe:
            sortie.append(passage_regroupe(groupe, tok))
        groupe.clear()

    for r in sorted(rubriques, key=lambda c: c.char_start):
        if not groupe:
            if est_vide(r.text):
                continue
            if tok.compter(entete(r) + r.text) > limite:  # trop longue seule : redécoupée
                enfants = redecouper(r, limite, tok, garder_entier=False)
                redecoupees += len(enfants) > 1
                sortie += enfants
                continue
            groupe.append(r)
            continue
        if contigues(groupe[-1], r) and tok.compter(entete(groupe[0]) + texte_regroupe([*groupe, r])) <= limite:
            groupe.append(r)
            continue
        fermer()
        if not est_vide(r.text):
            if tok.compter(entete(r) + r.text) > limite:
                enfants = redecouper(r, limite, tok, garder_entier=False)
                redecoupees += len(enfants) > 1
                sortie += enfants
            else:
                groupe.append(r)
    fermer()
    return sortie, redecoupees


def statistiques(chunks: list[Chunk], parents_redecoupes: int) -> dict:
    n = sorted(c.n_tokens for c in chunks)
    couvertes = {k for c in chunks for k in cibles_de(c.dci)}
    parents_45 = {c.parent_id for c in chunks if c.interaction_avec}  # rubriques 4.5 découpées par entrée
    return {
        "passages": len(chunks),
        "par_type": Counter((c.source, c.doc_type) for c in chunks),
        "min": n[0], "mediane": int(statistics.median(n)), "p95": n[int(0.95 * (len(n) - 1))], "max": n[-1],
        "redecoupees": parents_redecoupes,
        "regroupes": sum(c.sections is not None for c in chunks),
        "rubriques_45": len(parents_45),
        "passages_45": sum(c.parent_id in parents_45 for c in chunks),
        "avec_niveau": sum(c.niveau is not None for c in chunks),
        "sans_passage": [k for k in DCI_CIBLES if k not in couvertes],
    }


def traiter_mode(mode: str, rubriques: list[Chunk], tok: Tokeniseur) -> dict:
    """rubriques : toutes les rubriques lues, « Sans objet » compris (filtrées ici)."""
    limite = LIMITES[mode]
    sortie, redecoupees = [], 0
    if mode in REGROUPEMENT:
        par_doc: dict[str, list[Chunk]] = {}
        for r in rubriques:
            par_doc.setdefault(r.doc_id, []).append(r)
        for doc in par_doc.values():
            passages, n = regrouper_document(doc, limite, tok)
            sortie += passages
            redecoupees += n
    else:
        for parent in (r for r in rubriques if not est_vide(r.text)):
            if decoupe_par_entree(parent):
                enfants = decouper_interactions(parent, limite, tok)
            else:
                enfants = redecouper(parent, limite, tok)
                redecoupees += len(enfants) > 1
            sortie += enfants
    chemin = PROCESSED / f"chunks_{mode}.jsonl"
    ecrire_jsonl(sortie, chemin)
    st = statistiques(sortie, redecoupees)
    print(f"[{mode}] {st['passages']} passages -> {chemin.relative_to(ROOT).as_posix()} ; "
          f"{redecoupees} rubriques redécoupées ; {st['regroupes']} passages regroupant plusieurs rubriques ; "
          f"n_tokens max {st['max']} (limite {limite})")
    return st


def main() -> None:
    parser = argparse.ArgumentParser(description="Redécoupage des passages sous une limite de tokens")
    parser.add_argument("--mode", nargs="+", choices=list(LIMITES), default=list(LIMITES))
    args = parser.parse_args()

    tok, methode = charger_tokeniseur()
    print(f"comptage des tokens : {methode}")
    tous = lire_entrees()
    retires = Counter(c.source for c in tous if est_vide(c.text))
    print(f"{len(tous)} rubriques lues ; supprimées car « Sans objet » / « Non applicable » / vides : "
          f"{dict(retires)} ; {len(tous) - sum(retires.values())} gardées")

    resultats = {mode: traiter_mode(mode, tous, tok) for mode in args.mode}

    lignes = [("passages", "passages"), ("ANSM rcp", ("ANSM", "rcp")), ("ANSM notice", ("ANSM", "notice")),
              ("EMA rcp", ("EMA", "rcp")), ("EMA notice", ("EMA", "notice")), ("n_tokens min", "min"),
              ("n_tokens médiane", "mediane"), ("n_tokens p95", "p95"), ("n_tokens max", "max"),
              ("rubriques redécoupées", "redecoupees"), ("passages regroupés", "regroupes"),
              ("4.5 ANSM par entrée", "rubriques_45"), ("passages de ces 4.5", "passages_45"),
              ("passages avec niveau", "avec_niveau"),
              ("molécules sans passage", "sans_passage")]
    print("\n" + f"{'':24}" + "".join(f"{m:>10}" for m in resultats))
    for libelle, cle in lignes:
        valeurs = []
        for st in resultats.values():
            v = st["par_type"][cle] if isinstance(cle, tuple) else st[cle]
            valeurs.append(len(v) if isinstance(v, list) else v)
        print(f"{libelle:24}" + "".join(f"{v:>10}" for v in valeurs))


if __name__ == "__main__":
    main()
