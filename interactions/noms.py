"""Résolution d'un nom de médicament (DCI ou nom commercial) vers les molécules cibles du corpus (DCI_CIBLES).

Entrée libre, avec ou sans accents, en majuscules ou en minuscules : « warfarine », « Coumadine »,
« Kardégic », « ibuprofen », « paracétamol + codéine », « Dafalgan codéine ».

Ordre de résolution :
1. DCI d'une molécule cible (clé de DCI_CIBLES, synonyme, nom français, nom anglais) ;
2. nom de spécialité : noms qui commencent par le nom donné, en mots entiers (« ADVIL » -> « ADVIL 200 mg,
   comprimé enrobé »), dans toutes les sources du répertoire. Si les spécialités trouvées n'ont pas toutes les
   mêmes molécules cibles, on garde celles dont le nom ne continue pas par un autre mot (« Dafalgan » ->
   « DAFALGAN 1000 mg » et pas « DAFALGAN CODEINE ») ; s'il reste plusieurs compositions : NomAmbigu ;
3. association de DCI séparées par « + », « / », « , » ou « et » ;
4. substance écrite avec son sel (« chlorhydrate de sertraline ») présente dans une source.

Molécules hors corpus : une substance absente de DCI_CIBLES mais présente dans l'index des substances du
thésaurus ANSM (« aténolol ») est acceptée, sous son nom dans cet index ; elle est listée dans
`Resolution.hors_corpus` (le thésaurus peut répondre, mais aucun RCP de cette molécule n'est indexé).

Erreurs (jamais d'invention) :
- NomInconnu : le nom n'est ni une substance ni une spécialité connue ;
- HorsPerimetre : le médicament existe (BDPM…) mais aucune de ses substances n'est ni une molécule du corpus ni
  une substance du thésaurus ;
- NomAmbigu : plusieurs compositions possibles, la liste est donnée.

Sources : chaque source fournit des `Specialite` (nom + substances). Aujourd'hui : les spécialités du corpus
(payloads) et la base publique ANSM complète (CIS_bdpm.txt + CIS_COMPO_bdpm.txt, substances actives « SA » et
fractions thérapeutiques « FT » : le Kardégic a pour SA l'acétylsalicylate de lysine et pour FT l'acide
acétylsalicylique). Pour ajouter la DPM Tunisie (liste_amm.xls, colonnes « Nom » et « DCI »), écrire un
chargeur qui renvoie des Specialite(source="DPM Tunisie") et l'inscrire dans CHARGEURS.
"""
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from ingestion.dci_cibles import DCI_CIBLES, NOMS_FR, SYNONYMES, cibles_de
from ingestion.schema import normaliser_nom

ROOT = Path(__file__).resolve().parents[1]
SOURCES_ANSM = ROOT / "data" / "sources" / "ansm"
NB_EXEMPLES = 5


class ErreurNom(ValueError):
    """Nom de médicament non résolu : message destiné à l'appelant (LLM ou humain)."""


class NomInconnu(ErreurNom):
    pass


class HorsPerimetre(ErreurNom):
    pass


class NomAmbigu(ErreurNom):
    pass


def a_l_endroit(substance: str) -> str:
    """« ACETYLSALICYLIQUE (ACIDE) » -> « ACIDE ACETYLSALICYLIQUE » (écriture inversée de la BDPM)."""
    m = re.fullmatch(r"(.+?) \(([^()]+)\)", substance)
    return f"{m.group(2)} {m.group(1)}" if m else substance


@dataclass(frozen=True)
class Specialite:
    nom: str                         # tel qu'écrit dans la source
    substances: tuple[str, ...]      # majuscules sans accents
    source: str                      # « corpus », « ANSM BDPM », plus tard « DPM Tunisie »

    @property
    def molecules(self) -> tuple[str, ...]:
        return tuple(sorted({m for s in self.substances for v in {s, a_l_endroit(s)} for m in cibles_de(v)}))


@dataclass
class Resolution:
    nom: str
    molecules: list[str]
    par: str                                  # « dci », « thesaurus », « specialite », « association », « substance »
    specialites: list[str] = field(default_factory=list)   # quelques noms reconnus (explication)
    sources: list[str] = field(default_factory=list)
    hors_corpus: list[str] = field(default_factory=list)   # molécules du thésaurus absentes du corpus


def _dci_exactes() -> dict[str, str]:
    """Écritures acceptées pour chaque molécule cible -> clé de DCI_CIBLES."""
    table = {}
    for cle_dci, anglais in DCI_CIBLES.items():
        for nom in [cle_dci, *SYNONYMES.get(cle_dci, []), NOMS_FR.get(cle_dci, cle_dci), anglais]:
            table[normaliser_nom(nom)] = cle_dci
    return table


DCI_EXACTES = _dci_exactes()
_SEPARATEURS = re.compile(r"\s*(?:\+|/|,|\bET\b|\bAND\b)\s*")


def _suite_est_un_mot(nom_norm: str, saisie: str) -> bool:
    """Vrai si le nom continue par un autre mot après la saisie (« DAFALGAN CODEINE » pour « DAFALGAN »)."""
    return bool(re.match(r"\s+[A-Z]", nom_norm[len(saisie):]))


HORS_PERIMETRE = (f"aucune de ses substances ne fait partie des {len(DCI_CIBLES)} molécules du corpus ni de "
                  "l'index des substances du thésaurus ANSM des interactions.")


class Repertoire:
    """Noms de spécialités (sources) et, si fourni, index des substances du thésaurus : une substance absente du
    corpus mais présente dans le thésaurus (aténolol) est acceptée, sous son nom dans l'index du thésaurus."""

    def __init__(self, specialites: Iterable[Specialite], index_thesaurus: Iterable[str] = ()):
        self.specialites = list(specialites)
        self._noms = [(normaliser_nom(s.nom), s) for s in self.specialites]
        self._substances = {s for sp in self.specialites for s in sp.substances}
        self._thesaurus = {}
        for k in index_thesaurus:
            for v in (k, a_l_endroit(k)):
                self._thesaurus.setdefault(normaliser_nom(v), k)
        self._compositions: dict[Specialite, tuple[str, ...]] = {}

    def substance_thesaurus(self, substance: str) -> str | None:
        """Nom dans l'index du thésaurus d'une substance hors corpus (« ATENOLOL »), sinon None."""
        s = normaliser_nom(substance)
        return self._thesaurus.get(s) or self._thesaurus.get(a_l_endroit(s))

    def composition(self, s: Specialite) -> tuple[str, ...]:
        """Molécules du corpus + substances hors corpus présentes dans le thésaurus (les sels d'une molécule du
        corpus ne sont pas comptés deux fois)."""
        if s not in self._compositions:
            extra = {k for x in s.substances if not cibles_de(x) and not cibles_de(a_l_endroit(x))
                     and (k := self.substance_thesaurus(x))}
            self._compositions[s] = tuple(sorted(set(s.molecules) | extra))
        return self._compositions[s]

    def _resolution(self, nom: str, molecules, par: str, **autres) -> Resolution:
        molecules = sorted(set(molecules))
        return Resolution(nom, molecules, par, hors_corpus=[m for m in molecules if m not in DCI_CIBLES], **autres)

    def _specialites_de(self, saisie: str) -> list[tuple[str, Specialite]]:
        motif = re.compile(rf"^{re.escape(saisie)}\b")
        return [(n, s) for n, s in self._noms if motif.match(n)]

    @staticmethod
    def _une_composition(nom: str, saisie: str, trouvees: list[tuple[str, Specialite]], cle) -> list:
        """Spécialités qui partagent une même composition (selon `cle`) ; à défaut, celles dont le nom ne continue
        pas par un autre mot ; sinon NomAmbigu."""
        if len({cle(s) for _, s in trouvees}) > 1:
            exactes = [(n, s) for n, s in trouvees if not _suite_est_un_mot(n, saisie)]
            if exactes and len({cle(s) for _, s in exactes}) == 1:
                return exactes
            exemples = {}
            for _, s in sorted(trouvees, key=lambda t: t[1].nom):
                exemples.setdefault(cle(s), s.nom)
            detail = " ; ".join(f"{n} ({' + '.join(m) or 'hors périmètre'})" for m, n in sorted(exemples.items()))
            raise NomAmbigu(f"« {nom} » correspond à plusieurs compositions : {detail}. Précisez le nom complet "
                            "de la spécialité ou la substance active.")
        return trouvees

    def _par_specialite(self, nom: str, saisie: str) -> Resolution | None:
        trouvees = self._specialites_de(saisie)
        if not trouvees:
            return None
        if any(s.substances for _, s in trouvees):            # composition absente de la source : ignorée
            trouvees = [(n, s) for n, s in trouvees if s.substances]
        # la composition se choisit sur les molécules du corpus ; les substances du thésaurus hors corpus
        # (caféine, vitamine C…) ne s'ajoutent que si toutes les spécialités retenues les contiennent
        trouvees = self._une_composition(nom, saisie, trouvees, lambda s: s.molecules)
        if trouvees[0][1].molecules:
            communes = set.intersection(*(set(self.composition(s)) for _, s in trouvees))
            molecules = sorted(set(trouvees[0][1].molecules) | communes)
        else:
            trouvees = self._une_composition(nom, saisie, trouvees, self.composition)
            molecules = list(self.composition(trouvees[0][1]))
        noms = sorted({s.nom for _, s in trouvees})
        if not molecules:
            exemple = next(s for _, s in trouvees if s.nom == noms[0])
            composition = f" ({', '.join(exemple.substances)})" if exemple.substances else ""
            raise HorsPerimetre(f"« {nom} » ({noms[0]}{composition}) est un médicament hors du périmètre : "
                                + HORS_PERIMETRE)
        return self._resolution(nom, molecules, "specialite", specialites=noms[:NB_EXEMPLES],
                                sources=sorted({s.source for _, s in trouvees}))

    def _une_substance(self, saisie: str) -> str | None:
        return DCI_EXACTES.get(saisie) or self.substance_thesaurus(saisie)

    def resoudre(self, nom: str) -> Resolution:
        saisie = normaliser_nom(nom or "").strip(" ,;.:")
        if not saisie:
            raise NomInconnu("Nom de médicament vide.")
        if saisie in DCI_EXACTES:
            return self._resolution(nom, [DCI_EXACTES[saisie]], "dci")
        if (k := self.substance_thesaurus(saisie)) is not None:
            return self._resolution(nom, [k], "thesaurus")
        if (r := self._par_specialite(nom, saisie)) is not None:
            return r
        parties = [p for p in _SEPARATEURS.split(saisie) if p]
        if len(parties) > 1 and all(self._une_substance(p) for p in parties):
            return self._resolution(nom, [self._une_substance(p) for p in parties], "association")
        if saisie in self._substances or any(re.search(rf"\b{re.escape(saisie)}\b", s) for s in self._substances):
            if molecules := cibles_de(saisie) or cibles_de(a_l_endroit(saisie)):
                return self._resolution(nom, molecules, "substance")
            raise HorsPerimetre(f"« {nom} » est une substance hors du périmètre : " + HORS_PERIMETRE)
        raise NomInconnu(f"Médicament « {nom} » inconnu : ce n'est ni une substance active ni un nom de spécialité "
                         "connu (base publique ANSM, corpus, thésaurus ANSM). Vérifiez l'orthographe ou donnez "
                         "la DCI.")


# ---------------------------------------------------------------------------------------- sources
def specialites_corpus(payloads: Iterable[dict]) -> list[Specialite]:
    """Spécialités du corpus indexé (noms ANSM et EMA, dont les noms anglais : « Eliquis »)."""
    vues = {}
    for p in payloads:
        vues.setdefault(p["drug_name"], tuple(normaliser_nom(s) for s in (p.get("dci") or "").split("/")
                                              if s.strip()))
    return [Specialite(nom, substances, "corpus") for nom, substances in vues.items()]


@lru_cache(maxsize=2)
def specialites_bdpm(dossier: Path = SOURCES_ANSM) -> tuple[Specialite, ...]:
    """Toutes les spécialités de la base publique ANSM, avec leurs substances actives et fractions thérapeutiques."""
    import pandas as pd

    spec = pd.read_csv(dossier / "CIS_bdpm.txt", sep="\t", header=None, encoding="latin-1", dtype=str)
    compo = pd.read_csv(dossier / "CIS_COMPO_bdpm.txt", sep="\t", header=None, encoding="latin-1", dtype=str)
    compo = compo[compo[6].isin(["SA", "FT"])]
    substances = compo.groupby(0)[3].apply(lambda s: tuple(sorted({normaliser_nom(x) for x in s if isinstance(x, str)})))
    return tuple(Specialite(nom, substances.get(cis, ()), "ANSM BDPM")
                 for cis, nom in zip(spec[0], spec[1], strict=True) if isinstance(nom, str))


CHARGEURS: dict[str, Callable[[], Iterable[Specialite]]] = {
    "ANSM BDPM": specialites_bdpm,
    # "DPM Tunisie": specialites_dpm_tunisie,   (liste_amm.xls : colonnes « Nom » et « DCI »)
}


def charger_repertoire(payloads: Iterable[dict] | None = None, sources: Iterable[str] = tuple(CHARGEURS),
                       index_thesaurus: Iterable[str] = ()) -> Repertoire:
    """Répertoire des noms : spécialités du corpus (si payloads) + sources externes (fichiers absents ignorés)
    + substances de l'index du thésaurus."""
    specialites = specialites_corpus(payloads) if payloads is not None else []
    for source in sources:
        try:
            specialites.extend(CHARGEURS[source]())
        except FileNotFoundError:
            continue
    return Repertoire(specialites, index_thesaurus)
