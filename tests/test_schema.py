"""Tests du schéma Chunk (aucune donnée téléchargée nécessaire)."""
import json
from datetime import date

import pytest
from pydantic import ValidationError

from ingestion.schema import Chunk, assembler, ecrire_jsonl, empreinte_texte, lire_jsonl, make_chunk_id

SECTIONS = [("4.3. Contre-indications", "Insuffisance hépatique."),
            ("4.8. Effets indésirables", "Nausées.\nCéphalées.")]


def _champs(**surcharges):
    _document, positions = assembler(SECTIONS)
    debut, fin = positions[1]
    champs = {
        "drug_name": "DOLIPRANE 1000 mg, comprimé",
        "dci": "PARACETAMOL",
        "atc_code": "N02BE01",
        "source": "ANSM",
        "doc_type": "rcp",
        "section": "4.8. Effets indésirables",
        "lang": "fr",
        "revision_date": "10/08/2026",
        "url": "https://base-donnees-publique.medicaments.gouv.fr/medicament/60234100/extrait#tab-rcp",
        "page": None,
        "char_start": debut,
        "char_end": fin,
        "text": SECTIONS[1][1],
        "doc_id": "ANSM:60234100:rcp",
        "section_num": "4.8",
    }
    champs.update(surcharges)
    return champs


def test_creation_et_date_francaise():
    c = Chunk.creer(**_champs())
    assert c.revision_date == date(2026, 8, 10)
    assert c.model_dump(mode="json")["revision_date"] == "2026-08-10"
    assert c.position == 0 and c.page is None


def test_identifiant_stable_et_distinct():
    a = make_chunk_id("ANSM", "ANSM:60234100:rcp", "4.8. Effets indésirables", 0)
    assert a == make_chunk_id("ANSM", "ANSM:60234100:rcp", "4.8. Effets indésirables", 0)
    assert a != make_chunk_id("ANSM", "ANSM:60234100:rcp", "4.8. Effets indésirables", 1)
    assert a != make_chunk_id("ANSM", "ANSM:60234100:notice", "4.8. Effets indésirables", 0)
    assert len(a) == 16


def test_chunk_id_incoherent_refuse():
    champs = _champs()
    champs["chunk_id"] = "0" * 16
    with pytest.raises(ValidationError, match="chunk_id"):
        Chunk(**champs)


@pytest.mark.parametrize("surcharge", [
    {"source": "FDA"},
    {"doc_type": "epar"},
    {"lang": "de"},
    {"page": 0},
    {"atc_code": "B01-AC06"},
    {"section_num": "4.8.1"},
    {"url": "base-donnees-publique.medicaments.gouv.fr"},
    {"text": ""},
    {"champ_inconnu": "x"},
])
def test_valeurs_refusees(surcharge):
    with pytest.raises(ValidationError):
        Chunk.creer(**_champs(**surcharge))


def test_positions_incoherentes_refusees():
    with pytest.raises(ValidationError, match="char_end - char_start"):
        Chunk.creer(**_champs(char_end=_champs()["char_end"] + 1))


@pytest.mark.parametrize("code", ["N", "N02", "N02B", "N02BE", "N02BE01"])
def test_codes_atc_partiels_acceptes(code):
    assert Chunk.creer(**_champs(atc_code=code)).atc_code == code


def test_variants_optionnel():
    assert Chunk.creer(**_champs()).variants is None
    c = Chunk.creer(**_champs(drug_name="Xarelto", variants=["Xarelto 10 mg", "Xarelto 20 mg"]))
    assert c.variants == ["Xarelto 10 mg", "Xarelto 20 mg"]
    with pytest.raises(ValidationError):  # une fusion concerne au moins deux présentations
        Chunk.creer(**_champs(variants=["Xarelto 10 mg"]))


def test_champs_de_redecoupage():
    c = Chunk.creer(**_champs())
    assert (c.parent_id, c.n_tokens, c.page_map) == (None, None, None)
    c = Chunk.creer(**_champs(parent_id="0123456789abcdef", n_tokens=42, page_map=[(0, 3), (10, 4)]))
    assert c.page_map == [(0, 3), (10, 4)]
    assert Chunk.creer(**_champs(sections=["4.1. A", "4.2. B"])).sections == ["4.1. A", "4.2. B"]
    for mauvais in [{"parent_id": "xyz"}, {"n_tokens": 0}, {"sections": ["4.1. A"]}]:
        with pytest.raises(ValidationError):
            Chunk.creer(**_champs(**mauvais))


def test_text_hash():
    a = Chunk.creer(**_champs())
    assert a.text_hash == empreinte_texte(a.text) and len(a.text_hash) == 40
    # même contenu à la casse et aux espaces près : même empreinte (doublons entre génériques)
    assert empreinte_texte("Nausées.\nCéphalées.") == empreinte_texte("  nausées. CÉPHALÉES. ".lower())
    assert empreinte_texte("Nausées.") != empreinte_texte("Céphalées.")
    # toujours recalculée à partir du texte, même si une autre valeur est fournie
    assert Chunk.creer(**_champs(text_hash="0" * 40)).text_hash == a.text_hash


def test_assembler_positions():
    document, positions = assembler(SECTIONS)
    assert document == ("4.3. Contre-indications\nInsuffisance hépatique.\n\n"
                        "4.8. Effets indésirables\nNausées.\nCéphalées.")
    for (_, texte), (debut, fin) in zip(SECTIONS, positions, strict=True):
        assert document[debut:fin] == texte


def test_aller_retour_jsonl(tmp_path):
    chunks = [Chunk.creer(**_champs()), Chunk.creer(**_champs(position=1, variants=["A 1 mg", "A 2 mg"]))]
    chemin = tmp_path / "chunks.jsonl"
    assert ecrire_jsonl(chunks, chemin) == 2
    assert lire_jsonl(chemin) == chunks
    assert json.loads(chemin.read_text(encoding="utf-8").splitlines()[0])["revision_date"] == "2026-08-10"
