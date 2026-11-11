"""Tests du redécoupage.

- Tests unitaires avec un faux tokenizer (1 mot = 1 token) : ne dépendent ni de data/ ni du réseau.
- Contrôles sur data/processed/chunks_{mode}.jsonl : ignorés si les fichiers n'existent pas
  (lancer d'abord `python -m ingestion.rechunk`).
"""
import itertools
import re
from collections import defaultdict

import pytest

from ingestion.dci_cibles import DCI_CIBLES, cibles_de
from ingestion.rechunk import LIMITES, PROCESSED, est_vide, redecouper
from ingestion.schema import Chunk, entete, lire_jsonl, texte_pour_embedding


class TokeniseurMots:
    """Faux tokenizer : un token par mot, plus 2 tokens spéciaux."""

    def compter(self, texte: str) -> int:
        return len(texte.split()) + 2

    def positions(self, texte: str) -> list[tuple[int, int]]:
        return [m.span() for m in re.finditer(r"\S+", texte)]


TOK = TokeniseurMots()
PHRASE = "Les patients traités ont présenté une baisse nette du taux mesuré après douze semaines."  # 14 mots
TEXTE = "\n".join([
    "Mécanisme d'action",
    " ".join([PHRASE] * 6),
    "Effets pharmacodynamiques",
    " ".join([PHRASE] * 6),
    "Population pédiatrique",
    PHRASE,
])


def _parent(texte=TEXTE, **surcharges):
    debut = 500
    page_map = [(0, 15), (texte.index("Effets"), 16)] if "Effets" in texte else [(0, 15)]
    champs = {
        "drug_name": "Forxiga", "dci": "DAPAGLIFLOZINE", "atc_code": "A10BK01", "source": "EMA",
        "doc_type": "rcp", "section": "5.1. Propriétés pharmacodynamiques", "lang": "fr",
        "revision_date": "11/06/2026", "url": "https://www.ema.europa.eu/en/medicines/human/EPAR/forxiga",
        "page": 15, "char_start": debut, "char_end": debut + len(texte), "text": texte,
        "doc_id": "EMA:forxiga:fr:rcp:1", "section_num": "5.1", "variants": ["Forxiga 5 mg", "Forxiga 10 mg"],
        "page_map": page_map,
    }
    champs.update(surcharges)
    return Chunk.creer(**champs)


def test_est_vide():
    for texte in ["Sans objet.", "  sans objet ", "Non applicable.", "Not applicable", "", " . "]:
        assert est_vide(texte), texte
    assert not est_vide("Sans objet particulier signalé.")


def test_entete_et_texte_pour_embedding():
    p = _parent()
    assert entete(p) == "Forxiga · RCP · 5.1. Propriétés pharmacodynamiques\n"  # numéro non répété
    assert texte_pour_embedding(p) == entete(p) + p.text
    assert entete(_parent(section="Préambule", section_num=None, doc_type="notice")) == "Forxiga · Notice · Préambule\n"


def test_rubrique_courte_gardee_entiere():
    p = _parent(texte="Hypersensibilité à la substance active.", page_map=[(0, 15)])
    (enfant,) = redecouper(p, 512, TOK)
    assert enfant.text == p.text and enfant.chunk_id == p.chunk_id and enfant.parent_id == p.chunk_id
    assert enfant.n_tokens == TOK.compter(texte_pour_embedding(enfant))


@pytest.fixture(scope="module")
def enfants():
    return redecouper(_parent(), 60, TOK)


def test_limite_respectee_en_tete_compris(enfants):
    assert len(enfants) > 2
    for e in enfants:
        assert e.n_tokens == TOK.compter(texte_pour_embedding(e)) <= 60


def test_sous_chaines_exactes_et_champs_recopies(enfants):
    p = _parent()
    for i, e in enumerate(enfants):
        assert e.text == p.text[e.char_start - p.char_start:e.char_end - p.char_start]
        assert e.text == e.text.strip()
        assert (e.position, e.parent_id, e.page_map) == (i, p.chunk_id, None)
        for champ in ["drug_name", "dci", "atc_code", "section", "section_num", "url", "revision_date",
                      "variants", "doc_id", "lang", "source", "doc_type"]:
            assert getattr(e, champ) == getattr(p, champ), champ


def test_coupe_aux_intertitres_et_page_du_sous_passage(enfants):
    debuts = [e.text.split("\n")[0] for e in enfants]
    assert "Effets pharmacodynamiques" in debuts       # coupe préférée : avant l'intertitre
    e = next(e for e in enfants if e.text.startswith("Effets pharmacodynamiques"))
    assert e.page == 16                                 # page où commence le sous-passage
    assert enfants[0].page == 15


def test_chevauchement_en_phrases_entieres(enfants):
    for prec, suiv in itertools.pairwise(enfants):
        if suiv.char_start < prec.char_end:              # chevauchement
            partage = suiv.text[:prec.char_end - suiv.char_start]
            assert partage.startswith("Les patients") and partage.rstrip().endswith(".")
            assert len(partage.split()) <= 0.1 * 60 + 1


def test_identifiants_stables_et_uniques(enfants):
    encore = redecouper(_parent(), 60, TOK)
    assert [e.chunk_id for e in encore] == [e.chunk_id for e in enfants]
    assert len({e.chunk_id for e in enfants}) == len(enfants)


def test_dernier_recours_au_milieu_d_un_mot():
    long_mot = "x" * 300
    p = _parent(texte=long_mot, page_map=[(0, 15)])

    class ParCaracteres(TokeniseurMots):  # 10 caractères = 1 token
        def compter(self, texte):
            return len(texte) // 10 + 2

        def positions(self, texte):
            return [(i, min(i + 10, len(texte))) for i in range(0, len(texte), 10)]

    tok = ParCaracteres()
    enfants = redecouper(p, len(entete(p)) // 10 + 2 + 10, tok)
    assert len(enfants) > 1 and "".join(e.text for e in enfants).count("x") >= 300


# ------------------------------------------------------------- contrôles sur les fichiers produits
@pytest.fixture(scope="module", params=list(LIMITES))
def produits(request):
    chemin = PROCESSED / f"chunks_{request.param}.jsonl"
    if not chemin.exists():
        pytest.skip(f"{chemin} absent : lancer python -m ingestion.rechunk")
    parents = {c.chunk_id: c for nom in ["chunks_ansm.jsonl", "chunks_ema.jsonl"]
               for c in lire_jsonl(PROCESSED / nom)}
    return LIMITES[request.param], lire_jsonl(chemin), parents


def test_fichiers_limite_et_sous_chaines(produits):
    limite, chunks, parents = produits
    for c in chunks:
        assert c.n_tokens is not None and c.n_tokens <= limite, c.chunk_id
        p = parents[c.parent_id]
        assert c.text == p.text[c.char_start - p.char_start:c.char_end - p.char_start], c.chunk_id
        assert c.page_map is None and (c.page is not None) == (c.source == "EMA")


def test_fichiers_sans_objet_ni_doublon(produits):
    _, chunks, _ = produits
    assert not any(est_vide(c.text) for c in chunks)
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_fichiers_chevauchement_dans_la_rubrique_seulement(produits):
    _, chunks, _ = produits
    par_doc = defaultdict(list)
    for c in chunks:
        par_doc[c.doc_id].append(c)
    for cs in par_doc.values():
        cs.sort(key=lambda c: c.char_start)
        for x, y in itertools.pairwise(cs):
            if y.char_start < x.char_end:
                assert x.parent_id == y.parent_id, (x.chunk_id, y.chunk_id)


def test_fichiers_toutes_les_molecules(produits):
    _, chunks, _ = produits
    couvertes = {k for c in chunks for k in cibles_de(c.dci)}
    assert set(DCI_CIBLES) <= couvertes, sorted(set(DCI_CIBLES) - couvertes)
