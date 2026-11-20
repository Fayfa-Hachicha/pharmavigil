"""Schéma des passages (chunks) produits par l'ingestion, commun à toutes les sources.

Chaque ligne des fichiers data/processed/chunks_*.jsonl est un `Chunk` sérialisé en JSON.

Positions dans le document (`char_start`, `char_end`)
------------------------------------------------------
Un document (un RCP ou une notice d'un médicament) est reconstitué en mettant bout à bout ses
sections dans l'ordre, chacune sous la forme « titre + saut de ligne + texte », séparées par une
ligne vide (voir `assembler`). `char_start` et `char_end` repèrent le texte du passage dans ce
document : `document[char_start:char_end] == text`. Ils servent à surligner l'extrait cité et à
retrouver les passages voisins.
"""
import hashlib
import json
import re
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from unidecode import unidecode

from ingestion.dci_cibles import NOMS_FR, cibles_de

SEPARATEUR_SECTIONS = "\n\n"
# Code ATC complet (B01AC06) ou partiel (N, N02, N02B, N02BE) tel qu'écrit dans certains RCP
ATC_MOTIF = r"^[A-Z](\d{2}([A-Z]([A-Z](\d{2})?)?)?)?$"


NIVEAUX_INTERACTION = ("contre-indiquée", "déconseillée", "précaution d'emploi", "à prendre en compte")
LIBELLES_NIVEAU = {"contre-indiquée": "Associations contre-indiquées", "déconseillée": "Associations déconseillées",
                   "précaution d'emploi": "Précautions d'emploi", "à prendre en compte": "À prendre en compte"}


def normaliser_nom(nom: str) -> str:
    """Majuscules sans accents, espaces réduits, apostrophes droites : « Acide acétylsalicylique » -> « ACIDE
    ACETYLSALICYLIQUE »."""
    return " ".join(unidecode(nom.replace("’", "'")).upper().split())


def empreinte_texte(texte: str) -> str:
    """sha1 du texte en minuscules, espaces réduits : deux passages au même contenu ont la même empreinte."""
    return hashlib.sha1(" ".join(texte.split()).lower().encode("utf-8")).hexdigest()


def make_chunk_id(source: str, doc_id: str, section: str, position: int) -> str:
    """Identifiant stable : le même passage garde le même identifiant d'une exécution à l'autre."""
    cle = "|".join([source, doc_id, section, str(position)])
    return hashlib.sha1(cle.encode("utf-8")).hexdigest()[:16]


class Chunk(BaseModel):
    """Un passage indexable, avec les métadonnées nécessaires aux filtres et aux citations."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    chunk_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    drug_name: str = Field(min_length=1, description="Nom de la spécialité, ex. « DOLIPRANE 1000 mg, comprimé »")
    dci: str = Field(min_length=1, description="Substance(s) active(s), en majuscules sans accents, séparées par « / »")
    atc_code: str | None = Field(default=None, pattern=ATC_MOTIF)
    source: Literal["ANSM", "EMA"]
    doc_type: Literal["notice", "rcp"]
    section: str = Field(min_length=1, description="Titre de la rubrique, ex. « 4.8. Effets indésirables »")
    lang: Literal["fr", "en"]
    revision_date: date | None = None
    url: str = Field(pattern=r"^https?://")
    page: int | None = Field(default=None, ge=1, description="Numéro de page (PDF) ; None pour le HTML")
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    text: str = Field(min_length=1)

    # Compléments utiles aux filtres et au découpage
    doc_id: str = Field(min_length=1, description="Document d'origine, ex. « ANSM:66313736:rcp »")
    section_num: str | None = Field(default=None, pattern=r"^\d{1,2}(\.\d{1,2})?$", description="ex. « 4.8 »")
    position: int = Field(default=0, ge=0, description="Rang du passage dans sa section (0 si non redécoupée)")
    variants: list[str] | None = Field(
        default=None, min_length=2,
        description="Présentations dont la rubrique a exactement ce texte (passage fusionné entre dosages). "
                    "doc_id, page et positions sont alors ceux de la première présentation.")
    page_map: list[tuple[int, int]] | None = Field(
        default=None,
        description="PDF : [(position dans text, page)] à chaque changement de page dans la rubrique ; "
                    "sert à donner à un sous-passage la page où il commence (retiré après redécoupage).")

    # Renseignés par ingestion.rechunk
    parent_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{16}$",
                                  description="chunk_id de la rubrique d'origine (de départ si regroupement)")
    sections: list[str] | None = Field(
        default=None, min_length=2,
        description="Mode 1024 : titres de toutes les rubriques regroupées dans ce passage ; section et "
                    "section_num sont ceux de la première.")
    n_tokens: int | None = Field(default=None, ge=1,
                                 description="Tokens bge-m3 de texte_pour_embedding(chunk), tokens spéciaux compris")
    text_hash: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{40}$",
        description="sha1 du texte normalisé (minuscules, espaces réduits) : repère les textes identiques "
                    "entre génériques. Toujours recalculé à partir de text.")

    # Rubriques 4.5 ANSM au format du thésaurus : un passage par entrée « + … » (ingestion.interactions_45)
    niveau: Literal[NIVEAUX_INTERACTION] | None = Field(
        default=None, description="Niveau du sous-titre qui précède l'entrée, ex. « déconseillée »")
    interaction_avec: str | None = Field(
        default=None, min_length=1, description="Partenaire de l'entrée, tel qu'écrit : « AINS », « Miconazole »")
    interaction_avec_norm: str | None = Field(
        default=None, description="interaction_avec en majuscules sans accents (« AINS », « MICONAZOLE ») ; "
                                  "toujours recalculé, sert de filtre exact.")

    @model_validator(mode="before")
    @classmethod
    def _calculer_text_hash(cls, data):
        if isinstance(data, dict) and isinstance(data.get("text"), str):
            data = {**data, "text_hash": empreinte_texte(data["text"])}
        if isinstance(data, dict):
            data = {**data, "interaction_avec_norm": normaliser_nom(data["interaction_avec"])
                    if data.get("interaction_avec") else None}
        return data

    @field_validator("revision_date", mode="before")
    @classmethod
    def _date_francaise(cls, v):
        """Accepte aussi le format des fiches ANSM : « 10/08/2026 »."""
        if isinstance(v, str) and re.fullmatch(r"\d{2}/\d{2}/\d{4}", v):
            return datetime.strptime(v, "%d/%m/%Y").date()
        return v

    @model_validator(mode="after")
    def _coherence(self):
        if self.char_end - self.char_start != len(self.text):
            raise ValueError(f"char_end - char_start ({self.char_end - self.char_start}) "
                             f"!= len(text) ({len(self.text)})")
        attendu = make_chunk_id(self.source, self.doc_id, self.section, self.position)
        if self.chunk_id != attendu:
            raise ValueError(f"chunk_id {self.chunk_id} ne correspond pas au contenu (attendu {attendu})")
        return self

    @classmethod
    def creer(cls, **champs) -> "Chunk":
        """Construit un Chunk en calculant son chunk_id à partir de source, doc_id, section et position."""
        champs["chunk_id"] = make_chunk_id(champs["source"], champs["doc_id"], champs["section"],
                                           champs.get("position", 0))
        return cls(**champs)


def molecules_absentes_du_nom(chunk: Chunk) -> list[str]:
    """Molécules cibles de la DCI que le nom de spécialité ne cite pas (« COUMADINE » -> [WARFARINE]).

    Comparaison par mot entier, sans accents ni casse, synonymes compris (voir dci_cibles.cibles_de).
    """
    nommees = set(cibles_de(unidecode(chunk.drug_name).upper()))
    return [m for m in cibles_de(chunk.dci) if m not in nommees]


def entete(chunk: Chunk) -> str:
    """En-tête de contexte ajouté devant le texte pour le calcul des embeddings.

    « {drug_name} ({molécules}) · {RCP|Notice} · {section_num} {section} ». Les molécules cibles (nom français
    avec accents, en minuscules, NOMS_FR) ne sont ajoutées que si le nom de spécialité ne les cite pas :
    « DOLIPRANE 1000 mg, comprimé (paracétamol) », mais « RAMIPRIL ALMUS 1,25 mg, comprimé » reste tel quel.
    Le numéro de rubrique n'est pas répété quand le titre le contient déjà (« 4.8. Effets indésirables »).
    Entrée d'interaction : « … · 4.5. Interactions … · Associations déconseillées · + AINS ».
    """
    titre = chunk.section
    if chunk.section_num and not titre.startswith(chunk.section_num):
        titre = f"{chunk.section_num} {titre}"
    nom = chunk.drug_name
    if absentes := molecules_absentes_du_nom(chunk):
        nom = f"{nom} ({', '.join(NOMS_FR[m] for m in absentes)})"
    parties = [nom, "RCP" if chunk.doc_type == "rcp" else "Notice", titre]
    if chunk.niveau:
        parties.append(LIBELLES_NIVEAU[chunk.niveau])
    if chunk.interaction_avec:
        parties.append(f"+ {chunk.interaction_avec}")
    return " · ".join(parties) + "\n"


def texte_pour_embedding(chunk: Chunk) -> str:
    """Texte donné au modèle d'embeddings : en-tête de contexte + text (text lui-même n'est pas modifié)."""
    return entete(chunk) + chunk.text


def assembler(sections: list[tuple[str, str]]) -> tuple[str, list[tuple[int, int]]]:
    """Reconstitue le texte du document et renvoie la position (début, fin) du texte de chaque section."""
    morceaux, positions, curseur = [], [], 0
    for i, (titre, texte) in enumerate(sections):
        if i:
            morceaux.append(SEPARATEUR_SECTIONS)
            curseur += len(SEPARATEUR_SECTIONS)
        entete = titre + "\n"
        morceaux.append(entete + texte)
        debut = curseur + len(entete)
        positions.append((debut, debut + len(texte)))
        curseur = debut + len(texte)
    return "".join(morceaux), positions


def ecrire_jsonl(chunks: Iterable[Chunk], chemin: Path) -> int:
    """Écrit les passages au format JSONL (dates en ISO 8601) et renvoie leur nombre."""
    n = 0
    with open(chemin, "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c.model_dump(mode="json"), ensure_ascii=False) + "\n")
            n += 1
    return n


def lire_jsonl(chemin: Path) -> list[Chunk]:
    """Relit un fichier JSONL en validant chaque ligne avec le schéma."""
    with open(chemin, encoding="utf-8") as f:
        return [Chunk.model_validate_json(ligne) for ligne in f if ligne.strip()]
