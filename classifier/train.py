"""Entraînement du classifieur de gravité (plan, section 9) et comparaison aux baselines.

    python -m classifier.train                          # étiquettes : colonne `gravite` (annotation manuelle)
    python -m classifier.train --etiquettes gravite_llm_ref  # annotation automatique (en attendant la relecture humaine)
    python -m classifier.train --etiquettes gravite_llm # essai du pipeline sur les suggestions du LLM
    python -m classifier.train --epoques 8 --modele almanach/camembert-bio-base

Données : classifier/data/effets_a_annoter.csv ; seules les lignes étiquetées grave / modéré / bénin servent
(« écarter » et les lignes vides sont retirées). Découpage stratifié par classe, graine fixe : 70 %
entraînement, 15 % validation (choix de la meilleure époque sur le F1 macro), 15 % test.

Modèle : DistilCamemBERT (cmarkea/distilcamembert-base) + couche de classification à 3 classes, entrée
« libellé de l'effet » (+ classe de système d'organes en second segment), 64 tokens au plus. Entropie croisée
pondérée par l'inverse de la fréquence des classes : « grave », la classe critique, est minoritaire.

Comparés sur le même jeu de test : règles de mots-clés (classifier/regles.py), LLM zero-shot (colonne
`gravite_llm`), modèle fine-tuné. Métriques : F1 macro, rappel sur « grave », matrice de confusion.

Sorties : classifier/model/ (poids + tokenizer + metriques.json, non versionné) et, avec les étiquettes
de référence (`gravite` humaine, ou `gravite_llm_ref`), eval/results/classifier_<date>_<commit>.json (+ .csv) au
format de la page Benchmarks ; le champ meta.etiquettes dit lesquelles. Avec
`--etiquettes gravite_llm` rien n'est écrit dans eval/results/ : le score mesure l'accord avec le LLM, pas
la qualité du classifieur.
"""
import argparse
import csv
import json
import random
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from classifier.metriques import CLASSES, matrice_confusion, rapport
from classifier.preannoter import lire
from classifier.regles import gravite_par_regles

RACINE = Path(__file__).resolve().parents[1]
DONNEES = RACINE / "classifier" / "data" / "effets_a_annoter.csv"
MODELE_SORTIE = RACINE / "classifier" / "model"
RESULTATS = RACINE / "eval" / "results"
MODELE_BASE = "cmarkea/distilcamembert-base"
MAX_TOKENS = 64
# colonnes d'étiquettes qui servent de référence (écrites dans eval/results/, modèle accepté par predire.py)
ETIQUETTES_REFERENCE = ("gravite", "gravite_llm_ref")


def exemples_etiquetes(lignes: list[dict], colonne: str = "gravite") -> list[dict]:
    """Lignes dont l'étiquette est l'une des trois classes (casse et espaces ignorés)."""
    exemples = []
    for ligne in lignes:
        etiquette = (ligne.get(colonne) or "").strip().lower()
        if etiquette in CLASSES:
            exemples.append({**ligne, "etiquette": etiquette})
    return exemples


def decouper(exemples: list[dict], graine: int = 0, parts: tuple[float, float] = (0.70, 0.15)
             ) -> tuple[list[dict], list[dict], list[dict]]:
    """(entraînement, validation, test), stratifié par classe et déterministe."""
    alea = random.Random(graine)
    par_classe = defaultdict(list)
    for ex in exemples:
        par_classe[ex["etiquette"]].append(ex)
    lots: tuple[list[dict], list[dict], list[dict]] = ([], [], [])
    for classe in CLASSES:
        groupe = par_classe.get(classe, [])
        alea.shuffle(groupe)
        a, b = round(len(groupe) * parts[0]), round(len(groupe) * (parts[0] + parts[1]))
        for lot, morceau in zip(lots, (groupe[:a], groupe[a:b], groupe[b:]), strict=True):
            lot.extend(morceau)
    for lot in lots:
        alea.shuffle(lot)
    return lots


def poids_des_classes(exemples: list[dict]) -> list[float]:
    """Inverse de la fréquence, normalisé pour une moyenne de 1 sur les exemples."""
    compte = Counter(ex["etiquette"] for ex in exemples)
    return [len(exemples) / (len(CLASSES) * max(compte[c], 1)) for c in CLASSES]


def segments(ex: dict) -> tuple[str, str | None]:
    return ex["effet"], (ex.get("classe_organe") or None)


class Classifieur:
    """Modèle fine-tuné chargé depuis un dossier : `predire(exemples)` renvoie une classe par exemple."""

    def __init__(self, dossier: Path | str = MODELE_SORTIE, device: str | None = None):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.torch = torch
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.tokenizer = AutoTokenizer.from_pretrained(dossier)
        self.modele = AutoModelForSequenceClassification.from_pretrained(dossier).to(self.device).eval()

    def predire(self, exemples: list[dict], taille_lot: int = 64) -> list[str]:
        return predire(self.modele, self.tokenizer, exemples, self.device, taille_lot)


def _lot(tokenizer, exemples: list[dict], device: str):
    premiers, seconds = zip(*(segments(ex) for ex in exemples), strict=True)
    paires = None if all(s is None for s in seconds) else [s or "" for s in seconds]
    return tokenizer(list(premiers), paires, truncation=True, max_length=MAX_TOKENS, padding=True,
                     return_tensors="pt").to(device)


def predire(modele, tokenizer, exemples: list[dict], device: str, taille_lot: int = 64) -> list[str]:
    import torch

    modele.eval()
    classes = []
    with torch.no_grad():
        for debut in range(0, len(exemples), taille_lot):
            logits = modele(**_lot(tokenizer, exemples[debut:debut + taille_lot], device)).logits
            classes += [CLASSES[i] for i in logits.argmax(dim=-1).tolist()]
    return classes


def entrainer(train: list[dict], val: list[dict], modele_base: str = MODELE_BASE, epoques: int = 6,
              taux: float = 5e-5, taille_lot: int = 16, graine: int = 0, sortie: Path = MODELE_SORTIE,
              tokenizer_source: str | None = None) -> dict:
    """Fine-tuning ; garde dans `sortie` les poids de la meilleure époque (F1 macro de validation).

    `tokenizer_source` : dossier contenant le tokenizer.json du modèle de base, quand le tokenizer ne peut pas
    être lu depuis le modèle (sentencepiece indisponible, par exemple bloqué par une stratégie Windows)."""
    import torch
    from transformers import (
        AutoModelForSequenceClassification,
        AutoTokenizer,
        get_linear_schedule_with_warmup,
    )

    torch.manual_seed(graine)
    alea = random.Random(graine)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(tokenizer_source or modele_base)
    modele = AutoModelForSequenceClassification.from_pretrained(
        modele_base, num_labels=len(CLASSES), id2label=dict(enumerate(CLASSES)),
        label2id={c: i for i, c in enumerate(CLASSES)}).to(device)
    optimiseur = torch.optim.AdamW(modele.parameters(), lr=taux, weight_decay=0.01)
    pas_total = epoques * ((len(train) + taille_lot - 1) // taille_lot)
    planificateur = get_linear_schedule_with_warmup(optimiseur, int(0.1 * pas_total), pas_total)
    perte = torch.nn.CrossEntropyLoss(weight=torch.tensor(poids_des_classes(train), device=device))
    rang = {c: i for i, c in enumerate(CLASSES)}

    historique, meilleur = [], -1.0
    debut = time.perf_counter()
    for epoque in range(1, epoques + 1):
        modele.train()
        ordre = list(train)
        alea.shuffle(ordre)
        cumul = 0.0
        for i in range(0, len(ordre), taille_lot):
            lot = ordre[i:i + taille_lot]
            cibles = torch.tensor([rang[ex["etiquette"]] for ex in lot], device=device)
            valeur = perte(modele(**_lot(tokenizer, lot, device)).logits, cibles)
            valeur.backward()
            torch.nn.utils.clip_grad_norm_(modele.parameters(), 1.0)
            optimiseur.step()
            planificateur.step()
            optimiseur.zero_grad()
            cumul += valeur.item() * len(lot)
        m = rapport([ex["etiquette"] for ex in val], predire(modele, tokenizer, val, device))
        historique.append({"epoque": epoque, "perte": cumul / max(len(train), 1), "f1_macro_val": m["f1_macro"],
                           "rappel_grave_val": m["rappel_grave"]})
        print(f"époque {epoque} : perte {historique[-1]['perte']:.3f}  F1 macro (val) {m['f1_macro']:.3f}  "
              f"rappel grave (val) {m['rappel_grave']:.3f}")
        if m["f1_macro"] > meilleur:
            meilleur = m["f1_macro"]
            sortie.mkdir(parents=True, exist_ok=True)
            modele.save_pretrained(sortie)
            tokenizer.save_pretrained(sortie)
    return {"historique": historique, "duree_s": round(time.perf_counter() - debut, 1), "device": device,
            "meilleure_f1_macro_val": meilleur}


def comparer(test: list[dict], predictions: dict[str, list[str]]) -> dict:
    """{"configs": {nom: {"moyennes": métriques, "matrice_confusion": …}}} sur le jeu de test."""
    vrais = [ex["etiquette"] for ex in test]
    return {"configs": {nom: {"moyennes": rapport(vrais, predits),
                              "matrice_confusion": {"classes": [*CLASSES, "hors classes"],
                                                    "lignes": matrice_confusion(vrais, predits)}}
                        for nom, predits in predictions.items()}}


def enregistrer(resultats: dict, meta: dict, dossier: Path = RESULTATS) -> Path:
    dossier.mkdir(parents=True, exist_ok=True)
    base = dossier / f"classifier_{datetime.now():%Y%m%d-%H%M}_{meta['commit']}"
    with open(base.with_suffix(".json"), "w", encoding="utf-8") as f:
        json.dump({"meta": meta, **resultats}, f, ensure_ascii=False, indent=2)
    with open(base.with_suffix(".csv"), "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.writer(f)
        colonnes = list(next(iter(resultats["configs"].values()))["moyennes"])
        ecrivain.writerow(["configuration", *colonnes])
        for nom, r in resultats["configs"].items():
            ecrivain.writerow([nom, *(round(r["moyennes"][c], 4) for c in colonnes)])
    return base.with_suffix(".json")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tuning du classifieur de gravité")
    parser.add_argument("--donnees", type=Path, default=DONNEES)
    parser.add_argument("--etiquettes", default="gravite", choices=[*ETIQUETTES_REFERENCE, "gravite_llm"])
    parser.add_argument("--modele", default=MODELE_BASE)
    parser.add_argument("--epoques", type=int, default=6)
    parser.add_argument("--taux", type=float, default=5e-5)
    parser.add_argument("--taille-lot", type=int, default=16)
    parser.add_argument("--graine", type=int, default=0)
    parser.add_argument("--sortie", type=Path, default=MODELE_SORTIE)
    parser.add_argument("--tokenizer", default=None,
                        help="dossier du tokenizer (tokenizer.json) du modèle de base, si sentencepiece est indisponible")
    args = parser.parse_args()

    from eval.run_retrieval import commit_courant

    exemples = exemples_etiquetes(lire(args.donnees), args.etiquettes)
    if len(exemples) < 30:
        raise SystemExit(f"{len(exemples)} lignes étiquetées dans la colonne « {args.etiquettes} » de "
                         f"{args.donnees.name} : annoter d'abord (ou --etiquettes gravite_llm_ref / gravite_llm)")
    train, val, test = decouper(exemples, args.graine)
    print(f"{len(exemples)} exemples ({dict(Counter(ex['etiquette'] for ex in exemples))}) : "
          f"{len(train)} entraînement, {len(val)} validation, {len(test)} test")

    suivi = entrainer(train, val, args.modele, args.epoques, args.taux, args.taille_lot, args.graine, args.sortie,
                      args.tokenizer)
    predictions = {"regles": [gravite_par_regles(ex["effet"]) for ex in test]}
    if args.etiquettes != "gravite_llm":
        predictions["llm_zero_shot"] = [ex["gravite_llm"] or "non classé" for ex in test]
    predictions["fine_tune"] = Classifieur(args.sortie).predire(test)
    # combinaison utilisée par l'application (classifier/predire.py) : « grave » des règles prioritaire
    predictions["fine_tune+regles"] = [r if r == "grave" else f
                                       for r, f in zip(predictions["regles"], predictions["fine_tune"], strict=True)]
    resultats = comparer(test, predictions)
    for nom, r in resultats["configs"].items():
        m = r["moyennes"]
        print(f"{nom:14} F1 macro {m['f1_macro']:.3f}  rappel grave {m['rappel_grave']:.3f}  "
              f"exactitude {m['exactitude']:.3f}")

    meta = {"date": datetime.now().isoformat(timespec="seconds"), "commit": commit_courant(),
            "modele": args.modele, "etiquettes": args.etiquettes, "nb_questions": len(test),
            "mode": "jeu de test", "exemples": {"entrainement": len(train), "validation": len(val), "test": len(test)},
            "classes": dict(Counter(ex["etiquette"] for ex in exemples)), "epoques": args.epoques,
            "taux_apprentissage": args.taux, "taille_lot": args.taille_lot, "graine": args.graine, **suivi}
    (args.sortie / "metriques.json").write_text(json.dumps({"meta": meta, **resultats}, ensure_ascii=False, indent=2),
                                                encoding="utf-8")
    if args.etiquettes in ETIQUETTES_REFERENCE:
        print(f"résultats : {enregistrer(resultats, meta).relative_to(RACINE)}")
    else:
        print(f"essai sur les suggestions du LLM : métriques dans {args.sortie / 'metriques.json'} seulement")


if __name__ == "__main__":
    main()
