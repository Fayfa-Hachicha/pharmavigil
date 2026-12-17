// Page Benchmarks : cartes de chiffres clés et tableau comparatif. Les valeurs sont celles des fichiers de
// résultats ; ici on ne fait que les comparer (écart, rang, meilleure valeur). Le plafond théorique est toujours à part.
import { useState } from "react";

import { aPlafond, ecartEntre, meilleure, type Moyennes, nombre, PLAFOND, points, pourcent, rang, SENS, sensEcart, TITRES, titre } from "../mesures";
import { Icone, type NomIcone } from "./Icones";

/** Toutes les configurations sur une ligne : le point plein est celle de la carte, le losange vide le plafond. */
function Piste({ moyennes, metrique, config, clair }: { moyennes: Moyennes; metrique: string; config: string; clair: boolean }) {
  const valeurs = Object.entries(moyennes).map(([nom, m]) => ({ nom, v: m[metrique] ?? 0 }));
  const max = SENS[metrique] === -1 ? Math.max(...valeurs.map((x) => x.v)) || 1 : 1;
  const place = (v: number) => `${2 + (v / max) * 96}%`;
  return (
    <div className="relative mt-3.5 h-3" aria-hidden="true">
      <span className={`absolute inset-x-0 top-[5px] h-0.5 rounded-full ${clair ? "bg-white/25" : "bg-[#eee6f6]"}`} />
      {valeurs
        .filter((x) => x.nom !== config)
        .map((x) => (
          <span
            key={x.nom}
            title={`${x.nom} : ${nombre(x.v, metrique)}`}
            style={{ left: place(x.v) }}
            className={
              x.nom === PLAFOND
                ? `absolute top-[2px] size-2 -translate-x-1/2 rotate-45 border ${clair ? "border-white" : "border-[#8f6cc0] bg-white"}`
                : `absolute top-[3px] size-1.5 -translate-x-1/2 rounded-full ${clair ? "bg-white/55" : "bg-[#c3abdf]"}`
            }
          />
        ))}
      <span
        style={{ left: place(moyennes[config]?.[metrique] ?? 0) }}
        className={`absolute top-0 size-3 -translate-x-1/2 rounded-full border-2 transition-[left] duration-500 ${clair ? "border-white bg-framboise" : "border-white bg-framboise shadow-[0_0_0_1px_#e9a3c0]"}`}
      />
    </div>
  );
}

export interface PropsKpi {
  icone: NomIcone;
  moyennes: Moyennes;
  metrique: string;
  config: string;
  /** configuration à laquelle l'écart est mesuré */
  reference?: string;
  /** valeur déjà mise en forme, sinon celle de la métrique */
  valeur?: string;
  /** score affiché en %, et son écart en points */
  enPourcent?: boolean;
  detail?: string;
  principal?: boolean;
  /** la carte sert aussi de filtre */
  choisir?: () => void;
  delai?: number;
}

export function Kpi(p: PropsKpi) {
  const v = p.moyennes[p.config]?.[p.metrique];
  const plafond = p.config === PLAFOND;      // jamais mis en avant comme un résultat
  const clair = !!p.principal && !plafond;
  const avecEcart = p.reference !== undefined && p.reference !== p.config && p.reference in p.moyennes;
  const sens = avecEcart ? sensEcart(v, p.moyennes[p.reference!][p.metrique], p.metrique) : 0;
  const place = plafond ? null : rang(p.moyennes, p.metrique, p.config);
  const doux = clair ? "text-white/85" : "text-encre-2";
  const Balise = p.choisir ? "button" : "div";
  return (
    <Balise
      {...(p.choisir ? { type: "button" as const, onClick: p.choisir, "aria-pressed": clair } : {})}
      data-principal={p.principal || undefined}
      style={{ animationDelay: `${(p.delai ?? 0) * 0.05}s` }}
      className={`apparait ombre flex min-w-0 flex-col justify-start rounded-3xl border p-4 text-left transition duration-300 sm:p-5 ${clair ? "kpi-principal border-transparent" : plafond ? "hachures border-dashed border-[#b79ddb]" : "border-trait bg-white"} ${p.principal && p.choisir ? "max-md:col-span-2" : ""} ${p.choisir && !clair ? "hover:-translate-y-0.5 hover:border-[#d3bdee]" : ""}`}
    >
      <span className="flex items-center justify-between gap-2">
        <span className={`text-sm ${doux}`}>{titre(p.metrique)}</span>
        <span className={`grid size-8 shrink-0 place-items-center rounded-xl ${clair ? "bg-white/15" : "bg-[#f3eafd] text-[#7a45b8]"}`}>
          <Icone nom={p.icone} className="size-4" />
        </span>
      </span>
      <span className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1">
        <span className="font-titre text-[1.75rem] leading-tight font-light sm:text-[2rem]">{p.valeur ?? (p.enPourcent ? pourcent(v) : nombre(v, p.metrique))}</span>
        {avecEcart && (
          <span
            className={`rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${
              clair ? "bg-white/20" : plafond ? "bg-white text-encre-2" : sens > 0 ? "bg-[#e7f6ee] text-[#17714a]" : sens < 0 ? "bg-[#fdeaea] text-[#b42318]" : "bg-[#f3eff6] text-encre-2"
            }`}
          >
            {p.enPourcent ? points(v - p.moyennes[p.reference!][p.metrique]) : ecartEntre(v, p.moyennes[p.reference!][p.metrique], p.metrique)}
          </span>
        )}
      </span>
      {SENS[p.metrique] !== 0 && <Piste moyennes={p.moyennes} metrique={p.metrique} config={p.config} clair={clair} />}
      <span className={`mt-2 block text-xs leading-snug ${doux}`}>
        {p.detail ?? (
          <>
            {place && SENS[p.metrique] !== 0 && `${place.rang === 1 ? "1er" : `${place.rang}e`} sur ${place.total}`}
            {plafond && "plafond théorique"}
            {avecEcart && ` · écart avec ${p.reference}`}
          </>
        )}
      </span>
    </Balise>
  );
}

interface Tri {
  metrique: string;
  /** true : de la meilleure valeur à la moins bonne */
  meilleurDabord: boolean;
}

export function TableauScores({ moyennes, metriques, principale, choisie }: {
  moyennes: Moyennes;
  metriques: string[];
  /** tri de départ */
  principale: string;
  choisie?: string;
}) {
  const [choix, setChoix] = useState<Tri | null>(null);
  const tri = choix && (choix.metrique === "" || metriques.includes(choix.metrique)) ? choix : { metrique: principale, meilleurDabord: true };
  // sens d'affichage : pour une latence, la meilleure valeur est la plus petite
  const croissant = tri.metrique === "" ? tri.meilleurDabord : (SENS[tri.metrique] === -1) === tri.meilleurDabord;
  const lignes = Object.keys(moyennes)
    .filter((c) => c !== PLAFOND)
    .sort((a, b) => {
      const d = tri.metrique === "" ? a.localeCompare(b, "fr") : moyennes[a][tri.metrique] - moyennes[b][tri.metrique];
      return croissant ? d : -d;
    });
  if (aPlafond(moyennes)) lignes.push(PLAFOND);      // toujours en dernier, hors classement
  const trier = (m: string) =>
    setChoix(tri.metrique === m ? { metrique: m, meilleurDabord: !tri.meilleurDabord } : { metrique: m, meilleurDabord: true });

  const entete = (m: string, texte: string) => {
    const actif = tri.metrique === m;
    return (
      <th
        key={m}
        scope="col"
        data-metrique={m}
        aria-sort={actif ? (croissant ? "ascending" : "descending") : "none"}
        className={`border-b border-trait font-normal ${m ? "text-right" : "text-left"}`}
      >
        <button
          type="button"
          onClick={() => trier(m)}
          title={TITRES[m] && TITRES[m] !== m ? m : undefined}
          className={`inline-flex w-full items-center gap-1.5 px-3 py-3 whitespace-nowrap transition-colors hover:text-framboise ${m ? "justify-end" : "pl-5"} ${actif ? "font-medium text-encre" : "text-encre-2"}`}
        >
          {texte}
          <svg viewBox="0 0 12 14" className={`h-3 w-2.5 shrink-0 ${actif ? "text-framboise" : "text-[#cbbcdc]"}`} aria-hidden="true">
            <path d="M6 0 10 5H2z" fill="currentColor" opacity={actif && !croissant ? 0.25 : 1} />
            <path d="M6 14 2 9h8z" fill="currentColor" opacity={actif && croissant ? 0.25 : 1} />
          </svg>
        </button>
      </th>
    );
  };

  return (
    <div className="ombre overflow-hidden rounded-3xl border border-trait bg-white">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 px-5 py-4">
        <h2 className="text-xl font-light">Tableau comparatif</h2>
        <p className="flex flex-wrap items-center gap-x-5 gap-y-1 text-[13px] text-encre-2">
          <span className="flex items-center gap-2">
            <span className="rounded-md bg-[#fdeaf2] px-1.5 py-0.5 font-medium text-[#a8144f]">0,00</span> meilleure valeur mesurée
          </span>
          {aPlafond(moyennes) && (
            <span className="flex items-center gap-2">
              <span className="hachures h-4 w-7 rounded border border-dashed border-[#b79ddb]" /> plafond théorique, hors classement
            </span>
          )}
        </p>
      </div>
      <div className="max-h-[27rem] overflow-auto border-t border-trait" role="region" aria-label="Tableau comparatif" tabIndex={0}>
        <table className="tableau-scores w-full text-left text-sm">
          <caption className="sr-only">Toutes les métriques par configuration</caption>
          <thead>
            <tr>
              {entete("", "Configuration")}
              {metriques.map((m) => entete(m, titre(m)))}
            </tr>
          </thead>
          <tbody>
            {lignes.map((c) => {
              const plafond = c === PLAFOND;
              const fond = plafond ? "hachures" : c === choisie ? "bg-[#faf5ff] group-hover:bg-[#f3eafd]" : "bg-white group-hover:bg-[#f8f3fd]";
              return (
                <tr key={c} className="group" data-config={c}>
                  <th scope="row" className={`border-b border-[#f3eef7] py-2.5 pr-3 pl-5 font-normal whitespace-nowrap transition-colors ${fond}`}>
                    {c === choisie && <span className="absolute inset-y-1.5 left-0 w-[3px] rounded-r-full bg-framboise" aria-hidden="true" />}
                    <span className={plafond ? "text-encre-2 italic" : "font-medium"}>{c}</span>
                  </th>
                  {metriques.map((m) => {
                    const v = moyennes[c][m];
                    const top = !plafond && meilleure(moyennes, m) === v;
                    return (
                      <td key={m} className={`border-b border-[#f3eef7] px-3 py-2.5 text-right tabular-nums transition-colors ${plafond ? "bg-[#fbf8fe]" : fond} ${plafond ? "text-encre-2 italic" : ""}`}>
                        {top ? (
                          <span className="-mr-1.5 rounded-md bg-[#fdeaf2] px-1.5 py-0.5 font-medium text-[#a8144f]">
                            {nombre(v, m)}
                            <span className="sr-only"> (meilleur score)</span>
                          </span>
                        ) : (
                          nombre(v, m)
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
