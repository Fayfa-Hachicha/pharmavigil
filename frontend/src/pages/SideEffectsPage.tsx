// Page effets indésirables (GET /api/side-effects) : recherche avec autocomplétion, répartition par fréquence,
// filtres et cartes. Les effets et leur fréquence viennent de la notice ; la gravité est une estimation de
// PharmaVigil, toujours signalée comme telle (icône, libellé, bordure en pointillés).
import { useEffect, useMemo, useRef, useState } from "react";

import { api, type EffetIndesirable, type Frequence, type Gravite, type Medicament, type ResultatEffets } from "../api";
import { Autocompletion } from "../components/Autocompletion";
import { Icone, type NomIcone } from "../components/Icones";
import { SigneAlerte } from "../components/Illustrations";
import { dateLongue } from "../dates";

const GRAVITES: Gravite[] = ["grave", "modéré", "bénin", "non classé"];
// `cran` : de 5 (très fréquent) à 1 (très rare), 0 quand la notice ne donne pas de fréquence chiffrée.
const FREQUENCES: Record<Frequence, { cran: number; definition: string }> = {
  "très fréquent": { cran: 5, definition: "≥ 1/10" },
  fréquent: { cran: 4, definition: "≥ 1/100 à < 1/10" },
  "peu fréquent": { cran: 3, definition: "≥ 1/1 000 à < 1/100" },
  rare: { cran: 2, definition: "≥ 1/10 000 à < 1/1 000" },
  "très rare": { cran: 1, definition: "< 1/10 000" },
  "fréquence indéterminée": { cran: 0, definition: "non estimable" },
  "non précisée": { cran: 0, definition: "absente de la notice" },
};
const ORDRE = Object.keys(FREQUENCES) as Frequence[];
// La gravité n'est jamais portée par la couleur seule : symbole + libellé.
const STYLE_GRAVITE: Record<Gravite, { symbole: string; badge: string }> = {
  grave: { symbole: "▲", badge: "border-red-300 bg-red-50 text-red-700" },
  modéré: { symbole: "◆", badge: "border-amber-300 bg-amber-50 text-amber-800" },
  bénin: { symbole: "●", badge: "border-emerald-300 bg-emerald-50 text-emerald-800" },
  "non classé": { symbole: "○", badge: "border-[#cdbfdb] bg-white text-encre-2" },
};
/** Classe d'organes de la notice -> icône (les libellés varient d'une notice à l'autre). */
const ORGANES: [RegExp, NomIcone][] = [
  [/peau|cutan/i, "peau"],
  [/gastro|digest|intestin|hépat|bili/i, "estomac"],
  [/nerveux|psych/i, "cerveau"],
  [/sang|hémat|lymph/i, "sang"],
  [/immun/i, "bouclier"],
  [/ocul|œil|yeux/i, "oeil"],
  [/cardi|cœur/i, "coeur"],
  [/vascul/i, "pouls"],
  [/respir|thorac/i, "souffle"],
  [/rein|rénal|rénaux|urin/i, "sang"],
  [/muscul|squelet/i, "os"],
  [/oreille|labyrinthe|audit/i, "oreille"],
  [/infect/i, "microbe"],
  [/métabol|nutrition|endocrin/i, "energie"],
  [/investig/i, "fiole"],
  [/généraux/i, "thermometre"],
];
const EXEMPLES = ["amoxicilline", "ibuprofène", "metformine", "sertraline"];
const PAR_PAGE = 24;

function iconeOrgane(classe: string | null): NomIcone {
  return (classe && ORGANES.find(([motif]) => motif.test(classe))?.[1]) || "gelule";
}

/** « 1 g » ne se coupe pas en fin de ligne. */
function insecable(nom: string): string {
  return nom.replace(/(\d) (?=[a-zA-Zµ%])/g, "$1\u00a0");
}

type Tri = "gravite" | "frequence";

function trier(effets: EffetIndesirable[], tri: Tri): EffetIndesirable[] {
  const g = (e: EffetIndesirable) => GRAVITES.indexOf(e.gravite);
  const f = (e: EffetIndesirable) => ORDRE.indexOf(e.frequence);
  return [...effets].sort((a, b) => (tri === "gravite" ? g(a) - g(b) || f(a) - f(b) : f(a) - f(b) || g(a) - g(b)));
}

/** Cinq barres montantes, comme un niveau de signal. */
function Frequencemetre({ frequence }: { frequence: Frequence }) {
  const { cran } = FREQUENCES[frequence];
  return (
    <span className="flex h-5 shrink-0 items-end gap-[3px]" aria-hidden="true">
      {[1, 2, 3, 4, 5].map((n) => (
        <span
          key={n}
          className={`w-[5px] rounded-full ${n <= cran ? "bg-[#7a45b8]" : "bg-[#e6dcf2]"}`}
          style={{ height: `${28 + n * 14.4}%` }}
        />
      ))}
    </span>
  );
}

function BadgeGravite({ gravite }: { gravite: Gravite }) {
  const s = STYLE_GRAVITE[gravite];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border border-dashed px-2.5 py-1 text-[13px] whitespace-nowrap ${s.badge}`}>
      <span aria-hidden="true" className="text-[10px]">
        {s.symbole}
      </span>
      <span className="sr-only">Gravité estimée : </span>
      {gravite}
    </span>
  );
}

/** Ce qui vient de la notice et ce que PharmaVigil estime. */
function Provenance() {
  return (
    <dl className="grid gap-4 md:grid-cols-2">
      <div className="ombre flex gap-4 rounded-3xl border border-[#dccbf2] bg-white p-5 sm:p-6">
        <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-[#7a45b8] text-white">
          <Icone nom="sceau" />
        </span>
        <div>
          <dt className="font-titre text-lg">Donnée officielle</dt>
          <dd className="mt-1 text-[15px] leading-relaxed text-encre-2">
            L'effet, sa fréquence et la classe d'organes sont repris de la notice (ANSM ou EMA).
          </dd>
        </div>
      </div>
      <div className="flex gap-4 rounded-3xl border border-dashed border-[#c9aee6] bg-white/60 p-5 sm:p-6">
        <span className="grid size-11 shrink-0 place-items-center rounded-2xl border border-dashed border-[#c9aee6] text-[#7a45b8]">
          <Icone nom="estimation" />
        </span>
        <div>
          <dt className="font-titre text-lg">Estimation de PharmaVigil</dt>
          <dd className="mt-1 text-[15px] leading-relaxed text-encre-2">
            La gravité est calculée automatiquement par mots-clés. Elle n'est pas écrite dans la notice.
          </dd>
        </div>
      </div>
    </dl>
  );
}

function CarteEffet({ e, rang }: { e: EffetIndesirable; rang: number }) {
  return (
    <li
      className="apparait ombre flex flex-col rounded-3xl border border-trait bg-white p-5 transition duration-300 hover:-translate-y-1 hover:border-[#d3bdee]"
      style={{ animationDelay: `${Math.min(rang, 8) * 0.04}s` }}
    >
      <div className="flex items-start gap-3.5">
        <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-[#f3eafd] text-[#7a45b8]">
          <Icone nom={iconeOrgane(e.classe_organe)} className="size-[1.35rem]" />
        </span>
        <div className="min-w-0">
          <h4 className="font-sans text-[17px] leading-snug font-medium tracking-normal break-words first-letter:uppercase">{e.effet}</h4>
          {e.classe_organe && <p className="mt-1 text-[13px] leading-snug text-encre-2">{e.classe_organe}</p>}
        </div>
      </div>
      <div className="mt-auto flex flex-wrap items-center justify-between gap-x-3 gap-y-2.5 pt-5">
        <span className="flex items-center gap-2.5">
          <Frequencemetre frequence={e.frequence} />
          <span className="text-sm leading-tight">
            <span className="block first-letter:uppercase">{e.frequence}</span>
            {FREQUENCES[e.frequence].cran > 0 && (
              <span className="block text-xs text-encre-2 tabular-nums">{FREQUENCES[e.frequence].definition}</span>
            )}
          </span>
        </span>
        <BadgeGravite gravite={e.gravite} />
      </div>
    </li>
  );
}

/** Avant la première recherche : comment lire la page. */
function Guide() {
  return (
    <div className="space-y-4">
      <section aria-labelledby="guide-frequences" className="ombre rounded-[1.75rem] border border-trait bg-white p-6 sm:p-8">
        <h2 id="guide-frequences" className="text-2xl font-light">
          Lire une fréquence
        </h2>
        <p className="mt-1.5 text-encre-2">La part des patients traités chez qui l'effet apparaît.</p>
        <ol className="mt-6 grid gap-x-6 gap-y-5 sm:grid-cols-3 lg:grid-cols-5">
          {ORDRE.filter((f) => FREQUENCES[f].cran > 0).map((f, i) => (
            <li key={f} className="apparait flex items-center gap-3.5 lg:block" style={{ animationDelay: `${0.3 + i * 0.08}s` }}>
              <Frequencemetre frequence={f} />
              <div className="lg:mt-3">
                <p className="font-titre text-lg first-letter:uppercase">{f}</p>
                <p className="text-sm text-encre-2 tabular-nums">{FREQUENCES[f].definition}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>
      <Provenance />
    </div>
  );
}

export default function SideEffectsPage() {
  const [medicaments, setMedicaments] = useState<Medicament[]>([]);
  const [saisie, setSaisie] = useState("amoxicilline");
  const [resultat, setResultat] = useState<ResultatEffets | null>(null);
  const [charge, setCharge] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [tri, setTri] = useState<Tri>("gravite");
  const [filtre, setFiltre] = useState<Gravite | "toutes">("toutes");
  const [frequence, setFrequence] = useState<Frequence | null>(null);
  const [limite, setLimite] = useState(PAR_PAGE);
  const zone = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.medicaments().then(setMedicaments).catch(() => setMedicaments([]));
  }, []);

  // sur téléphone, le résultat arrive sous l'écran : on y amène l'utilisateur
  useEffect(() => {
    if (!resultat || !zone.current || zone.current.getBoundingClientRect().top < window.innerHeight * 0.7) return;
    const calme = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    zone.current.scrollIntoView({ behavior: calme ? "auto" : "smooth" });
  }, [resultat]);

  async function chercher(nom: string) {
    if (nom.trim().length < 2) return;
    setCharge(true);
    setErreur(null);
    try {
      setResultat(await api.effets(nom.trim()));
      setFiltre("toutes");
      setFrequence(null);
      setLimite(PAR_PAGE);
    } catch (err) {
      setResultat(null);
      setErreur(err instanceof Error ? err.message : String(err));
    } finally {
      setCharge(false);
    }
  }

  function choisir(nom: string) {
    setSaisie(nom);
    void chercher(nom);
  }

  // chaque filtre compte les effets retenus par l'autre
  const compte = useMemo(() => {
    const gravites: Record<string, number> = { toutes: 0 };
    const frequences: Record<string, number> = {};
    for (const e of resultat?.effets ?? []) {
      if (!frequence || e.frequence === frequence) {
        gravites.toutes += 1;
        gravites[e.gravite] = (gravites[e.gravite] ?? 0) + 1;
      }
      if (filtre === "toutes" || e.gravite === filtre) frequences[e.frequence] = (frequences[e.frequence] ?? 0) + 1;
    }
    return { gravites, frequences };
  }, [resultat, filtre, frequence]);
  const lignes = useMemo(
    () =>
      trier(
        (resultat?.effets ?? []).filter(
          (e) => (filtre === "toutes" || e.gravite === filtre) && (!frequence || e.frequence === frequence),
        ),
        tri,
      ),
    [resultat, tri, filtre, frequence],
  );
  const groupes = useMemo(() => {
    const g: { titre: string; total: number; effets: EffetIndesirable[] }[] = [];
    const cle = (e: EffetIndesirable) => (tri === "gravite" ? e.gravite : e.frequence);
    for (const e of lignes.slice(0, limite)) {
      if (g.at(-1)?.titre !== cle(e)) g.push({ titre: cle(e), total: lignes.filter((x) => cle(x) === cle(e)).length, effets: [] });
      g.at(-1)!.effets.push(e);
    }
    return g;
  }, [lignes, limite, tri]);

  const trouve = resultat && resultat.nb_effets > 0 ? resultat : null;
  const message = erreur ?? (trouve ? null : resultat?.message);
  // plusieurs extraits d'une même page : un seul lien
  const sources = (trouve?.sources ?? []).filter(
    (s, i, toutes) => toutes.findIndex((x) => x.url === s.url && x.page === s.page) === i,
  );
  const presentes = ORDRE.filter((f) => trouve?.effets.some((e) => e.frequence === f));
  const maximum = Math.max(1, ...Object.values(compte.frequences));

  return (
    <section>
      <div aria-hidden="true" className="fond-lavande absolute inset-x-0 -top-40 -z-10 h-[56rem]" />

      <div className="relative z-10 grid items-center gap-x-8 sm:-mt-6 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <div>
          <h1 className="text-[2.6rem] leading-[1.02] font-light sm:text-6xl lg:text-[4.25rem]">Effets indésirables</h1>
          <p className="mt-5 max-w-[46ch] text-pretty text-encre-2 sm:text-lg">
            Tous les effets listés dans la notice officielle, classés par fréquence et par gravité estimée.
          </p>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void chercher(saisie);
            }}
            className="relative mt-8 flex items-center gap-2 rounded-[1.75rem] bg-white p-2.5 shadow-[0_26px_60px_-30px_rgb(74_30_120/0.6)] ring-1 ring-[#e0d0f3] transition-shadow focus-within:ring-2 focus-within:ring-[#a97fdc]"
          >
            <Autocompletion
              id="medicament"
              libelle="Nom du médicament"
              valeur={saisie}
              changer={setSaisie}
              choisir={choisir}
              medicaments={medicaments}
            />
            <button type="submit" disabled={charge} className="btn btn-framboise h-14 shrink-0 rounded-[1.25rem] px-5 text-base sm:px-8">
              {charge ? <span className="size-5 animate-spin rounded-full border-2 border-white/40 border-t-white" aria-hidden="true" /> : null}
              {charge ? "Lecture…" : "Afficher"}
            </button>
          </form>
          <ul aria-label="Exemples" className="mt-5 flex flex-wrap gap-2">
            {EXEMPLES.map((nom) => (
              <li key={nom}>
                <button type="button" disabled={charge} onClick={() => choisir(nom)} className="btn btn-doux">
                  {nom}
                </button>
              </li>
            ))}
          </ul>
        </div>
        <SigneAlerte className="order-first mx-auto -mb-2 w-60 sm:w-80 lg:order-none lg:-my-10 lg:w-full lg:max-w-[33rem]" />
      </div>

      <div ref={zone} aria-live="polite" aria-busy={charge} className="mt-10 scroll-mt-5 lg:mt-12">
        {message && (
          <p className="apparait ombre mb-4 flex items-center gap-4 rounded-3xl border border-trait bg-white p-6 text-lg">
            <Icone nom="info" className="size-7 text-framboise" />
            {message}
          </p>
        )}
        {charge && !trouve && (
          <div className="grid gap-4 lg:grid-cols-2" role="status" aria-label="Lecture de la notice">
            <div className="attend h-72 rounded-[1.75rem]" />
            <div className="attend h-72 rounded-[1.75rem]" />
          </div>
        )}
        {!trouve && !charge && <Guide />}

        {trouve && (
          <div key={trouve.drug} className={`space-y-4 transition-opacity ${charge ? "opacity-40" : ""}`}>
            <div className="grid gap-4 lg:grid-cols-2">
              <div className="apparait ombre flex flex-col rounded-[1.75rem] border border-trait bg-white p-6 sm:p-8">
                <p className="flex w-fit items-center gap-2 rounded-full bg-[#7a45b8] py-1.5 pr-3.5 pl-2.5 text-sm text-white">
                  <Icone nom="sceau" className="size-[1.1rem]" />
                  {trouve.doc_type === "rcp" ? "RCP officiel" : "Notice officielle"} · {trouve.source}
                </p>
                <h2 className="mt-5 text-3xl leading-[1.1] font-light text-balance sm:text-[2.6rem]">
                  {insecable(trouve.drug_name ?? trouve.drug)}
                </h2>
                {trouve.revision_date && <p className="mt-3 text-encre-2">Révisé le {dateLongue(trouve.revision_date)}</p>}
                <div className="mt-auto flex flex-wrap items-end justify-between gap-5 pt-8">
                  <p className="leading-none">
                    <span className="font-titre text-5xl font-light">{trouve.nb_effets}</span>
                    <span className="ml-2 text-encre-2">effets listés</span>
                  </p>
                  <ul className="flex flex-wrap gap-2" aria-label="Sources">
                    {sources.map((s, i) => (
                      <li key={s.chunk_id}>
                        <a className="btn btn-doux" href={s.url} title={s.reference} target="_blank" rel="noreferrer">
                          <Icone nom="lien" className="size-4" />
                          {s.page ? `Source, page ${s.page}` : sources.length > 1 ? `Source ${i + 1}` : "Voir la source"}
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>

              <div className="apparait ombre rounded-[1.75rem] border border-trait bg-white p-6 sm:p-8" style={{ animationDelay: "0.1s" }}>
                <h3 className="text-xl font-light">Répartition par fréquence</h3>
                <p className="mt-1 text-sm text-encre-2">Cliquez sur une ligne pour filtrer les effets.</p>
                <ul className="-mx-3 mt-4 space-y-0.5">
                  {presentes.map((f, i) => {
                    const n = compte.frequences[f] ?? 0;
                    return (
                      <li key={f}>
                        <button
                          type="button"
                          aria-pressed={frequence === f}
                          onClick={() => {
                            setFrequence(frequence === f ? null : f);
                            setLimite(PAR_PAGE);
                          }}
                          className={`grid w-full grid-cols-[8.5rem_minmax(0,1fr)_2rem] items-center gap-3 rounded-2xl px-3 py-2 text-left transition sm:grid-cols-[11rem_minmax(0,1fr)_2rem] ${
                            frequence === f ? "bg-[#f3eafd]" : "hover:bg-[#faf6fe]"
                          } ${frequence && frequence !== f ? "opacity-55" : ""}`}
                        >
                          <span className="text-[15px] leading-tight">
                            <span className="block first-letter:uppercase">{f}</span>
                            <span className="text-xs text-encre-2 tabular-nums">{FREQUENCES[f].definition}</span>
                          </span>
                          <span className="h-2 overflow-hidden rounded-full bg-[#f1eaf8]">
                            <span
                              className={`remplit block h-full rounded-full transition-[width] duration-500 ${FREQUENCES[f].cran ? "bg-linear-to-r from-[#7a45b8] to-[#b184e6]" : "bg-[#cbbcdc]"}`}
                              style={{ width: `${(n / maximum) * 100}%`, animationDelay: `${0.25 + i * 0.07}s` }}
                            />
                          </span>
                          <span className="text-right font-titre text-lg">{n}</span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              </div>
            </div>

            <Provenance />
            {trouve.methode === "texte" && (
              <p className="flex items-start gap-3 px-2 text-sm text-encre-2">
                <Icone nom="info" className="size-5" />
                Cette notice n'a pas de tableau : les effets sont extraits de son texte. Certains libellés peuvent être coupés et certaines fréquences manquer. Vérifiez dans la source.
              </p>
            )}

            <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-5 pt-8">
              <fieldset>
                <legend className="flex items-center gap-2 pb-2.5 text-sm text-encre-2">
                  <Icone nom="estimation" className="size-4 text-[#7a45b8]" />
                  Gravité estimée
                </legend>
                <div className="flex flex-wrap gap-2">
                  {(["toutes", ...GRAVITES] as const).map((g) => (
                    <button
                      key={g}
                      type="button"
                      aria-pressed={filtre === g}
                      onClick={() => {
                        setFiltre(g);
                        setLimite(PAR_PAGE);
                      }}
                      className="btn btn-doux"
                    >
                      {g !== "toutes" && (
                        <span aria-hidden="true" className="text-[10px]">
                          {STYLE_GRAVITE[g].symbole}
                        </span>
                      )}
                      {g}
                      <span className="tabular-nums opacity-70">{compte.gravites[g] ?? 0}</span>
                    </button>
                  ))}
                </div>
              </fieldset>
              <fieldset>
                <legend className="pb-2.5 text-sm text-encre-2">Trier par</legend>
                <div className="flex flex-wrap gap-2">
                  {(["gravite", "frequence"] as const).map((x) => (
                    <button key={x} type="button" aria-pressed={tri === x} onClick={() => setTri(x)} className="btn btn-doux">
                      {x === "gravite" ? "gravité" : "fréquence"}
                    </button>
                  ))}
                </div>
              </fieldset>
            </div>

            {lignes.length === 0 && (
              <p className="rounded-3xl border border-dashed border-[#c9aee6] p-8 text-center text-encre-2">
                Aucun effet ne correspond à ces filtres.{" "}
                <button
                  type="button"
                  className="text-framboise underline underline-offset-4"
                  onClick={() => {
                    setFiltre("toutes");
                    setFrequence(null);
                  }}
                >
                  Tout afficher
                </button>
              </p>
            )}
            {groupes.map((g) => (
              <section key={`${tri}-${g.titre}`} className="pt-3" aria-label={g.titre}>
                <h3 className="flex items-baseline gap-2.5 text-2xl font-light">
                  <span className="inline-block first-letter:uppercase">{g.titre}</span>
                  <span className="font-sans text-base tracking-normal text-encre-2 tabular-nums">{g.total}</span>
                </h3>
                <ul className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
                  {g.effets.map((e, i) => (
                    <CarteEffet key={`${e.effet}-${e.frequence}-${e.classe_organe}-${i}`} e={e} rang={i} />
                  ))}
                </ul>
              </section>
            ))}
            {lignes.length > limite && (
              <div className="flex justify-center pt-6">
                <button type="button" onClick={() => setLimite(Infinity)} className="btn btn-principal h-12 px-7 text-[15px]">
                  Afficher les {lignes.length - limite} autres effets
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
