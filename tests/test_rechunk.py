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
from ingestion.rechunk import (
    LIMITES,
    PROCESSED,
    REGROUPEMENT,
    decoupe_par_entree,
    decouper_interactions,
    est_vide,
    redecouper,
    regrouper_document,
)
from ingestion.schema import Chunk, assembler, entete, lire_jsonl, texte_pour_embedding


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
    for formule in ["[à compléter ultérieurement par le titulaire]", "[A compléter ultérieurement par le titulaire].",
                    " [à compléter par le titulaire] "]:
        assert est_vide(formule), formule
    assert not est_vide("Laboratoire X [à compléter ultérieurement par le titulaire]")   # vrai contenu autour
    assert not est_vide("[1] Étude A. [2] Étude B.")


def test_entete_et_texte_pour_embedding():
    p = _parent()
    assert entete(p) == "Forxiga (dapagliflozine) · RCP · 5.1. Propriétés pharmacodynamiques\n"  # numéro non répété
    assert texte_pour_embedding(p) == entete(p) + p.text
    assert (entete(_parent(section="Préambule", section_num=None, doc_type="notice"))
            == "Forxiga (dapagliflozine) · Notice · Préambule\n")


@pytest.mark.parametrize(("drug_name", "dci", "attendu"), [
    ("COUMADINE 2 mg, comprimé sécable", "WARFARINE SODIQUE CLATHRATE", "COUMADINE 2 mg, comprimé sécable (warfarine)"),
    ("RAMIPRIL ALMUS 1,25 mg, comprimé", "RAMIPRIL", "RAMIPRIL ALMUS 1,25 mg, comprimé"),         # déjà dans le nom
    ("PARACÉTAMOL BIOGARAN 1 g, comprimé", "PARACETAMOL", "PARACÉTAMOL BIOGARAN 1 g, comprimé"),   # accents
    ("Paracetamol Arrow 500 mg", "PARACETAMOL", "Paracetamol Arrow 500 mg"),                      # casse
    ("DAFALGAN CODEINE, comprimé", "CODEINE (PHOSPHATE DE) / PARACETAMOL",
     "DAFALGAN CODEINE, comprimé (paracétamol)"),                                                # association
    ("ASPIRINE UPSA 500 mg", "ACIDE ACETYLSALICYLIQUE", "ASPIRINE UPSA 500 mg (acide acétylsalicylique)"),
    ("PROFENID 100 mg", "KETOPROFENE", "PROFENID 100 mg (kétoprofène)"),                           # nom accentué
    ("ACIDE VALPROIQUE ARROW 500 mg", "VALPROATE DE SODIUM / ACIDE VALPROIQUE",
     "ACIDE VALPROIQUE ARROW 500 mg"),                                                           # synonyme
    ("ETHYLMORPHINE TEST 10 mg", "SULFATE DE MORPHINE", "ETHYLMORPHINE TEST 10 mg (morphine)"),   # mot entier
    ("BACTRIM FORTE, comprimé", "SULFAMETHOXAZOLE / TRIMETHOPRIME", "BACTRIM FORTE, comprimé (sulfaméthoxazole)"),
    ("Kétoprofène Biogaran 100 mg", "KETOPROFENE", "Kétoprofène Biogaran 100 mg"),               # nom accentué cité
])
def test_entete_ajoute_les_molecules_absentes_du_nom(drug_name, dci, attendu):
    p = _parent(drug_name=drug_name, dci=dci, section="4.5. Interactions", section_num="4.5")
    assert entete(p) == f"{attendu} · RCP · 4.5. Interactions\n"
    assert p.drug_name == drug_name and p.dci == dci and p.text == TEXTE  # métadonnées et texte inchangés


RUBRIQUE_45 = ("Les AVK interagissent avec de nombreux médicaments.\n"
               "Associations déconseillées\n"
               "+ AINS\nAugmentation du risque hémorragique de l'anticoagulant oral.\n"
               "Associations faisant l'objet de précautions d'emploi\n"
               "+ Fluconazole\n" + " ".join([PHRASE] * 8))


def _rubrique_45(**surcharges):
    champs = {"drug_name": "COUMADINE 2 mg, comprimé sécable", "dci": "WARFARINE SODIQUE CLATHRATE",
              "source": "ANSM", "section": "4.5. Interactions avec d'autres médicaments", "section_num": "4.5",
              "doc_id": "ANSM:64631925:rcp", "page": None, "page_map": None, "variants": None, "lang": "fr",
              "url": "https://base-donnees-publique.medicaments.gouv.fr/", "char_start": 1000,
              "char_end": 1000 + len(RUBRIQUE_45), "text": RUBRIQUE_45}
    return _parent(**champs | surcharges)


def test_decouper_interactions_un_passage_par_entree():
    parent = _rubrique_45()
    assert decoupe_par_entree(parent)
    passages = decouper_interactions(parent, 1024, TOK)
    assert [(p.niveau, p.interaction_avec) for p in passages] == [
        (None, None), ("déconseillée", "AINS"), ("précaution d'emploi", "Fluconazole")]
    assert [p.position for p in passages] == [0, 1, 2] and len({p.chunk_id for p in passages}) == 3
    for p in passages:
        assert p.parent_id == parent.chunk_id and p.dci == parent.dci and p.section == parent.section
        assert p.text == RUBRIQUE_45[p.char_start - 1000:p.char_end - 1000]     # sous-chaîne exacte
        assert p.n_tokens == TOK.compter(texte_pour_embedding(p))
    ains = passages[1]
    assert ains.text.startswith("+ AINS\n") and "Associations" not in ains.text
    assert ains.interaction_avec_norm == "AINS"
    assert entete(ains) == ("COUMADINE 2 mg, comprimé sécable (warfarine) · RCP · 4.5. Interactions avec d'autres "
                            "médicaments · Associations déconseillées · + AINS\n")
    assert entete(passages[0]).endswith("4.5. Interactions avec d'autres médicaments\n")   # introduction


def test_decouper_interactions_entree_trop_longue_garde_ses_champs():
    passages = decouper_interactions(_rubrique_45(), 60, TOK)
    fluco = [p for p in passages if p.interaction_avec == "Fluconazole"]
    assert len(fluco) > 1                                                     # entrée redécoupée
    assert all(p.niveau == "précaution d'emploi" and p.n_tokens <= 60 for p in fluco)
    assert [p.position for p in passages] == list(range(len(passages)))
    assert len({p.chunk_id for p in passages}) == len(passages)


def test_decoupe_par_entree_seulement_45_ansm_au_format():
    assert not decoupe_par_entree(_rubrique_45(source="EMA", doc_id="EMA:x:fr:rcp:1", page=3))
    assert not decoupe_par_entree(_rubrique_45(section="4.4. Mises en garde", section_num="4.4"))
    texte = "Associations déconseillées\nDiurétiques épargneurs de potassium : hyperkaliémie."
    assert not decoupe_par_entree(_rubrique_45(text=texte, char_end=1000 + len(texte)))


def test_champs_interaction_du_schema():
    p = _rubrique_45(niveau="déconseillée", interaction_avec="Acide acétylsalicylique")
    assert p.interaction_avec_norm == "ACIDE ACETYLSALICYLIQUE"
    assert p.model_copy(update={}).interaction_avec_norm == "ACIDE ACETYLSALICYLIQUE"
    assert _rubrique_45().interaction_avec_norm is None and _rubrique_45().niveau is None
    with pytest.raises(ValueError):
        _rubrique_45(niveau="grave")
    faux = _rubrique_45(interaction_avec="AINS").model_dump() | {"interaction_avec_norm": "AUTRE"}
    assert Chunk(**faux).interaction_avec_norm == "AINS"                        # toujours recalculé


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


# ------------------------------------------------------------- mode 1024 : regroupement de rubriques
def _document(rubriques, variants_derniere=None):
    """Rubriques (titre, texte) d'un même document, positions calculées par assembler()."""
    _, positions = assembler(rubriques)
    chunks = []
    for k, ((titre, texte), (debut, fin)) in enumerate(zip(rubriques, positions, strict=True)):
        variants = variants_derniere if k == len(rubriques) - 1 else None
        chunks.append(Chunk.creer(
            drug_name="Testix" if variants else "Testix 5 mg", dci="PARACETAMOL", source="ANSM", doc_type="rcp",
            section=titre, section_num=titre.split(". ")[0], lang="fr", url="https://exemple.org/testix",
            char_start=debut, char_end=fin, text=texte, doc_id="ANSM:00000001:rcp", variants=variants))
    return chunks


def test_regroupement_des_rubriques_voisines():
    rubriques = [("4.1. Indications", "Douleur légère."), ("4.2. Posologie", "Un comprimé par jour."),
                 ("6.2. Incompatibilités", "Sans objet."), ("6.3. Durée de conservation", "3 ans."),
                 ("6.4. Conservation", "Pas de précaution.")]
    document, _ = assembler(rubriques)
    passages, redecoupees = regrouper_document(_document(rubriques), 1024, TOK)
    assert redecoupees == 0 and len(passages) == 1
    (p,) = passages
    assert (p.section, p.section_num) == ("4.1. Indications", "4.1")   # rubrique de départ
    assert p.sections == [r[0] for r in rubriques]                      # « Sans objet » au milieu gardé
    assert p.text == document[p.char_start:p.char_end]                  # extrait exact du document
    assert p.char_end == len(document) and p.text.startswith("Douleur légère.\n\n4.2. Posologie\n")
    assert entete(p) == "Testix 5 mg (paracétamol) · RCP · 4.1. Indications\n"
    assert p.n_tokens == TOK.compter(texte_pour_embedding(p)) <= 1024


def test_regroupement_limite_et_rubrique_trop_longue():
    longue = " ".join([PHRASE] * 8)                                      # ~112 mots
    rubriques = [("4.1. Indications", "Douleur légère et fièvre."), ("4.2. Posologie", longue),
                 ("4.3. Contre-indications", "Insuffisance hépatique."), ("4.4. Mises en garde", "Aucune."),
                 ("6.2. Incompatibilités", "Sans objet.")]
    document, _ = assembler(rubriques)
    passages, redecoupees = regrouper_document(_document(rubriques), 60, TOK)
    assert redecoupees == 1
    assert all(p.n_tokens <= 60 for p in passages)
    assert all(p.text == document[p.char_start:p.char_end] for p in passages)
    assert passages[0].sections is None and passages[0].section_num == "4.1"   # seule : 4.2 ne tient pas avec
    assert {p.parent_id for p in passages[1:-1]} == {_document(rubriques)[1].chunk_id}  # 4.2 redécoupée
    dernier = passages[-1]
    assert dernier.sections == ["4.3. Contre-indications", "4.4. Mises en garde"]  # « Sans objet » final retiré
    bornes = sorted((p.char_start, p.char_end, p.parent_id) for p in passages)
    for (a1, b1, id1), (a2, _, id2) in itertools.pairwise(bornes):
        assert a2 >= b1 or id1 == id2                                     # pas de chevauchement entre passages


def test_regroupement_respecte_les_presentations():
    """Une rubrique fusionnée entre présentations (variants) n'est pas regroupée avec une rubrique propre."""
    rubriques = [("4.1. Indications", "Douleur."), ("4.3. Contre-indications", "Grossesse.")]
    passages, _ = regrouper_document(_document(rubriques, variants_derniere=["Testix 5 mg", "Testix 10 mg"]),
                                     1024, TOK)
    assert len(passages) == 2 and passages[1].variants == ["Testix 5 mg", "Testix 10 mg"]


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
    par_doc = defaultdict(list)
    for p in parents.values():
        par_doc[p.doc_id].append(p)
    for c in chunks:
        assert c.n_tokens is not None and c.n_tokens <= limite, c.chunk_id
        assert c.page_map is None and (c.page is not None) == (c.source == "EMA")
        if c.sections:  # passage regroupé : reconstitué à partir des rubriques qu'il couvre
            couvertes = sorted((p for p in par_doc[c.doc_id]
                                if c.char_start <= p.char_start and p.char_end <= c.char_end),
                               key=lambda p: p.char_start)
            assert [p.section for p in couvertes] == c.sections, c.chunk_id
            assert c.text == couvertes[0].text + "".join(
                "\n\n" + p.section + "\n" + p.text for p in couvertes[1:]), c.chunk_id
        else:
            p = parents[c.parent_id]
            assert c.text == p.text[c.char_start - p.char_start:c.char_end - p.char_start], c.chunk_id


def test_fichiers_regroupement_seulement_en_mode_taille_fixe(produits):
    limite, chunks, _ = produits
    regroupes = [c for c in chunks if c.sections]
    mode_fixe = any(LIMITES[m] == limite and m in REGROUPEMENT for m in LIMITES) and len(regroupes) > 0
    assert mode_fixe or not regroupes


def test_fichiers_toujours_une_rubrique(produits):
    """Aucun passage indexé sans rubrique (section « - ») ni sommaire de notice."""
    _, chunks, _ = produits
    assert all(c.section_num for c in chunks)
    assert not any("Que contient cette notice" in c.section for c in chunks)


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


def test_fichiers_entrees_d_interaction(produits):
    """niveau / interaction_avec : seulement en 4.5 ANSM, et pas en mode 1024 (regroupement)."""
    _, chunks, parents = produits
    entrees = [c for c in chunks if c.interaction_avec or c.niveau]
    assert all(c.source == "ANSM" and c.section_num == "4.5" for c in entrees)
    assert all(decoupe_par_entree(parents[c.parent_id]) for c in entrees)
    if any(c.sections for c in chunks):          # mode à taille fixe : pas de découpage par entrée
        assert not entrees


def test_fichiers_toutes_les_molecules(produits):
    _, chunks, _ = produits
    couvertes = {k for c in chunks for k in cibles_de(c.dci)}
    assert set(DCI_CIBLES) <= couvertes, sorted(set(DCI_CIBLES) - couvertes)
