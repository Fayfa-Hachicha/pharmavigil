"""Liste des molécules du corpus PharmaVigil.

Clé  : nom français SANS accents, tel qu'il apparaît dans CIS_COMPO_bdpm.txt (recherche par sous-chaîne).
Valeur : nom anglais utilisé par SIDER (drug_names.tsv) et DDInter (Drug_A / Drug_B).
"""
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
    "OMEPRAZOLE": "omeprazole",          # attrape aussi ESOMEPRAZOLE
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
    "VALPRO": "valproate",               # acide valproïque / valproate de sodium
    # Respiratoire, allergie, urologie
    "SALBUTAMOL": "salbutamol",
    "CETIRIZINE": "cetirizine",
    "DESLORATADINE": "desloratadine",
    "SILDENAFIL": "sildenafil",
}
