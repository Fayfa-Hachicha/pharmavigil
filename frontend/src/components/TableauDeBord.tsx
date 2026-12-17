// Graphiques de la page Benchmarks. Tous ont un seul axe de valeurs, qui part de 0 ; l'infobulle donne les valeurs
// exactes et le plafond théorique est un trait pointillé, jamais une barre.
import { type ReactNode, useId, useState } from "react";
import {
  Area, AreaChart, Bar, BarChart, Cell, ComposedChart, CartesianGrid, LabelList, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis,
  YAxis,
} from "recharts";

import { classer, COULEUR_PLAFOND, couleur, meilleure, type Moyennes, nombre, PLAFOND, pourcent, points, titre } from "../mesures";

const ROSE = "#cf2069";
const AXE = { fill: "#766c82", fontSize: 12 };

export function Carte({ titre, texte, children, classe = "" }: { titre: string; texte?: ReactNode; children: ReactNode; classe?: string }) {
  return (
    <figure className={`apparait ombre flex min-w-0 flex-col rounded-3xl border border-trait bg-white p-4 sm:p-5 ${classe}`}>
      <figcaption>
        <h2 className="text-lg leading-snug font-light">{titre}</h2>
        {texte && <p className="mt-0.5 text-[13px] leading-snug text-encre-2">{texte}</p>}
      </figcaption>
      {children}
    </figure>
  );
}

export interface Courbe {
  cle: string;
  nom: string;
  couleur: string;
  pointille?: boolean;
}

export interface PropsGraphique {
  donnees: Record<string, number>[];
  cleX: string;
  /** « K = 5 », « Époque 3 » */
  nomX: (v: number) => string;
  titreAxe: string;
  barres: { cle: string; nom: string };
  accent: number;
  courbes: Courbe[];
  visibles: string[];
  repere?: { valeur: number; libelle: string };
  /** graduations sans le nom de l'axe (« 3 » au lieu de « ÉPOQUE 3 ») */
  axeCourt?: boolean;
  /** étiquettes au pied des barres, quand une courbe passe juste au-dessus d'elles */
  etiquettesEnBas?: boolean;
  /** courbe à laquelle la bulle compare les barres */
  comparer?: string;
}

/** Étiquette foncée au-dessus d'une barre. */
function Etiquette({ x, y, valeur, accent, etroit }: { x: number; y: number; valeur: number; accent: boolean; etroit: boolean }) {
  const texte = etroit ? pourcent(valeur).replace(" %", "") : pourcent(valeur);
  const l = etroit ? 25 : Math.max(46, texte.length * 8.5 + 10);
  const h = etroit ? 18 : 24;
  return (
    <g pointerEvents="none">
      <rect x={x - l / 2} y={y - h - 7} width={l} height={h} rx={5} fill={accent ? ROSE : "#665a78"} />
      <text x={x} y={y - h / 2 - 7} dy="0.35em" textAnchor="middle" fill="#ffffff" fontSize={etroit ? 10 : 13} fontWeight={500}>
        {texte}
      </text>
    </g>
  );
}

function Repere({ viewBox, libelle, etroit }: { viewBox?: { x?: number; y?: number; width?: number }; libelle: string; etroit: boolean }) {
  const taille = etroit ? 10 : 12;
  const l = libelle.length * taille * 0.6 + 26;
  const x = (viewBox?.x ?? 0) + (viewBox?.width ?? 0) - l - 6;
  const ligne = viewBox?.y ?? 0;
  const y = ligne + (etroit ? 58 : 62); // sous les courbes, pour n'en cacher aucune
  return (
    <g pointerEvents="none">
      <line x1={x + l - 6} x2={x + l - 6} y1={ligne} y2={y + 16} stroke="#7f8fd6" strokeWidth={1.2} strokeDasharray="3 4" />
      <rect x={x} y={y + 8} width={l} height={etroit ? 22 : 28} rx={14} fill="#ffffff" stroke="#7f8fd6" strokeWidth={1.2} />
      <text x={x + l / 2} y={y + (etroit ? 19 : 22)} dy="0.35em" textAnchor="middle" fill="#3b2a55" fontSize={taille} fontWeight={500}>
        {libelle}
      </text>
    </g>
  );
}

function Bulle({ ligne, p }: { ligne: Record<string, number> | undefined; p: PropsGraphique }) {
  if (!ligne) return null;
  const valeur = ligne[p.barres.cle];
  const reference = p.courbes.find((c) => c.cle === p.comparer);
  const ecart = reference ? valeur - ligne[reference.cle] : null;
  return (
    <div className="w-60 rounded-2xl bg-[#3a2358] p-4 text-sm text-[#d9d3e2] shadow-[0_24px_50px_-16px_rgb(40_20_60/0.65)]">
      <p className="mb-2 font-medium text-white">{p.nomX(ligne[p.cleX])}</p>
      <div className="flex justify-between gap-3">
        <span className="truncate">{p.barres.nom}</span>
        <span className="font-medium text-white tabular-nums">{pourcent(valeur)}</span>
      </div>
      {p.courbes
        .filter((c) => p.visibles.includes(c.cle) || c.cle === p.comparer)
        .map((c) => (
          <div key={c.cle} className="mt-2 flex justify-between gap-3">
            <span className="flex min-w-0 items-center gap-1.5">
              <span className="size-1.5 shrink-0 rounded-full" style={{ background: c.couleur }} />
              <span className="truncate">{c.nom}</span>
            </span>
            <span className="font-medium text-white tabular-nums">{pourcent(ligne[c.cle])}</span>
          </div>
        ))}
      {ecart !== null && reference && (
        <div className="mt-3 flex items-center justify-between gap-3 border-t border-white/15 pt-3">
          <span>Écart avec {reference.nom}</span>
          <span className={`shrink-0 rounded-md px-1.5 py-0.5 font-medium text-white tabular-nums ${ecart < 0 ? "bg-[#d64545]" : "bg-[#1f8a5b]"}`}>
            {points(ecart)}
          </span>
        </div>
      )}
    </div>
  );
}

export function Graphique(p: PropsGraphique) {
  const id = useId();
  const etroit = window.innerWidth < 640;
  const etiquettes = (
    <LabelList
      dataKey={p.barres.cle}
      content={(l) => (
        <Etiquette
          x={Number(l.x) + (p.etiquettesEnBas ? Number(l.width) / 2 : 0)}
          y={Number(l.y) + (p.etiquettesEnBas ? Number(l.height) : 0)}
          valeur={Number(l.value)}
          accent={p.donnees[l.index ?? 0]?.[p.cleX] === p.accent}
          etroit={etroit}
        />
      )}
    />
  );
  return (
    <div className="deroule mt-2 h-[19rem] sm:h-[21.5rem]">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={p.donnees} margin={{ top: 34, right: 8, bottom: 4, left: etroit ? -14 : 0 }} barCategoryGap={etroit ? "14%" : "17%"}>
          <defs>
            <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={ROSE} stopOpacity={0.34} />
              <stop offset="100%" stopColor={ROSE} stopOpacity={0.2} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="#f0eef3" />
          <XAxis
            dataKey={p.cleX}
            tickLine={false}
            axisLine={{ stroke: "#e6e2ea" }}
            tick={{ fill: "#766c82", fontSize: etroit ? 11 : 12, fontWeight: 500 }}
            tickFormatter={(v: number) => (etroit || p.axeCourt ? String(v) : p.nomX(v).toUpperCase())}
            tickMargin={10}
            interval={0}
            height={58}
            label={{ value: p.titreAxe, position: "insideBottom", offset: 2, fill: "#766c82", fontSize: 12 }}
          />
          <YAxis
            domain={[0, 1]}
            ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]}
            tickFormatter={(v: number) => `${Math.round(v * 100)}%`}
            tickLine={false}
            axisLine={false}
            tick={{ fill: "#766c82", fontSize: 12, fontWeight: 500 }}
            width={50}
          />
          <Tooltip
            cursor={{ fill: "#6d2fa0", fillOpacity: 0.07 }}
            content={(t) => (t.active ? <Bulle ligne={p.donnees.find((d) => d[p.cleX] === t.label)} p={p} /> : null)}
          />
          <Bar dataKey={p.barres.cle} name={p.barres.nom} radius={[7, 7, 0, 0]} isAnimationActive={false}>
            {p.donnees.map((d) => {
              const choisi = d[p.cleX] === p.accent;
              return <Cell key={d[p.cleX]} fill={choisi ? `url(#${id})` : "#f3ecfb"} stroke={choisi ? "#e9a3c0" : "#e2d5f2"} />;
            })}
            {p.etiquettesEnBas && etiquettes}
          </Bar>
          {p.repere && <ReferenceLine y={p.repere.valeur} stroke="#7f8fd6" strokeWidth={1.8} strokeDasharray="3 4" />}
          {p.courbes
            .filter((c) => p.visibles.includes(c.cle))
            .map((c) => (
              <Line
                key={c.cle}
                dataKey={c.cle}
                name={c.nom}
                type="linear"
                stroke={c.couleur}
                strokeWidth={1.7}
                strokeDasharray={c.pointille ? "5 5" : undefined}
                dot={{ r: etroit ? 2.5 : 4, fill: c.couleur, stroke: "#ffffff", strokeWidth: 2, strokeDasharray: "0" }}
                activeDot={{ r: 6, stroke: "#ffffff", strokeWidth: 2 }}
                isAnimationActive={false}
              />
            ))}
          {/* dessinées en dernier, pour rester lisibles au-dessus des courbes */}
          {!p.etiquettesEnBas && (
            <Line dataKey={p.barres.cle} stroke="none" dot={false} activeDot={false} tooltipType="none" legendType="none" isAnimationActive={false}>
              {etiquettes}
            </Line>
          )}
          {p.repere && (
            <ReferenceLine
              y={p.repere.valeur}
              stroke="none"
              label={(l: { viewBox?: object }) => <Repere viewBox={l.viewBox} libelle={p.repere!.libelle} etroit={etroit} />}
            />
          )}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Interrupteurs sous le graphique : une courbe (ou le repère) par interrupteur. */
export function Interrupteurs({ choix, actifs, changer }: {
  choix: { cle: string; nom: string; couleur: string }[];
  actifs: string[];
  changer: (cles: string[]) => void;
}) {
  return (
    <div className="mt-3 flex flex-wrap gap-x-5 gap-y-2" role="group" aria-label="Courbes affichées">
      {choix.map((c) => {
        const actif = actifs.includes(c.cle);
        return (
          <button
            key={c.cle}
            type="button"
            role="switch"
            aria-checked={actif}
            onClick={() => changer(actif ? actifs.filter((x) => x !== c.cle) : [...actifs, c.cle])}
            className="flex items-center gap-2 text-left text-[13px]"
          >
            <span className={`flex h-[1.1rem] w-[1.9rem] shrink-0 items-center rounded-full p-[2px] transition-colors ${actif ? "bg-framboise" : "bg-[#cfc9d6]"}`}>
              <span className={`size-3.5 rounded-full bg-white shadow-sm transition-transform ${actif ? "translate-x-[0.8rem]" : ""}`} />
            </span>
            {c.nom}
            <span className="size-2 shrink-0 rounded-full" style={{ background: c.couleur }} />
          </button>
        );
      })}
    </div>
  );
}

/** Graphique étiqueté et ses interrupteurs. */
export function GraphiqueReglable({ graphique, courbes, parDefaut, repere }: {
  graphique: Omit<PropsGraphique, "courbes" | "visibles" | "repere">;
  courbes: Courbe[];
  parDefaut: string[];
  repere?: { valeur: number; libelle: string; nom: string };
}) {
  const [actifs, setActifs] = useState<string[]>([...parDefaut, ...(repere ? ["repere"] : [])]);
  return (
    <>
      <Graphique {...graphique} courbes={courbes} visibles={actifs} repere={actifs.includes("repere") ? repere : undefined} />
      <Interrupteurs
        choix={[...(repere ? [{ cle: "repere", nom: repere.nom, couleur: "#7f8fd6" }] : []), ...courbes]}
        actifs={actifs}
        changer={setActifs}
      />
    </>
  );
}

/** Infobulle commune : une ligne par série, la meilleure valeur mesurée en gras. */
function BulleSeries({ titre: t, lignes, total }: {
  titre: string;
  lignes: { nom: string; couleur: string; texte: string; fort?: boolean }[];
  total?: string;
}) {
  return (
    <div className="min-w-52 rounded-2xl bg-[#3a2358] p-3.5 text-[13px] text-[#d9d3e2] shadow-[0_24px_50px_-16px_rgb(40_20_60/0.65)]">
      <p className="mb-1.5 font-medium text-white">{t}</p>
      {lignes.map((l) => (
        <p key={l.nom} className="flex items-center justify-between gap-4 py-0.5">
          <span className="flex items-center gap-2">
            <span
              className="size-2 shrink-0 rounded-full"
              style={l.nom.startsWith(PLAFOND) ? { border: "1px dashed #ffffff" } : { background: l.couleur, boxShadow: "0 0 0 1px rgb(255 255 255 / 0.5)" }}
            />
            {l.nom}
          </span>
          <span className={`tabular-nums ${l.fort ? "rounded bg-white/20 px-1 font-medium text-white" : "text-white"}`}>{l.texte}</span>
        </p>
      ))}
      {total && <p className="mt-1.5 flex justify-between gap-4 border-t border-white/15 pt-1.5 text-white">{total}</p>}
    </div>
  );
}

/** Légende : le survol ou le focus d'une série estompe les autres. */
function Legende({ series, survol, survoler }: { series: string[]; survol: string | null; survoler: (s: string | null) => void }) {
  return (
    <ul className="mt-3 flex flex-wrap gap-x-1 gap-y-1 text-[13px]" onMouseLeave={() => survoler(null)}>
      {series.map((s) => (
        <li key={s}>
          <button
            type="button"
            onMouseEnter={() => survoler(s)}
            onFocus={() => survoler(s)}
            onBlur={() => survoler(null)}
            className={`flex items-center gap-1.5 rounded-full px-2 py-0.5 transition ${survol === s ? "bg-[#f3eafd]" : ""} ${survol && survol !== s ? "opacity-45" : ""}`}
          >
            {s === PLAFOND ? (
              <span className="w-4 border-t-2 border-dashed" style={{ borderColor: COULEUR_PLAFOND }} />
            ) : (
              <span className="size-2.5 rounded-full" style={{ background: couleur(s, series) }} />
            )}
            {s}
            {s === PLAFOND && " (plafond)"}
          </button>
        </li>
      ))}
    </ul>
  );
}

/** Scores de 0 à 1 : un groupe par ligne, une barre par série ; la meilleure valeur est étiquetée. */
export function GraphiqueScores({ lignes, series, etiquette }: {
  lignes: { nom: string; valeurs: Record<string, number>; meilleure?: number }[];
  series: string[];
  etiquette?: (nom: string) => string;
}) {
  const [survol, setSurvol] = useState<string | null>(null);
  const barres = series.filter((s) => s !== PLAFOND);
  const donnees = lignes.map((l) => ({ nom: l.nom, ...l.valeurs }));
  const nomme = etiquette ?? ((n: string) => n);
  const etroit = window.innerWidth < 640;
  const demi = etroit ? 20 : 34;      // demi-largeur du trait du plafond
  return (
    <>
      <div className="mt-2 h-[19rem] min-h-0 sm:h-[21.5rem] lg:h-auto lg:min-h-[19rem] lg:flex-1">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={donnees} barGap={2} barCategoryGap="16%" margin={{ top: 22, right: 4, bottom: 0, left: -8 }}>
            <CartesianGrid vertical={false} stroke="#f0eef3" />
            <XAxis dataKey="nom" tickFormatter={nomme} tickLine={false} axisLine={{ stroke: "#e6e2ea" }} tick={{ ...AXE, fontSize: etroit ? 9.5 : 11.5 }} tickMargin={8} interval={0} />
            <YAxis domain={[0, 1]} ticks={[0, 0.2, 0.4, 0.6, 0.8, 1]} tickFormatter={(v: number) => v.toFixed(1).replace(".", ",")} tickLine={false} axisLine={false} tick={AXE} width={42} />
            <Tooltip
              cursor={{ fill: "#6d2fa0", fillOpacity: 0.06 }}
              content={(tip) => {
                const l = tip.active ? lignes.find((x) => x.nom === tip.label) : undefined;
                return l ? (
                  <BulleSeries
                    titre={nomme(l.nom)}
                    lignes={series.filter((s) => s in l.valeurs).map((s) => ({
                      nom: s === PLAFOND ? `${s} (plafond)` : s,
                      couleur: couleur(s, series),
                      texte: nombre(l.valeurs[s]),
                      fort: s !== PLAFOND && l.valeurs[s] === l.meilleure,
                    }))}
                  />
                ) : null;
              }}
            />
            {barres.map((s) => (
              <Bar key={s} dataKey={s} fill={couleur(s, series)} fillOpacity={survol && survol !== s ? 0.18 : 1} radius={[4, 4, 0, 0]} maxBarSize={18} isAnimationActive={false}>
                <LabelList
                  dataKey={s}
                  content={(l) =>
                    Number(l.value) === lignes[l.index ?? 0]?.meilleure ? (
                      <text x={Number(l.x) + Number(l.width) / 2} y={Number(l.y) - 6} textAnchor="middle" fontSize={12} fontWeight={600} fill="#24102f">
                        {nombre(Number(l.value))}
                      </text>
                    ) : null
                  }
                />
              </Bar>
            ))}
            {series.includes(PLAFOND) && (
              <Line
                dataKey={PLAFOND}
                stroke="none"
                isAnimationActive={false}
                activeDot={false}
                dot={({ cx, cy, index }: { cx?: number; cy?: number; index?: number }) => (
                  <line
                    key={index}
                    x1={(cx ?? 0) - demi} x2={(cx ?? 0) + demi} y1={cy} y2={cy}
                    stroke={COULEUR_PLAFOND} strokeWidth={2} strokeDasharray="4 3" opacity={survol && survol !== PLAFOND ? 0.25 : 1}
                  />
                )}
              />
            )}
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <Legende series={series} survol={survol} survoler={setSurvol} />
    </>
  );
}

/** Configurations de la meilleure à la moins bonne pour une métrique. */
export function Classement({ moyennes, metrique }: { moyennes: Moyennes; metrique: string }) {
  const top = meilleure(moyennes, metrique);
  const liste = classer(moyennes, metrique);
  return (
    <ol className="mt-3 flex flex-1 flex-col justify-between gap-y-1">
      {liste.map((c, i) => (
        <li key={c.nom} className="grid grid-cols-[1.25rem_minmax(0,10.5rem)_minmax(0,1fr)_3rem] items-center gap-2 text-[13px]">
          <span className="text-right text-encre-2 tabular-nums">{liste.findIndex((x) => x.valeur === c.valeur) + 1}</span>
          <span className={`truncate ${c.valeur === top ? "font-medium" : ""}`} title={c.nom}>{c.nom}</span>
          <span className="h-1.5 rounded-full bg-[#f3eefa]" aria-hidden="true">
            <span
              key={metrique}
              className={`remplit block h-full rounded-full ${c.valeur === top ? "bg-framboise" : "bg-[#b594e0]"}`}
              style={{ width: `${c.valeur * 100}%`, animationDelay: `${i * 0.02}s` }}
            />
          </span>
          <span className={`text-right tabular-nums ${c.valeur === top ? "font-medium text-[#a8144f]" : ""}`}>{nombre(c.valeur)}</span>
        </li>
      ))}
    </ol>
  );
}

/** Une seule mesure dans le temps (perte d'entraînement) : sa propre échelle, à partir de 0. */
export function GraphiquePerte({ donnees, cleX, cle }: { donnees: Record<string, number>[]; cleX: string; cle: string }) {
  const id = useId();
  return (
    <div className="mt-2 h-60 lg:h-auto lg:min-h-60 lg:flex-1">
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={donnees} margin={{ top: 12, right: 10, bottom: 4, left: -12 }}>
          <defs>
            <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#a678ea" stopOpacity={0.35} />
              <stop offset="100%" stopColor="#a678ea" stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="#f0eef3" />
          <XAxis dataKey={cleX} tickLine={false} axisLine={{ stroke: "#e6e2ea" }} tick={AXE} height={44} label={{ value: "époque", position: "insideBottom", offset: 4, ...AXE }} />
          <YAxis domain={[0, "auto"]} tickCount={6} tickLine={false} axisLine={false} tick={AXE} width={44} tickFormatter={(v: number) => String(v).replace(".", ",")} />
          <Tooltip
            content={(tip) => {
              const d = tip.active ? donnees.find((x) => x[cleX] === tip.label) : undefined;
              return d ? <BulleSeries titre={`époque ${d[cleX]}`} lignes={[{ nom: cle, couleur: "#a678ea", texte: nombre(d[cle]) }]} /> : null;
            }}
          />
          <Area dataKey={cle} type="linear" stroke="#6a30b5" strokeWidth={2} fill={`url(#${id})`} dot={{ r: 3.5, fill: "#6a30b5", fillOpacity: 1, stroke: "#ffffff", strokeWidth: 1.5 }} activeDot={{ r: 5 }} isAnimationActive={false} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Durées en secondes, une barre horizontale par configuration ; empilées (nœuds) ou côte à côte (p50, p95). */
export function GraphiqueDurees({ moyennes, series, empile }: { moyennes: Moyennes; series: string[]; empile: boolean }) {
  const [survol, setSurvol] = useState<string | null>(null);
  const noms = series.map((s) => titre(s).replace(" (s)", ""));
  const donnees: Record<string, string | number>[] = Object.entries(moyennes).map(([config, m]) => ({
    config,
    ...Object.fromEntries(series.map((s, i) => [noms[i], m[s] ?? 0])),
  }));
  return (
    <>
      <div className="mt-2" style={{ height: 60 + 70 * donnees.length }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={donnees} layout="vertical" barGap={3} barCategoryGap={empile ? "30%" : "24%"} margin={{ left: 0, right: 34, top: 4 }}>
            <CartesianGrid horizontal={false} stroke="#f0eef3" />
            <XAxis type="number" domain={[0, "auto"]} tickCount={6} unit=" s" tickLine={false} axisLine={false} tick={AXE} />
            <YAxis type="category" dataKey="config" tickLine={false} axisLine={{ stroke: "#e6e2ea" }} tick={AXE} width={112} />
            <Tooltip
              cursor={{ fill: "#6d2fa0", fillOpacity: 0.05 }}
              content={(tip) => {
                const d = tip.active ? donnees.find((x) => x.config === tip.label) : undefined;
                return d ? (
                  <BulleSeries titre={String(d.config)} lignes={noms.map((n) => ({ nom: n, couleur: couleur(n, noms), texte: `${nombre(Number(d[n]), "_s")} s` }))} />
                ) : null;
              }}
            />
            {noms.map((n) => (
              <Bar
                key={n}
                dataKey={n}
                stackId={empile ? "pile" : undefined}
                fill={couleur(n, noms)}
                fillOpacity={survol && survol !== n ? 0.18 : 1}
                stroke={empile ? "#ffffff" : undefined}
                strokeWidth={empile ? 2 : 0}
                radius={empile ? 4 : [0, 5, 5, 0]}
                maxBarSize={empile ? 30 : 18}
                isAnimationActive={false}
              >
                {!empile && <LabelList dataKey={n} position="right" formatter={(v) => nombre(Number(v), "_s")} fontSize={12} fill="#24102f" />}
              </Bar>
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <Legende series={noms} survol={survol} survoler={setSurvol} />
    </>
  );
}
