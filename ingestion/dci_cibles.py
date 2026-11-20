"""Liste des molécules du corpus PharmaVigil.

Clé  : nom français SANS accents, tel qu'il apparaît dans CIS_COMPO_bdpm.txt.
Valeur : nom anglais utilisé par SIDER (drug_names.tsv) et DDInter (Drug_A / Drug_B).
NOMS_FR : nom français avec accents, en minuscules, pour chaque clé (« PARACETAMOL » -> « paracétamol »).

La recherche se fait par MOT ENTIER (`cibles_de`) : « MORPHINE » trouve « SULFATE DE MORPHINE » mais
pas « ETHYLMORPHINE » ni « APOMORPHINE », qui sont d'autres molécules. Quand une même substance
s'écrit de plusieurs façons, les autres écritures sont dans SYNONYMES.
"""
import re

DCI_CIBLES = {
    # Antalgiques, anti-inflammatoires
    "PARACETAMOL": "acetaminophen",
    "IBUPROFENE": "ibuprofen",
    "KETOPROFENE": "ketoprofen",
    "DICLOFENAC": "diclofenac",
    "NAPROXENE": "naproxen",
    "ACIDE ACETYLSALICYLIQUE": "aspirin",
    "CODEINE": "codeine",
    "TRAMADOL": "tramadol",
    "MORPHINE": "morphine",
    # Anti-infectieux
    "AMOXICILLINE": "amoxicillin",
    "CLARITHROMYCINE": "clarithromycin",
    "AZITHROMYCINE": "azithromycin",
    "CIPROFLOXACINE": "ciprofloxacin",
    "DOXYCYCLINE": "doxycycline",
    "METRONIDAZOLE": "metronidazole",
    "SULFAMETHOXAZOLE": "sulfamethoxazole",
    "FLUCONAZOLE": "fluconazole",
    # Anticoagulants, antiagrégants
    "WARFARINE": "warfarin",
    "ACENOCOUMAROL": "acenocoumarol",
    "FLUINDIONE": "fluindione",
    "APIXABAN": "apixaban",
    "RIVAROXABAN": "rivaroxaban",
    "DABIGATRAN": "dabigatran",
    "EDOXABAN": "edoxaban",
    "CLOPIDOGREL": "clopidogrel",
    # Cardiovasculaire
    "AMLODIPINE": "amlodipine",
    "BISOPROLOL": "bisoprolol",
    "RAMIPRIL": "ramipril",
    "PERINDOPRIL": "perindopril",
    "LOSARTAN": "losartan",
    "VALSARTAN": "valsartan",
    "HYDROCHLOROTHIAZIDE": "hydrochlorothiazide",
    "FUROSEMIDE": "furosemide",
    "SPIRONOLACTONE": "spironolactone",
    "AMIODARONE": "amiodarone",
    "DIGOXINE": "digoxin",
    "ATORVASTATINE": "atorvastatin",
    "SIMVASTATINE": "simvastatin",
    "ROSUVASTATINE": "rosuvastatin",
    # Diabète
    "METFORMINE": "metformin",
    "GLICLAZIDE": "gliclazide",
    "SITAGLIPTINE": "sitagliptin",
    "DAPAGLIFLOZINE": "dapagliflozin",
    "EMPAGLIFLOZINE": "empagliflozin",
    "SEMAGLUTIDE": "semaglutide",
    # Digestif
    "OMEPRAZOLE": "omeprazole",
    "ESOMEPRAZOLE": "esomeprazole",
    "PANTOPRAZOLE": "pantoprazole",
    "METOCLOPRAMIDE": "metoclopramide",
    "DOMPERIDONE": "domperidone",
    # Endocrinologie
    "LEVOTHYROXINE": "thyroxine",        # nom SIDER
    "PREDNISOLONE": "prednisolone",
    # Psychiatrie, neurologie
    "SERTRALINE": "sertraline",
    "PAROXETINE": "paroxetine",
    "FLUOXETINE": "fluoxetine",
    "ESCITALOPRAM": "escitalopram",
    "ALPRAZOLAM": "alprazolam",
    "ZOLPIDEM": "zolpidem",
    "CARBAMAZEPINE": "carbamazepine",
    "VALPROATE": "valproate",            # + acide valproïque, divalproate (voir SYNONYMES)
    # Respiratoire, allergie, urologie
    "SALBUTAMOL": "salbutamol",
    "CETIRIZINE": "cetirizine",
    "DESLORATADINE": "desloratadine",
    "SILDENAFIL": "sildenafil",
}

# Nom français avec accents, en minuscules (en-tête d'embedding, affichage)
NOMS_FR = {
    "PARACETAMOL": "paracétamol", "IBUPROFENE": "ibuprofène", "KETOPROFENE": "kétoprofène",
    "DICLOFENAC": "diclofénac", "NAPROXENE": "naproxène", "ACIDE ACETYLSALICYLIQUE": "acide acétylsalicylique",
    "CODEINE": "codéine", "TRAMADOL": "tramadol", "MORPHINE": "morphine",
    "AMOXICILLINE": "amoxicilline", "CLARITHROMYCINE": "clarithromycine", "AZITHROMYCINE": "azithromycine",
    "CIPROFLOXACINE": "ciprofloxacine", "DOXYCYCLINE": "doxycycline", "METRONIDAZOLE": "métronidazole",
    "SULFAMETHOXAZOLE": "sulfaméthoxazole", "FLUCONAZOLE": "fluconazole",
    "WARFARINE": "warfarine", "ACENOCOUMAROL": "acénocoumarol", "FLUINDIONE": "fluindione",
    "APIXABAN": "apixaban", "RIVAROXABAN": "rivaroxaban", "DABIGATRAN": "dabigatran", "EDOXABAN": "édoxaban",
    "CLOPIDOGREL": "clopidogrel",
    "AMLODIPINE": "amlodipine", "BISOPROLOL": "bisoprolol", "RAMIPRIL": "ramipril", "PERINDOPRIL": "périndopril",
    "LOSARTAN": "losartan", "VALSARTAN": "valsartan", "HYDROCHLOROTHIAZIDE": "hydrochlorothiazide",
    "FUROSEMIDE": "furosémide", "SPIRONOLACTONE": "spironolactone", "AMIODARONE": "amiodarone",
    "DIGOXINE": "digoxine", "ATORVASTATINE": "atorvastatine", "SIMVASTATINE": "simvastatine",
    "ROSUVASTATINE": "rosuvastatine",
    "METFORMINE": "metformine", "GLICLAZIDE": "gliclazide", "SITAGLIPTINE": "sitagliptine",
    "DAPAGLIFLOZINE": "dapagliflozine", "EMPAGLIFLOZINE": "empagliflozine", "SEMAGLUTIDE": "sémaglutide",
    "OMEPRAZOLE": "oméprazole", "ESOMEPRAZOLE": "ésoméprazole", "PANTOPRAZOLE": "pantoprazole",
    "METOCLOPRAMIDE": "métoclopramide", "DOMPERIDONE": "dompéridone",
    "LEVOTHYROXINE": "lévothyroxine", "PREDNISOLONE": "prednisolone",
    "SERTRALINE": "sertraline", "PAROXETINE": "paroxétine", "FLUOXETINE": "fluoxétine",
    "ESCITALOPRAM": "escitalopram", "ALPRAZOLAM": "alprazolam", "ZOLPIDEM": "zolpidem",
    "CARBAMAZEPINE": "carbamazépine", "VALPROATE": "valproate",
    "SALBUTAMOL": "salbutamol", "CETIRIZINE": "cétirizine", "DESLORATADINE": "desloratadine",
    "SILDENAFIL": "sildénafil",
}

# Autres écritures d'une même substance active, rattachées à la clé de DCI_CIBLES
SYNONYMES = {
    "VALPROATE": ["ACIDE VALPROIQUE", "DIVALPROATE"],
}

_MOTIFS = {
    cle: re.compile(r"\b(?:" + "|".join(re.escape(n) for n in [cle, *SYNONYMES.get(cle, [])]) + r")\b")
    for cle in DCI_CIBLES
}


def cibles_de(dci: str) -> list[str]:
    """Clés de DCI_CIBLES présentes comme mots entiers dans une DCI (majuscules, sans accents)."""
    return [cle for cle, motif in _MOTIFS.items() if motif.search(dci)]
