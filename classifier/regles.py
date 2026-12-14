"""Gravité d'un effet indésirable par règles de mots-clés : baseline du classifieur fine-tuné.

Trois classes, comme le jeu d'annotation (plan, section 9) :
- « grave »  : peut engager le pronostic vital ou impose l'arrêt du traitement / une prise en charge urgente
               (anaphylaxie, réactions cutanées graves, agranulocytose, insuffisance hépatique, convulsions…) ;
- « modéré » : demande en général un avis médical (anomalies biologiques, éruption, troubles du rythme…) ;
- « bénin »  : gênant mais sans danger (nausées, céphalées, somnolence…).
Un effet qu'aucune règle ne reconnaît est « non classé » (jamais deviné).

Les règles portent sur le libellé normalisé (minuscules, sans accents). Un qualificatif explicite
(« grave », « sévère », « fatal », « pronostic vital ») rend l'effet grave quel que soit le reste.
L'ordre compte : grave, puis modéré, puis bénin (« hépatite » est grave même si « nausées » apparaît).
"""
import re
from typing import Literal

from unidecode import unidecode

Gravite = Literal["grave", "modéré", "bénin", "non classé"]
GRAVITES: tuple[Gravite, ...] = ("grave", "modéré", "bénin", "non classé")
RANG_GRAVITE = {g: i for i, g in enumerate(GRAVITES)}   # tri : grave d'abord

QUALIFICATIFS_GRAVES = [
    r"grave", r"graves", r"severe", r"severes", r"fatal", r"fatale", r"mortel", r"mortelle", r"letal",
    r"pronostic vital", r"potentiellement mortel", r"engager le pronostic", r"life[- ]threatening", r"serious",
]

GRAVE = [
    r"anaphyla\w*", r"choc", r"angio-?\s?oedeme", r"angioedeme", r"oedeme de quincke", r"quincke",
    r"stevens[- ]johnson", r"lyell", r"necrolyse", r"dress", r"pustulose exanthematique",
    r"erytheme polymorphe", r"agranulocytose", r"pancytopenie", r"aplasie", r"anemie hemolytique",
    r"hemorragi\w*", r"saignements? (digestifs?|graves?|intracranien\w*)", r"hematemese", r"melena",
    r"hepatite\w*", r"insuffisance hepatique", r"hepatique fulminante", r"necrose hepatique",
    r"pancreatite", r"insuffisance renale", r"necrose tubulaire", r"nephrite",
    r"convulsions?", r"crises? convulsives?", r"epilep\w*", r"coma", r"arret cardiaque",
    r"torsades? de pointes?", r"fibrillation ventriculaire", r"tachycardie ventriculaire",
    r"allongement (de l'intervalle )?qt", r"infarctus", r"accident vasculaire", r"avc",
    r"embolie\w*", r"thrombose\w*", r"thrombo-?embol\w*", r"colite pseudo-?membraneuse",
    r"perforation\w*", r"ulcere\w*", r"bronchospasme", r"oedeme pulmonaire", r"depression respiratoire",
    r"acidose\w*", r"rhabdomyolyse", r"syndrome serotoninergique", r"syndrome malin",
    r"idees? suicidaires?", r"suicid\w*", r"hypoglycemie severe", r"meningite", r"septi\w*",
    r"reactions? cutanees? graves?", r"syndrome de reye", r"insuffisance cardiaque",
]

MODERE = [
    r"thrombopenie", r"thrombocytopenie", r"leucopenie", r"neutropenie", r"anemie", r"eosinophilie",
    r"purpura", r"eruption\w*", r"rash", r"urticaire", r"erytheme\w*", r"photosensibili\w*",
    r"hypersensibilite", r"reactions? allergiques?", r"allergie\w*", r"oedeme\w*",
    r"hypotension", r"hypertension", r"tachycardie", r"bradycardie", r"palpitations?", r"arythmie\w*",
    r"syncope", r"malaise", r"confusion", r"hallucinations?", r"agitation", r"depression", r"anxiete",
    r"insomnie", r"convulsion", r"tremblements?", r"vertiges?", r"troubles? de la vision", r"vision trouble",
    r"acouphenes?", r"ictere", r"jaunisse", r"cholestase", r"(augmentation|elevation) des (enzymes|transaminases)\w*",
    r"transaminases", r"enzymes hepatiques", r"bilan hepatique", r"hyperkaliemie", r"hyponatremie",
    r"hypokaliemie", r"hypoglycemie", r"hyperglycemie", r"candidose\w*", r"mycose\w*", r"infections?",
    r"dyspnee", r"toux", r"rectorragie", r"saignements?", r"ecchymose\w*", r"hematome\w*",
    r"crampes?", r"myalgie\w*", r"arthralgie\w*", r"neuropathie\w*", r"paresthesie\w*",
    r"alopecie", r"dysfonction erectile", r"gynecomastie", r"troubles? du gout",
]

BENIN = [
    r"nausees?", r"vomissements?", r"diarrhees?", r"constipation", r"douleurs? abdominales?",
    r"maux de ventre", r"dyspepsie", r"flatulences?", r"ballonnements?", r"bouche seche", r"secheresse buccale",
    r"cephalees?", r"maux de tete", r"somnolence", r"fatigue", r"asthenie", r"etourdissements?",
    r"prurit", r"demangeaisons?", r"rougeur\w*", r"bouffees? de chaleur", r"sueurs?", r"transpiration",
    r"appetit", r"anorexie", r"dysgueusie", r"gout metallique", r"nervosite", r"irritabilite",
    r"rhinite", r"congestion nasale", r"pharyngite", r"douleur au point d'injection",
    r"reactions? au (site|point) d'injection", r"gene gastrique", r"brulures? d'estomac", r"aigreurs?",
]


def _motif(termes: list[str]) -> re.Pattern:
    return re.compile(r"\b(?:" + "|".join(termes) + r")\b")


_QUALIFICATIF = _motif(QUALIFICATIFS_GRAVES)
_REGLES: list[tuple[Gravite, re.Pattern]] = [("grave", _motif(GRAVE)), ("modéré", _motif(MODERE)),
                                             ("bénin", _motif(BENIN))]


def normaliser(texte: str) -> str:
    texte = unidecode(texte.replace("œ", "oe").replace("Œ", "Oe").replace("’", "'")).lower()
    return " ".join(texte.split())


def gravite_par_regles(effet: str) -> Gravite:
    """Classe un libellé d'effet indésirable (« Choc anaphylactique » -> « grave »)."""
    texte = normaliser(effet)
    if _QUALIFICATIF.search(texte):
        return "grave"
    for gravite, motif in _REGLES:
        if motif.search(texte):
            return gravite
    return "non classé"
