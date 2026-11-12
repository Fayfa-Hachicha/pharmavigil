"""
Statistiques du corpus et figures de la data card.

Entrées : data/processed/chunks_ansm.jsonl, chunks_ema.jsonl (rubriques) et chunks_{section,512,1024}.jsonl
Sorties : docs/figures/passages_par_source.png, n_tokens_par_mode.png, passages_par_molecule.png
          docs/figures/stats_corpus.json (chiffres repris dans docs/data_card.md)
    python -m ingestion.stats_corpus
"""
import json
import statistics
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # pas d'affichage : on écrit des PNG
import matplotlib.pyplot as plt

from ingestion.dci_cibles import DCI_CIBLES, cibles_de
from ingestion.rechunk import LIMITES, est_vide
from ingestion.schema import lire_jsonl

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
FIGURES = ROOT / "docs" / "figures"

# Palette catégorielle de référence (mode clair), 3 premiers emplacements, validée ensemble
SURFACE, ENCRE, ENCRE_2, GRILLE = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]          # bleu, orange, aqua
COULEUR_SOURCE = {"ANSM": SERIES[0], "EMA": SERIES[1]}
TYPES = [("ANSM", "rcp"), ("ANSM", "notice"), ("EMA", "rcp"), ("EMA", "notice")]
LIBELLE_TYPE = {("ANSM", "rcp"): "ANSM\nRCP", ("ANSM", "notice"): "ANSM\nnotice",
                ("EMA", "rcp"): "EMA\nRCP", ("EMA", "notice"): "EMA\nnotice"}


def _style(ax, grille_axe="y"):
    """Axes discrets : pas de cadre haut/droite, grille légère derrière les marques."""
    ax.set_facecolor(SURFACE)
    for cote in ("top", "right"):
        ax.spines[cote].set_visible(False)
    for cote in ("left", "bottom"):
        ax.spines[cote].set_color(GRILLE)
    ax.tick_params(colors=ENCRE_2, labelsize=9)
    ax.grid(axis=grille_axe, color=GRILLE, linewidth=0.8)
    ax.set_axisbelow(True)


def _titre(fig, titre, sous_titre):
    """Titre et sous-titre à distance fixe du haut (en pouces), puis zone de tracé juste en dessous."""
    hauteur = fig.get_figheight()
    fig.text(0.01, 1 - 0.12 / hauteur, titre, ha="left", va="top", fontsize=13, color=ENCRE, fontweight="bold")
    fig.text(0.01, 1 - 0.42 / hauteur, sous_titre, ha="left", va="top", fontsize=9.5, color=ENCRE_2)
    fig.subplots_adjust(top=1 - 0.8 / hauteur)


def figure_passages_par_source(par_mode: dict, chemin: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 4.8), facecolor=SURFACE)
    largeur = 0.8 / len(par_mode)
    for i, (mode, chunks) in enumerate(par_mode.items()):
        compte = Counter((c.source, c.doc_type) for c in chunks)
        x = [k + (i - (len(par_mode) - 1) / 2) * largeur for k in range(len(TYPES))]
        ax.bar(x, [compte[t] for t in TYPES], width=largeur * 0.92, color=SERIES[i],
               label=f"mode {mode}", edgecolor=SURFACE, linewidth=1)
    ax.set_xticks(range(len(TYPES)), [LIBELLE_TYPE[t] for t in TYPES])
    ax.set_ylabel("passages", color=ENCRE_2, fontsize=9)
    _style(ax)
    ax.legend(frameon=False, fontsize=9, labelcolor=ENCRE_2, loc="upper right")
    _titre(fig, "Passages par source et type de document",
           "Après filtrage des « Sans objet » ; mode 1024 : rubriques voisines regroupées jusqu’à 1024 tokens")
    fig.subplots_adjust(left=0.09, right=0.98, bottom=0.14)
    fig.savefig(chemin, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def figure_n_tokens(par_mode: dict, chemin: Path) -> None:
    fig, ax = plt.subplots(figsize=(9, 4.8), facecolor=SURFACE)
    modes = list(par_mode)
    donnees = [[c.n_tokens for c in par_mode[m]] for m in modes]
    boites = ax.boxplot(donnees, orientation="horizontal", widths=0.5, patch_artist=True, whis=(5, 95),
                        flierprops={"marker": "o", "markersize": 2, "markerfacecolor": ENCRE_2,
                                    "markeredgecolor": "none", "alpha": 0.25},
                        medianprops={"color": ENCRE, "linewidth": 1.5},
                        whiskerprops={"color": ENCRE_2}, capprops={"color": ENCRE_2})
    for boite, couleur in zip(boites["boxes"], SERIES, strict=False):
        boite.set(facecolor=couleur, edgecolor=couleur, alpha=0.85)
    for k, mode in enumerate(modes, start=1):
        limite = LIMITES[mode]
        ax.plot([limite, limite], [k - 0.38, k + 0.38], color=ENCRE, linewidth=1, linestyle=(0, (3, 2)))
        med = int(statistics.median(donnees[k - 1]))
        ax.text(limite + 12, k, f"limite {limite}\nmédiane {med}", va="center", fontsize=8.5, color=ENCRE_2)
    ax.set_yticks(range(1, len(modes) + 1), [f"mode {m}" for m in modes])
    ax.set_xlabel("tokens bge-m3 (en-tête + texte, tokens spéciaux compris)", color=ENCRE_2, fontsize=9)
    ax.set_xlim(0, 1250)
    _style(ax, grille_axe="x")
    _titre(fig, "Taille des passages en tokens",
           "Boîte : 1er-3e quartiles ; moustaches : 5e-95e centiles ; trait pointillé : limite du mode")
    fig.subplots_adjust(left=0.13, right=0.98, bottom=0.13)
    fig.savefig(chemin, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def figure_par_molecule(chunks: list, mode: str, chemin: Path) -> None:
    compte = {k: Counter() for k in DCI_CIBLES}
    for c in chunks:
        for k in cibles_de(c.dci):
            compte[k][c.source] += 1
    ordre = sorted(DCI_CIBLES, key=lambda k: sum(compte[k].values()))
    fig, ax = plt.subplots(figsize=(8, 14), facecolor=SURFACE)
    y = range(len(ordre))
    gauche = [0] * len(ordre)
    for source in ("ANSM", "EMA"):
        valeurs = [compte[k][source] for k in ordre]
        ax.barh(y, valeurs, left=gauche, height=0.72, color=COULEUR_SOURCE[source], label=source,
                edgecolor=SURFACE, linewidth=1)
        gauche = [g + v for g, v in zip(gauche, valeurs, strict=True)]
    ax.set_yticks(list(y), [k.capitalize() for k in ordre], fontsize=8)
    ax.set_ylim(-0.6, len(ordre) - 0.4)
    ax.set_xlim(0, max(gauche) * 1.06)
    ax.set_xlabel(f"passages (mode {mode})", color=ENCRE_2, fontsize=9)
    _style(ax, grille_axe="x")
    ax.legend(frameon=False, fontsize=9, labelcolor=ENCRE_2, loc="lower right")
    _titre(fig, "Passages par molécule",
           f"{len(ordre)} molécules cibles, triées ; une spécialité à plusieurs substances compte pour chacune")
    fig.subplots_adjust(left=0.24, right=0.97, bottom=0.04)
    fig.savefig(chemin, dpi=150, facecolor=SURFACE)
    plt.close(fig)


def resume(rubriques: list, par_mode: dict) -> dict:
    ansm = [c for c in rubriques if c.source == "ANSM"]
    ema = [c for c in rubriques if c.source == "EMA"]
    produits_ema = {c.doc_id.split(":")[1] for c in ema}
    return {
        "rubriques": {"ANSM": len(ansm), "EMA": len(ema)},
        "rubriques_vides_retirees": dict(Counter(c.source for c in rubriques if est_vide(c.text))),
        "specialites_ansm": len({c.doc_id.split(":")[1] for c in ansm}),
        "produits_ema": len(produits_ema),
        "documents": dict(Counter(f"{c.source} {c.doc_type}" for c in {c.doc_id: c for c in rubriques}.values())),
        "molecules": {
            "ANSM": len({k for c in ansm for k in cibles_de(c.dci)}),
            "EMA": len({k for c in ema for k in cibles_de(c.dci)}),
            "total": len({k for c in rubriques for k in cibles_de(c.dci)}),
            "cibles": len(DCI_CIBLES),
        },
        "modes": {
            mode: {
                "passages": len(cs),
                "par_type": {f"{s} {d}": n for (s, d), n in Counter((c.source, c.doc_type) for c in cs).items()},
                "n_tokens": {"min": min(n := sorted(c.n_tokens for c in cs)), "mediane": int(statistics.median(n)),
                             "p95": n[int(0.95 * (len(n) - 1))], "max": max(n)},
                "rubriques_redecoupees": sum(v > 1 for v in Counter(c.parent_id for c in cs).values()),
                "passages_regroupes": sum(c.sections is not None for c in cs),
            }
            for mode, cs in par_mode.items()
        },
    }


def main() -> None:
    FIGURES.mkdir(parents=True, exist_ok=True)
    rubriques = lire_jsonl(PROCESSED / "chunks_ansm.jsonl") + lire_jsonl(PROCESSED / "chunks_ema.jsonl")
    par_mode = {m: lire_jsonl(PROCESSED / f"chunks_{m}.jsonl") for m in LIMITES
                if (PROCESSED / f"chunks_{m}.jsonl").exists()}
    if not par_mode:
        raise SystemExit("aucun fichier chunks_{mode}.jsonl : lancer d'abord python -m ingestion.rechunk")

    figure_passages_par_source(par_mode, FIGURES / "passages_par_source.png")
    figure_n_tokens(par_mode, FIGURES / "n_tokens_par_mode.png")
    mode_ref = "section" if "section" in par_mode else next(iter(par_mode))
    figure_par_molecule(par_mode[mode_ref], mode_ref, FIGURES / "passages_par_molecule.png")
    stats = resume(rubriques, par_mode)
    (FIGURES / "stats_corpus.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    for f in sorted(FIGURES.iterdir()):
        print(f.relative_to(ROOT).as_posix())
    print(json.dumps(stats, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
