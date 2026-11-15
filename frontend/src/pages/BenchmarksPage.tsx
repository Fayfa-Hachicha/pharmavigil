// Page Benchmarks : résultats versionnés de eval/results/ (GET /api/benchmarks), graphique + tableau.
import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { api, type ResumeBenchmark } from "../api";

// Couleurs de série : ordre fixe (la couleur suit la configuration, pas son rang), palette validée pour le
// daltonisme. Trois teintes ont un contraste < 3:1 sur fond clair : le tableau sous le graphique donne les
// mêmes valeurs en texte.
const COULEURS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"];
const METRIQUES_PAR_DEFAUT = ["hit@5", "recall@5", "recall@10", "mrr", "ndcg@10"];

export default function BenchmarksPage() {
  const [benchmarks, setBenchmarks] = useState<ResumeBenchmark[] | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  const [choisi, setChoisi] = useState(0);

  useEffect(() => {
    api.benchmarks().then(setBenchmarks).catch((e: Error) => setErreur(e.message));
  }, []);

  const b = benchmarks?.[choisi];
  const configs = useMemo(() => Object.keys(b?.moyennes ?? {}), [b]);
  const metriques = useMemo(() => {
    const toutes = Object.keys(Object.values(b?.moyennes ?? {})[0] ?? {});
    const retenues = METRIQUES_PAR_DEFAUT.filter((m) => toutes.includes(m));
    return retenues.length ? retenues : toutes;
  }, [b]);
  const donnees = useMemo(
    () => metriques.map((m) => ({ metrique: m, ...Object.fromEntries(configs.map((c) => [c, b?.moyennes[c][m] ?? 0])) })),
    [b, configs, metriques],
  );
  const toutesMetriques = Object.keys(Object.values(b?.moyennes ?? {})[0] ?? {});

  if (erreur) return <p className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">{erreur}</p>;
  if (!benchmarks) return <p className="text-encre-2">Chargement…</p>;
  if (!b) return <p className="text-encre-2">Aucun résultat dans eval/results/.</p>;

  return (
    <section>
      <h1 className="text-2xl font-semibold">Benchmarks</h1>
      <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-2">
          <span className="text-encre-2">Résultat :</span>
          <select
            value={choisi}
            onChange={(e) => setChoisi(Number(e.target.value))}
            className="rounded-md border border-trait bg-surface px-2 py-1"
          >
            {benchmarks.map((x, i) => (
              <option key={x.nom} value={i}>
                {x.nom}
              </option>
            ))}
          </select>
        </label>
        <span className="text-encre-2">
          {b.type} · commit {b.commit ?? "?"} · {String(b.meta.nb_questions ?? "?")} questions · mode{" "}
          {String(b.meta.mode ?? "?")}
        </span>
      </div>

      <figure className="mt-4 rounded-md border border-trait bg-surface p-4">
        <figcaption className="mb-2 font-medium">Scores moyens par configuration (0 à 1, plus haut = meilleur)</figcaption>
        <div className="h-80">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={donnees} barGap={2} barCategoryGap="22%">
              <CartesianGrid vertical={false} stroke="#e4e3de" />
              <XAxis dataKey="metrique" tickLine={false} axisLine={{ stroke: "#c3c2b7" }} tick={{ fill: "#52514e", fontSize: 12 }} />
              <YAxis domain={[0, 1]} tickCount={6} tickLine={false} axisLine={false} tick={{ fill: "#52514e", fontSize: 12 }} />
              <Tooltip
                cursor={{ fill: "#f0efec" }}
                formatter={(v) => (typeof v === "number" ? v.toFixed(3) : String(v))}
                contentStyle={{ borderRadius: 6, borderColor: "#e4e3de", fontSize: 13 }}
                itemStyle={{ color: "#0b0b0b" }}
              />
              <Legend iconType="square" wrapperStyle={{ fontSize: 13 }} formatter={(v) => <span style={{ color: "#0b0b0b" }}>{v}</span>} />
              {configs.map((c, i) => (
                <Bar key={c} dataKey={c} fill={COULEURS[i % COULEURS.length]} radius={[4, 4, 0, 0]} maxBarSize={28} />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      </figure>

      <div className="mt-4 overflow-x-auto rounded-md border border-trait bg-surface">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Toutes les métriques par configuration</caption>
          <thead className="border-b border-trait text-encre-2">
            <tr>
              <th scope="col" className="px-3 py-2 font-medium">Configuration</th>
              {toutesMetriques.map((m) => (
                <th key={m} scope="col" className="px-3 py-2 text-right font-medium">
                  {m}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {configs.map((c, i) => (
              <tr key={c} className="border-b border-trait last:border-0">
                <th scope="row" className="px-3 py-2 font-normal">
                  <span aria-hidden="true" className="mr-2 inline-block h-3 w-3 rounded-sm align-middle" style={{ background: COULEURS[i % COULEURS.length] }} />
                  {c}
                </th>
                {toutesMetriques.map((m) => (
                  <td key={m} className="px-3 py-2 text-right tabular-nums">
                    {b.moyennes[c][m]?.toFixed(3) ?? "—"}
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
