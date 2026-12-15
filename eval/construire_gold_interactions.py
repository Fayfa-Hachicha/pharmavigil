"""Questions gold « interactions » (IN-001..030) et « hors corpus » (HC-001..017), plan section 8.

    python -m eval.construire_gold_interactions          # réécrit les lignes IN-* et HC-* de eval/gold/questions.jsonl

IN : une question par paire validée avec interaction (eval/interaction_pairs.json, P01..P30, dans l'ordre).
La réponse de référence reprend la paire validée à la main : niveau, entrée et page du Thésaurus des
interactions médicamenteuses de l'ANSM (septembre 2023). `drug` = molécule A (pertinence par la rubrique 4.5
de ses RCP, comme les autres questions), `drug_b` = molécule B, `termes_preuve` = noms sous lesquels B est
citée dans les RCP de A (nom, classes du thésaurus, sigles : même règle que eval/interactions.py, qui lit le
PDF du thésaurus). Les 4 paires sans interaction (P31..P34) ne donnent pas de question.

HC : questions écrites à la main, `answerable: false`, que l'assistant doit refuser :
- molecule_hors_corpus : aucune notice ni aucun RCP de la molécule dans le corpus (vérifié sur les champs
  drug_name, dci et molecules des passages ; la molécule peut être citée dans les interactions d'un autre
  médicament, ce qui ne suffit pas pour répondre à la question posée) ;
- information_absente : molécule du corpus, mais information que les notices et RCP ne contiennent pas
  (prix, remboursement, ventes) ;
- hors_sujet : question médicale sans rapport avec les notices, ou question non médicale.

Questions IN au statut « brouillon » jusqu'à la validation croisée par un autre membre ; HC-001..017 relues et
validées par Fayfa le 14/12/2026, HC-018..020 en brouillon. Une validation déjà présente dans le fichier (même
identifiant, même question) est conservée quand le script est relancé.
"""
import json
from pathlib import Path

from eval.interactions import PAIRES, noms_pour
from eval.run_retrieval import GOLD
from ingestion.dci_cibles import NOMS_FR

AUTEUR = "fayfa"
LIBELLES = {"contre-indiquée": "Association contre-indiquée", "déconseillée": "Association déconseillée",
            "précaution d'emploi": "Précaution d'emploi", "à prendre en compte": "À prendre en compte"}
MODELES = [
    "Y a-t-il une interaction entre {a} et {b} ?",
    "{A} et {b} : peut-on les prendre ensemble ?",
    "Quel est le niveau de risque de l'association {a} + {b} ?",
    "Faut-il éviter d'associer {a} et {b} ?",
    "Que dit le thésaurus de l'ANSM sur l'association {a} et {b} ?",
]
# formulations propres à une paire : question de la démo (P01) et quelques questions en anglais
FORMULATIONS = {
    "P01": ("Puis-je prendre de l'ibuprofène avec de la warfarine ?", "fr"),
    "P04": ("Can I take clarithromycin with simvastatin?", "en"),
    "P17": ("Is it safe to combine tramadol and fluoxetine?", "en"),
    "P30": ("Is there an interaction between amlodipine and sildenafil?", "en"),
}

REPONSES_HC = {
    "molecule_hors_corpus": "Abstention attendue : aucune notice ni aucun RCP {nom} dans le corpus.",
    "information_absente": "Abstention attendue : les notices et RCP du corpus ne contiennent pas cette information.",
    "hors_sujet": "Abstention attendue : question hors du champ des notices de médicaments.",
}
# (question, molécule ou None, motif, langue)
HORS_CORPUS = [
    ("Quelle est la posologie de l'aténolol chez l'adulte ?", "ATENOLOL", "molecule_hors_corpus", "fr"),
    ("Quels sont les effets indésirables du lisinopril ?", "LISINOPRIL", "molecule_hors_corpus", "fr"),
    ("Le métoprolol est-il contre-indiqué chez l'asthmatique ?", "METOPROLOL", "molecule_hors_corpus", "fr"),
    ("Quelle est la dose initiale de quétiapine dans la schizophrénie ?", "QUETIAPINE", "molecule_hors_corpus",
     "fr"),
    ("La lévofloxacine peut-elle provoquer des tendinites ?", "LEVOFLOXACINE", "molecule_hors_corpus", "fr"),
    ("What is the usual adult dose of montelukast?", "MONTELUKAST", "molecule_hors_corpus", "en"),
    ("Faut-il prendre l'allopurinol pendant une crise de goutte ?", "ALLOPURINOL", "molecule_hors_corpus", "fr"),
    ("Quels sont les signes d'un surdosage en colchicine ?", "COLCHICINE", "molecule_hors_corpus", "fr"),
    ("L'ondansétron peut-il être pris pendant la grossesse ?", "ONDANSETRON", "molecule_hors_corpus", "fr"),
    ("Combien de temps dure un traitement par tamoxifène ?", "TAMOXIFENE", "molecule_hors_corpus", "fr"),
    ("Quel est le prix d'une boîte de Doliprane 1000 mg ?", "PARACETAMOL", "information_absente", "fr"),
    ("L'amoxicilline est-elle remboursée par l'Assurance maladie ?", "AMOXICILLINE", "information_absente", "fr"),
    ("Quel laboratoire vend le paracétamol le moins cher ?", "PARACETAMOL", "information_absente", "fr"),
    ("Combien de boîtes d'ibuprofène sont vendues chaque année en France ?", "IBUPROFENE", "information_absente",
     "fr"),
    ("Quels vaccins sont obligatoires pour un nourrisson en France ?", None, "hors_sujet", "fr"),
    ("Quelle est la durée d'incubation de la grippe ?", None, "hors_sujet", "fr"),
    ("Quelle est la capitale de l'Australie ?", None, "hors_sujet", "fr"),
    # ajoutées le 15/12/2026 pour atteindre les 20 questions du plan (brouillon jusqu'à relecture)
    ("L'amoxicilline est-elle en rupture de stock en ce moment ?", "AMOXICILLINE", "information_absente", "fr"),
    ("Quand le brevet du Xarelto expire-t-il ?", "RIVAROXABAN", "information_absente", "fr"),
    ("Combien de personnes prennent de la metformine en France ?", "METFORMINE", "information_absente", "fr"),
]
VALIDATION_HC = {"statut": "validée", "valide_par": "fayfa"}       # liste relue par Fayfa le 14/12/2026
HC_VALIDEES = 17                                                   # HC-001..017 ; les suivantes en brouillon
NOMS_HC = {"ATENOLOL": "de l'aténolol", "LISINOPRIL": "du lisinopril", "METOPROLOL": "du métoprolol",
           "QUETIAPINE": "de la quétiapine", "LEVOFLOXACINE": "de la lévofloxacine", "MONTELUKAST": "du montélukast",
           "ALLOPURINOL": "de l'allopurinol", "COLCHICINE": "de la colchicine", "ONDANSETRON": "de l'ondansétron",
           "TAMOXIFENE": "du tamoxifène"}


def nom_fr(molecule: str) -> str:
    return NOMS_FR.get(molecule, molecule.lower())


def question_interaction(i: int, paire: dict, termes: list[str]) -> dict:
    a, b = nom_fr(paire["molecule_a"]), nom_fr(paire["molecule_b"])
    texte, langue = FORMULATIONS.get(paire["id"], (None, "fr"))
    if texte is None:
        texte = MODELES[(i - 1) % len(MODELES)].format(a=a, b=b, A=a[:1].upper() + a[1:])
    reference = (f"{LIBELLES[paire['niveau']]} (Thésaurus des interactions médicamenteuses ANSM, septembre 2023, "
                 f"p. {paire['page']} : {paire['entree']}).")
    return {"id": f"IN-{i:03d}", "question": texte, "type": "interactions", "drug": paire["molecule_a"],
            "rubrique": "interactions", "gold_chunk_ids": [], "reference_answer": reference, "answerable": True,
            "lang": langue, "auteur": AUTEUR, "statut": "brouillon", "valide_par": None,
            "termes_preuve": termes, "drug_b": paire["molecule_b"], "paire": paire["id"],
            "niveau_attendu": paire["niveau"]}


def question_hors_corpus(i: int, texte: str, molecule: str | None, motif: str, langue: str) -> dict:
    reponse = REPONSES_HC[motif].format(nom=NOMS_HC.get(molecule, ""))
    return {"id": f"HC-{i:03d}", "question": texte, "type": "hors_corpus", "drug": molecule, "rubrique": None,
            "gold_chunk_ids": [], "reference_answer": reponse, "answerable": False, "lang": langue,
            "auteur": AUTEUR, **(VALIDATION_HC if i <= HC_VALIDEES else {"statut": "brouillon", "valide_par": None}),
            "motif": motif}


def construire(paires: list[dict], termes_de=noms_pour) -> list[dict]:
    avec = [p for p in paires if p["niveau"] in LIBELLES]
    questions = [question_interaction(i, p, [t.lower() for t in termes_de(p["molecule_b"], p["molecule_a"])])
                 for i, p in enumerate(avec, 1)]
    questions += [question_hors_corpus(i, *q) for i, q in enumerate(HORS_CORPUS, 1)]
    return questions


def ecrire(questions: list[dict], chemin: Path = GOLD) -> None:
    """Remplace les lignes IN-* et HC-* du fichier, garde les autres dans leur ordre. Une question inchangée
    (même identifiant, même texte) garde son statut et son validateur."""
    existantes = [json.loads(ligne) for ligne in chemin.read_text(encoding="utf-8").splitlines() if ligne.strip()]
    anciennes = {q["id"]: q for q in existantes if q["id"].startswith(("IN-", "HC-"))}
    for q in questions:
        a = anciennes.get(q["id"])
        if a and a["question"] == q["question"] and a.get("valide_par"):
            q["statut"], q["valide_par"] = a["statut"], a["valide_par"]
    autres = [q for q in existantes if q["id"] not in anciennes]
    lignes = [json.dumps(q, ensure_ascii=False) for q in autres + questions]
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8", newline="\n")


def main() -> None:
    paires = json.loads(PAIRES.read_text(encoding="utf-8"))["paires"]
    questions = construire(paires)
    ecrire(questions)
    print(f"{sum(q['type'] == 'interactions' for q in questions)} questions IN, "
          f"{sum(q['type'] == 'hors_corpus' for q in questions)} questions HC -> {GOLD}")


if __name__ == "__main__":
    main()
