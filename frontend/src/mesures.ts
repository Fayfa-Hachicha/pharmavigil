// Lecture des résultats de eval/results/ : noms, couleurs, mise en forme et comparaison. Aucune métrique n'est
// calculée ici.

export type Moyennes = Record<string, Record<string, number>>;

/** Configuration à qui le jeu de test donne la rubrique attendue (docs/benchmark_retrieval.md) : pas un vrai score. */
export const PLAFOND = "hybride+molecule+rubrique";
export const aPlafond = (m: Moyennes) => PLAFOND in m;

export const SCORES: Record<string, string[]> = {
  retrieval: ["hit@5", "recall@5", "recall@10", "mrr", "ndcg@10"],
  embeddings: ["hit@5", "mrr", "ndcg@10", "recall@5", "recall@10"],
  generation: ["fidelite", "exactitude_citations", "couverture_citations", "pertinence", "accord_reference", "niveau_exact", "abstention_precision", "abstention_rappel"],
  classifier: ["f1_macro", "rappel_grave", "precision_grave", "exactitude"],
};
export const NOEUDS = ["router", "retrieve", "grade_evidence", "generate", "verify_citations"];

/** Libellés lisibles ; une métrique absente garde son nom. */
export const TITRES: Record<string, string> = {
  mrr: "MRR",
  "ndcg@10": "nDCG@10",
  "filtre_molecule@5": "bonne molécule@5",
  "tokens_contexte@5": "tokens lus@5",
  fidelite: "fidélité",
  exactitude_citations: "citations exactes",
  couverture_citations: "phrases citées",
  accord_reference: "accord référence",
  niveau_exact: "niveau officiel",
  abstention_precision: "précision abstention",
  abstention_rappel: "rappel abstention",
  fausses_abstentions: "fausses abstentions",
  f1_macro: "F1 macro",
  exactitude: "exactitude",
  precision_grave: "précision grave",
  rappel_grave: "rappel grave",
  f1_grave: "F1 grave",
  precision_modéré: "précision modéré",
  rappel_modéré: "rappel modéré",
  f1_modéré: "F1 modéré",
  precision_bénin: "précision bénin",
  rappel_bénin: "rappel bénin",
  f1_bénin: "F1 bénin",
  latence_moyenne_s: "latence moyenne (s)",
  latence_p50_s: "latence p50 (s)",
  latence_p95_s: "latence p95 (s)",
  appels_llm: "appels au LLM",
  tokens_entree: "tokens entrée",
  tokens_sortie: "tokens sortie",
  cout_usd: "coût ($)",
  taux_abstention: "abstentions",
  ...Object.fromEntries(NOEUDS.map((n) => [`${n}_s`, `${n} (s)`])),
};
export const titre = (m: string) => TITRES[m] ?? m;

/** -1 : plus bas = meilleur ; 0 : pas de « meilleur » ; absent : plus haut = meilleur. */
export const SENS: Record<string, -1 | 0 | undefined> = {
  ...Object.fromEntries([...NOEUDS.map((n) => `${n}_s`), "latence_moyenne_s", "latence_p50_s", "latence_p95_s"].map((m) => [m, -1 as const])),
  fausses_abstentions: -1,
  appels_llm: 0,
  tokens_entree: 0,
  tokens_sortie: 0,
  tokens: 0,
  cout_usd: 0,
  taux_abstention: 0,
  "tokens_contexte@5": 0,
};

export function nombre(v: number | undefined, metrique = ""): string {
  if (v === undefined || Number.isNaN(v)) return "—";
  if (metrique.startsWith("cout")) return v.toFixed(4).replace(".", ",");
  if (Math.abs(v) >= 100) return Math.round(v).toLocaleString("fr-FR");
  return v.toFixed(metrique.endsWith("_s") ? 2 : 3).replace(".", ",");
}

export function pourcent(v: number): string {
  return `${(v * 100).toFixed(1).replace(/\.0$/, "").replace(".", ",")} %`;
}

export function points(v: number): string {
  const n = (Math.abs(v) * 100).toFixed(1).replace(/\.0$/, "").replace(".", ",");
  return `${v < 0 ? "−" : "+"}${n} pt${Math.abs(v) * 100 >= 2 ? "s" : ""}`;
}

/** « +0,230 » ou, pour une durée, « −3,10 s ». */
export function ecartEntre(v: number, reference: number, metrique: string): string {
  const d = v - reference;
  return `${d < 0 ? "−" : "+"}${nombre(Math.abs(d), metrique)}${metrique.endsWith("_s") ? " s" : ""}`;
}

/** 1 : mieux que la référence, -1 : moins bien, 0 : égal ou sans « meilleur ». */
export function sensEcart(v: number, reference: number, metrique: string): number {
  return SENS[metrique] === 0 ? 0 : Math.sign(v - reference) * (SENS[metrique] ?? 1);
}

/** Valeurs mesurées (sans le plafond), de la meilleure à la moins bonne. */
export function classer(moyennes: Moyennes, metrique: string): { nom: string; valeur: number }[] {
  const signe = SENS[metrique] === -1 ? -1 : 1;
  return Object.entries(moyennes)
    .filter(([c]) => c !== PLAFOND)
    .map(([nom, m]) => ({ nom, valeur: m[metrique] ?? 0 }))
    .sort((a, b) => signe * (b.valeur - a.valeur));
}

/** Meilleure valeur mesurée ; undefined s'il n'y a rien à comparer (une seule configuration, valeurs égales…). */
export function meilleure(moyennes: Moyennes, metrique: string): number | undefined {
  const c = classer(moyennes, metrique);
  return SENS[metrique] === 0 || c.length < 2 || c[0].valeur === c[c.length - 1].valeur ? undefined : c[0].valeur;
}

export function rang(moyennes: Moyennes, metrique: string, config: string): { rang: number; total: number } {
  const c = classer(moyennes, metrique);
  return { rang: c.findIndex((x) => x.valeur === moyennes[config]?.[metrique]) + 1, total: c.length };
}

// La couleur suit la configuration, pas son rang. Palette vérifiée pour le daltonisme ; le tableau donne les mêmes
// valeurs en texte. Le plafond n'a pas de couleur pleine : trait pointillé ou hachures.
const PALETTE = ["#7f8fd6", "#6a30b5", "#a678ea", "#eb8fbb", "#c81e63"];
export const COULEUR_PLAFOND = "#8a7a9e";
const COULEURS: Record<string, string> = {
  bm25: PALETTE[0],
  dense: PALETTE[1],
  hybride: PALETTE[2],
  "hybride+molecule": PALETTE[3],
  "hybride+reranker": PALETTE[4],
  rag_naif: PALETTE[0],
  agent: PALETTE[4],
  [PLAFOND]: COULEUR_PLAFOND,
};
export function couleur(serie: string, series: string[]): string {
  return COULEURS[serie] ?? PALETTE[series.indexOf(serie) % PALETTE.length];
}
