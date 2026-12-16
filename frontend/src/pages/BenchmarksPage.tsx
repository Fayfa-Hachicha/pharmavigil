// Page Benchmarks : résultats versionnés de eval/results/ (GET /api/benchmarks), graphique + tableau.
// La vue dépend du type de résultat (préfixe du fichier) :
//   retrieval, classifier : scores de 0 à 1, une barre par configuration, groupées par métrique ;
//   embeddings            : une métrique choisie, groupée par taille de passage, une barre par retriever ;
//   latency               : chiffres clés par configuration + temps moyen par nœud du graphe (barres empilées).
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { api, type ResumeBenchmark } from "../api";
import { Titre } from "../components/Recherche";
import { dateLongue, heure } from "../dates";

// Couleurs de série : ordre fixe (la couleur suit la série, pas son rang), palette validée pour le
// daltonisme. Trois teintes ont un contraste < 3:1 sur fond clair : le tableau sous le graphique donne les
// mêmes valeurs en texte.
const COULEURS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"];
const SCORES: Record<string, string[]> = {
  retrieval: ["hit@5", "recall@5", "recall@10", "mrr", "ndcg@10"],
  embeddings: ["hit@5", "mrr", "ndcg@10", "recall@5", "recall@10"],
  classifier: ["f1_macro", "rappel_grave", "precision_grave", "exactitude"],
};
const NOEUDS = ["router", "retrieve", "grade_evidence", "generate", "verify_citations"];
const SEPARATEUR = " · ";
const TYPES: Record<string, string> = {
  retrieval: "Recherche des passages",
  embeddings: "Embeddings et découpage",
  classifier: "Classifieur de gravité",
  latency: "Temps de réponse",
};
// La rubrique attendue y est donnée par le jeu de test (docs/benchmark_retrieval.md).
const PLAFOND = "hybride+molecule+rubrique";

/** « Recherche des passages, 20 novembre 2026 », avec l'heure s'il y a deux mesures du même type ce jour-là. */
function libelle(x: ResumeBenchmark, tous: ResumeBenchmark[]): string {
  const jour = dateLongue(x.date);
  const double = tous.some((y) => y !== x && y.type === x.type && dateLongue(y.date) === jour);
  return `${TYPES[x.type] ?? x.type}, ${jour}${double ? `, ${heure(x.date)}` : ""}`;
}

type Moyennes = Record<string, Record<string, number>>;
interface Vue {
  legende: string;
  cleX: string;
  donnees: Record<string, string | number>[];
  series: string[];
  domaine: [number, number | "auto"];
  empile: boolean;
  horizontal: boolean;
}

function nombre(v: number | undefined, metrique = ""): string {
  if (v === undefined || Number.isNaN(v)) return "—";
  if (metrique.startsWith("cout")) return v.toFixed(4);
  if (Math.abs(v) >= 100) return Math.round(v).toLocaleString("fr-FR");
  return v.toFixed(metrique.endsWith("_s") ? 2 : 3);
}

/** Scores de 0 à 1 : un groupe par métrique, une barre par configuration. */
function vueScores(moyennes: Moyennes, metriques: string[]): Vue {
  const configs = Object.keys(moyennes);
  return {
    legende: "Scores moyens par configuration (0 à 1, plus haut = meilleur)",
    cleX: "metrique",
    donnees: metriques.map((m) => ({ metrique: m, ...Object.fromEntries(configs.map((c) => [c, moyennes[c][m] ?? 0])) })),
    series: configs,
    domaine: [0, 1],
    empile: false,
    horizontal: false,
  };
}

/** Configurations « taille · modèle · retriever » : un groupe par taille, une barre par retriever. */
function vueEmbeddings(moyennes: Moyennes, metrique: string): Vue {
  const tailles: string[] = [];
  const series: string[] = [];
  const lignes: Record<string, Record<string, string | number>> = {};
  for (const [config, m] of Object.entries(moyennes)) {
    const [taille, ...reste] = config.split(SEPARATEUR);
    const serie = reste.join(SEPARATEUR);
    if (!tailles.includes(taille)) tailles.push(taille);
    if (!series.includes(serie)) series.push(serie);
    lignes[taille] = { ...(lignes[taille] ?? { taille: `passages : ${taille}` }), [serie]: m[metrique] ?? 0 };
  }
  return {
    legende: `${metrique} par taille de passage et par retriever (0 à 1, plus haut = meilleur)`,
    cleX: "taille",
    donnees: tailles.map((t) => lignes[t]),
    series,
    domaine: [0, 1],
    empile: false,
    horizontal: false,
  };
}

/** Temps moyen passé dans chaque nœud du graphe, empilé, une barre par configuration. */
function vueLatence(moyennes: Moyennes): Vue {
  return {
    legende: "Temps moyen par nœud de l'agent (secondes par question)",
    cleX: "config",
    donnees: Object.entries(moyennes).map(([config, m]) => ({
      config,
      ...Object.fromEntries(NOEUDS.map((n) => [n, Number((m[`${n}_s`] ?? 0).toFixed(3))])),
    })),
    series: NOEUDS,
    domaine: [0, "auto"],
    empile: true,
    horizontal: true,
  };
}

function Tuile({ libelle, valeur, detail }: { libelle: string; valeur: string; detail?: string }) {
  return (
    <div className="rounded-2xl border border-[#ececef] px-4 py-3">
      <div className="text-xs text-encre-2">{libelle}</div>
      <div className="font-titre text-xl font-light tabular-nums">{valeur}</div>
      {detail && <div className="text-xs text-encre-2">{detail}</div>}
    </div>
  );
}

function ChiffresLatence({ moyennes, meta }: { moyennes: Moyennes; meta: Record<string, unknown> }) {
  const prixConnu = Number(meta.prix_entree_usd_par_million ?? 0) > 0 || Number(meta.prix_sortie_usd_par_million ?? 0) > 0;
  return (
    <div className="mt-4 space-y-3">
      {Object.entries(moyennes).map(([config, m]) => (
        <section key={config} aria-label={`Chiffres clés, retriever ${config}`}>
          <h2 className="mb-1 text-sm font-normal">Retriever {config}</h2>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            <Tuile libelle="Latence médiane (p50)" valeur={`${nombre(m.latence_p50_s, "_s")} s`} />
            <Tuile libelle="Latence p95" valeur={`${nombre(m.latence_p95_s, "_s")} s`} />
            <Tuile libelle="Appels au LLM" valeur={nombre(m.appels_llm, "_s")} detail="par question" />
            <Tuile
              libelle="Tokens"
              valeur={nombre((m.tokens_entree ?? 0) + (m.tokens_sortie ?? 0))}
              detail={`${nombre(m.tokens_entree)} entrée · ${nombre(m.tokens_sortie)} sortie`}
            />
            <Tuile
              libelle="Coût par question"
              valeur={prixConnu ? `${nombre(m.cout_usd, "cout")} $` : "—"}
              detail={prixConnu ? undefined : "prix non renseigné"}
            />
            <Tuile libelle="Abstentions" valeur={`${Math.round((m.taux_abstention ?? 0) * 100)} %`} />
          </div>
        </section>
      ))}
      {typeof meta.note === "string" && <p className="text-xs text-encre-2">Note : {meta.note}.</p>}
    </div>
  );
}

export default function BenchmarksPage() {
  const [benchmarks, setBenchmarks] = useState<ResumeBenchmark[] | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  // ?resultat=<nom du fichier> : lien direct vers un résultat (utile pour la démo et le rapport)
  const [parametres, setParametres] = useSearchParams();
  const [metriqueChoisie, setMetriqueChoisie] = useState<string | null>(null);

  useEffect(() => {
    api.benchmarks().then(setBenchmarks).catch((e: Error) => setErreur(e.message));
  }, []);

  const choisi = Math.max(0, benchmarks?.findIndex((x) => x.nom === parametres.get("resultat")) ?? 0);
  const b = benchmarks?.[choisi];
  const configs = useMemo(() => Object.keys(b?.moyennes ?? {}), [b]);
  const toutesMetriques = useMemo(() => Object.keys(Object.values(b?.moyennes ?? {})[0] ?? {}), [b]);
  const scores = useMemo(() => (SCORES[b?.type ?? ""] ?? []).filter((m) => toutesMetriques.includes(m)), [b, toutesMetriques]);
  const metrique = metriqueChoisie && scores.includes(metriqueChoisie) ? metriqueChoisie : scores[0];
  const vue = useMemo<Vue | null>(() => {
    if (!b) return null;
    if (b.type === "latency") return vueLatence(b.moyennes);
    if (b.type === "embeddings" && metrique) return vueEmbeddings(b.moyennes, metrique);
    if (scores.length) return vueScores(b.moyennes, scores);
    return null;
  }, [b, scores, metrique]);

  if (erreur) return <p className="text-[#a8144f]">{erreur}</p>;
  if (!benchmarks) return <p className="text-encre-2">Chargement…</p>;
  if (!b) return <p className="text-encre-2">Aucun résultat dans eval/results/.</p>;

  const axeValeurs = {
    type: "number" as const,
    domain: vue?.domaine,
    tickCount: 6,
    tickLine: false,
    axisLine: false,
    tick: { fill: "#52514e", fontSize: 12 },
  };
  const axeCategories = {
    type: "category" as const,
    dataKey: vue?.cleX,
    tickLine: false,
    axisLine: { stroke: "#c3c2b7" },
    tick: { fill: "#52514e", fontSize: 12 },
  };

  return (
    <section>
      <Titre>Benchmarks</Titre>
      <div className="mt-7 flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-2">
          <span className="text-encre-2">Résultat :</span>
          <select
            value={choisi}
            onChange={(e) => setParametres({ resultat: benchmarks[Number(e.target.value)].nom }, { replace: true })}
            className="border-b border-[#e2e2e6] bg-transparent py-1"
          >
            {benchmarks.map((x, i) => (
              <option key={x.nom} value={i}>
                {libelle(x, benchmarks)}
              </option>
            ))}
          </select>
        </label>
        {b.type === "embeddings" && scores.length > 0 && (
          <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Métrique affichée">
            <span className="mr-1 text-encre-2">Métrique :</span>
            {scores.map((m) => (
              <button
                key={m}
                type="button"
                aria-pressed={m === metrique}
                onClick={() => setMetriqueChoisie(m)}
                className={`rounded-md border px-2 py-1 ${m === metrique ? "border-transparent bg-[#fbe4ed] text-[#a8144f]" : "border-transparent text-encre-2 hover:bg-[#f4f4f5]"}`}
              >
                {m}
              </button>
            ))}
          </div>
        )}
        <span className="text-encre-2">
          {b.type} · commit {b.commit ?? "?"} · {String(b.meta.nb_questions ?? "?")}{" "}
          {b.type === "classifier" ? "exemples de test" : "questions"}
          {b.type !== "classifier" && ` · passages : ${String(b.meta.mode ?? "?")}`}
          {typeof b.meta.modele === "string" && ` · ${b.meta.modele}`}
        </span>
      </div>

      {b.type === "latency" && <ChiffresLatence moyennes={b.moyennes} meta={b.meta} />}

      {vue && (
        <figure className="mt-8">
          <figcaption className="mb-2 font-normal">{vue.legende}</figcaption>
          <div style={{ height: vue.horizontal ? 110 + 56 * vue.donnees.length : 320 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={vue.donnees}
                layout={vue.horizontal ? "vertical" : "horizontal"}
                barGap={2}
                barCategoryGap={vue.horizontal ? "28%" : "22%"}
                margin={{ left: vue.horizontal ? 16 : 0, right: 16 }}
              >
                <CartesianGrid vertical={vue.horizontal} horizontal={!vue.horizontal} stroke="#e4e3de" />
                {vue.horizontal ? <XAxis {...axeValeurs} unit=" s" /> : <XAxis {...axeCategories} />}
                {vue.horizontal ? <YAxis {...axeCategories} width={130} /> : <YAxis {...axeValeurs} />}
                <Tooltip
                  cursor={{ fill: "#f0efec" }}
                  formatter={(v) => (typeof v === "number" ? (vue.horizontal ? `${v.toFixed(2)} s` : v.toFixed(3)) : String(v))}
                  contentStyle={{ borderRadius: 6, borderColor: "#e4e3de", fontSize: 13 }}
                  itemStyle={{ color: "#0b0b0b" }}
                />
                <Legend itemSorter={null} iconType="square" wrapperStyle={{ fontSize: 13 }} formatter={(v) => <span style={{ color: "#0b0b0b" }}>{v}</span>} />
                {vue.series.map((s, i) => (
                  <Bar
                    key={s}
                    dataKey={s}
                    isAnimationActive={false}
                    stackId={vue.empile ? "pile" : undefined}
                    fill={COULEURS[i % COULEURS.length]}
                    stroke={vue.empile ? "#fcfcfb" : undefined}
                    strokeWidth={vue.empile ? 2 : 0}
                    radius={vue.empile ? 0 : [4, 4, 0, 0]}
                    maxBarSize={vue.empile ? 34 : 28}
                  />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </figure>
      )}

      {PLAFOND in b.moyennes && (
        <p className="mt-4 text-xs text-encre-2">
          {PLAFOND} : plafond théorique, la bonne rubrique est fournie par le jeu de test. Ce n'est pas un score de l'agent.
        </p>
      )}

      <div className="mt-8 overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Toutes les métriques par configuration</caption>
          <thead className="border-b border-[#ececef] text-encre-2">
            <tr>
              <th scope="col" className="px-3 py-2 font-normal">Configuration</th>
              {toutesMetriques.map((m) => (
                <th key={m} scope="col" className="px-3 py-2 text-right font-normal">
                  {m}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {configs.map((c) => (
              <tr key={c} className="border-b border-[#ececef] last:border-0">
                <th scope="row" className="whitespace-nowrap px-3 py-2 font-normal">
                  {c}
                </th>
                {toutesMetriques.map((m) => (
                  <td key={m} className="px-3 py-2 text-right tabular-nums">
                    {nombre(b.moyennes[c][m], m)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
