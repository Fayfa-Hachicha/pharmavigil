// Un échange du chat : question, étapes de l'agent, réponse citée, refus ou erreur, et sources officielles.
import { Fragment, type ReactNode, useEffect, useRef, useState } from "react";

import type { ReponseChat, SourceCitee } from "../api";
import { Icone, type NomIcone } from "./Icones";
import { Logo } from "./Illustrations";
import { Niveau, STYLES } from "./Niveau";

const TYPES_DOCUMENT: Record<string, string> = { rcp: "RCP", notice: "Notice", thesaurus: "Thésaurus des interactions" };

/** Lien vers la notice, ouvert à la bonne page quand c'est un PDF (EMA). */
export function lienSource(s: SourceCitee): string | null {
  if (!s.url) return null;
  if (s.page && /\.pdf($|[?#])/i.test(s.url) && !s.url.includes("#")) return `${s.url}#page=${s.page}`;
  return s.url;
}

/** Découpe le texte autour des citations : « [1] », « [1, 3] », « [2][4] ». */
export function decouperCitations(texte: string): (string | number[])[] {
  const morceaux: (string | number[])[] = [];
  const motif = /\[(\d+(?:\s*[,;]\s*\d+)*)\]/g;
  let debut = 0;
  for (const m of texte.matchAll(motif)) {
    if (m.index > debut) morceaux.push(texte.slice(debut, m.index));
    morceaux.push(m[1].split(/[,;]/).map((n) => Number(n.trim())));
    debut = m.index + m[0].length;
  }
  if (debut < texte.length) morceaux.push(texte.slice(debut));
  return morceaux;
}

/** Regroupe les lignes de la réponse en paragraphes et en listes à puces (« - », « * », « • »). */
export function decouperBlocs(texte: string): { type: "p" | "ul"; lignes: string[] }[] {
  const blocs: { type: "p" | "ul"; lignes: string[] }[] = [];
  let nouveau = true;
  for (const brute of texte.split("\n")) {
    const ligne = brute.trim();
    if (!ligne) {
      nouveau = true;
      continue;
    }
    const puce = /^[-*•]\s+(.*)$/.exec(ligne);
    const type = puce ? "ul" : "p";
    const dernier = blocs.at(-1);
    // une ligne vide sépare deux paragraphes, pas deux puces
    if (dernier?.type === type && (type === "ul" || !nouveau)) dernier.lignes.push(puce ? puce[1] : ligne);
    else blocs.push({ type, lignes: [puce ? puce[1] : ligne] });
    nouveau = false;
  }
  return blocs;
}

/** « **gras** » du LLM. */
function gras(texte: string): ReactNode[] {
  return texte
    .split(/\*\*(.+?)\*\*/g)
    .map((m, i) => (i % 2 ? <strong key={i}>{m}</strong> : <Fragment key={i}>{m}</Fragment>));
}

interface PropsTexte {
  texte: string;
  sources: SourceCitee[];
  active: number | null;
  surCitation: (n: number) => void;
}

function LigneCitee({ texte, sources, active, surCitation }: PropsTexte) {
  const connus = new Set(sources.map((s) => s.numero));
  const morceaux = decouperCitations(texte);
  // une citation ne passe pas seule à la ligne : elle reste collée au dernier mot qui la précède
  const colle = morceaux.map((m, i) => (typeof m === "string" && Array.isArray(morceaux[i + 1]) ? (/[^\s*]+\s?$/.exec(m)?.[0] ?? "") : ""));
  return morceaux.map((m, i) =>
    typeof m === "string" ? (
      <Fragment key={i}>{gras(m.slice(0, m.length - colle[i].length))}</Fragment>
    ) : (
      <span key={i} className="whitespace-nowrap">
        {colle[i - 1]}
        {m.map((n) =>
          connus.has(n) ? (
            <button
              key={n}
              type="button"
              onClick={() => surCitation(n)}
              aria-label={`Voir la source ${n}`}
              aria-pressed={active === n}
              className={`mx-0.5 inline-flex h-5 min-w-5 items-center justify-center rounded-md px-1 align-[0.1em] text-[11px] font-semibold transition-colors ${
                active === n ? "bg-framboise text-white" : "bg-lavande text-violet hover:bg-violet hover:text-white"
              }`}
            >
              {n}
            </button>
          ) : (
            <span key={n} className="mx-0.5 text-xs text-encre-2">
              [{n}]
            </span>
          ),
        )}
      </span>
    ),
  );
}

function TexteCite(props: PropsTexte) {
  return (
    <div className="max-w-[68ch] space-y-4 text-base sm:text-[17px] leading-[1.7]">
      {/* le LLM met parfois des espaces fines (« 50 kg »), presque invisibles dans la police de l'interface */}
      {decouperBlocs(props.texte.replace(/[\u2009\u202f]/g, "\u00a0")).map((b, i) =>
        b.type === "ul" ? (
          <ul key={i} className="list-disc space-y-2 pl-5 marker:text-framboise">
            {b.lignes.map((l, k) => (
              <li key={k} className="pl-1">
                <LigneCitee {...props} texte={l} />
              </li>
            ))}
          </ul>
        ) : (
          <p
            key={i}
            className={`whitespace-pre-wrap ${
              b.lignes[0].startsWith("Ces informations proviennent des notices") ? "text-sm text-encre-2" : ""
            }`}
          >
            <LigneCitee {...props} texte={b.lignes.join("\n")} />
          </p>
        ),
      )}
    </div>
  );
}

/** « RCP · ANSM · page 12 » */
function origine(s: SourceCitee): string {
  return [s.doc_type ? (TYPES_DOCUMENT[s.doc_type] ?? s.doc_type) : null, s.source, s.page ? `page ${s.page}` : null]
    .filter(Boolean)
    .join(" · ");
}

/** Source repliée (nom, document) ; dépliée quand elle est choisie. */
function CarteSource({ source, active, surClic }: { source: SourceCitee; active: boolean; surClic: () => void }) {
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (active) ref.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [active]);
  const lien = lienSource(source);
  return (
    <li
      ref={ref}
      className={`scroll-my-4 rounded-2xl border bg-white transition-[border-color,box-shadow] ${
        active ? "border-violet/30 ombre" : "border-trait hover:border-violet/30"
      }`}
    >
      <button type="button" onClick={surClic} aria-expanded={active} className="flex w-full items-start gap-3 rounded-2xl p-4 text-left">
        <span
          className={`grid size-7 shrink-0 place-items-center rounded-lg text-xs font-semibold transition-colors ${
            active ? "bg-framboise text-white" : "bg-lavande text-violet"
          }`}
        >
          {source.numero}
        </span>
        <span className="min-w-0 flex-1 break-words">
          <span className={`block text-[15px] font-medium leading-snug ${active ? "" : "line-clamp-2"}`}>
            {source.drug_name ?? source.reference}
          </span>
          <span className="mt-1 block text-[13px] text-encre-2">{origine(source)}</span>
        </span>
      </button>
      {active && (
        <div className="px-4 pb-4 text-sm leading-relaxed">
          {source.section && <p className="font-medium text-violet">{source.section}</p>}
          <blockquote className="mt-2 rounded-xl bg-[#faf7fe] p-3.5">« {source.extrait} »</blockquote>
          {lien && (
            <a href={lien} target="_blank" rel="noreferrer" className="btn btn-doux mt-3">
              <Icone nom="lien" className="size-4" />
              {source.doc_type === "thesaurus"
                ? "Site de l'ANSM"
                : `Ouvrir la notice${source.page ? ` (page ${source.page})` : ""}`}
            </a>
          )}
        </div>
      )}
    </li>
  );
}

export function ListeSources({
  sources,
  active,
  choisir,
}: {
  sources: SourceCitee[];
  active: number | null;
  choisir: (n: number) => void;
}) {
  return (
    <ol className="space-y-2.5">
      {sources.map((s) => (
        <CarteSource key={s.numero} source={s} active={active === s.numero} surClic={() => choisir(s.numero)} />
      ))}
    </ol>
  );
}

/** Copie la réponse avec la liste de ses sources. */
function BoutonCopier({ reponse }: { reponse: ReponseChat }) {
  const [etat, setEtat] = useState<"" | "copie" | "echec">("");
  async function copier() {
    const sources = reponse.sources.map((s) => {
      const lien = lienSource(s);
      return `[${s.numero}] ${s.reference}${lien ? ` - ${lien}` : ""}`;
    });
    try {
      await navigator.clipboard.writeText([reponse.reponse, ...(sources.length ? ["", ...sources] : [])].join("\n"));
      setEtat("copie");
    } catch {
      setEtat("echec");
    }
    setTimeout(() => setEtat(""), 2000);
  }
  return (
    <button
      type="button"
      onClick={() => void copier()}
      className="btn btn-doux"
    >
      <Icone nom={etat === "copie" ? "coche" : "copier"} className="size-4" />
      {etat === "copie" ? "Copié" : etat === "echec" ? "Copie impossible" : "Copier"}
    </button>
  );
}

/** En-tête d'une carte de l'agent. */
function EnTete({ titre, detail, icone }: { titre: string; detail?: string; icone?: NomIcone }) {
  return (
    <header className="flex items-center gap-3">
      <span className="grid size-10 shrink-0 place-items-center rounded-2xl bg-lavande text-violet">
        {icone ? <Icone nom={icone} className="size-5" /> : <Logo />}
      </span>
      <div className="min-w-0">
        <h3 className="font-titre text-lg leading-tight">{titre}</h3>
        {detail && <p className="mt-0.5 text-[13px] text-encre-2 tabular-nums">{detail}</p>}
      </div>
    </header>
  );
}

const CARTE = "apparait ombre rounded-[1.75rem] border border-trait bg-white p-5 sm:p-8";

/** Attente : étapes terminées de l'agent (reçues en direct), temps écoulé et place de la réponse. */
export function Attente({ etapes }: { etapes: string[] }) {
  const [secondes, setSecondes] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setSecondes((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className={CARTE}>
      <div className="flex items-center justify-between gap-4">
        <EnTete titre="L'agent consulte les notices" />
        <span aria-hidden="true" className="text-sm text-encre-2 tabular-nums">
          {secondes} s
        </span>
      </div>
      <ol className="mt-6 space-y-3">
        {etapes.map((e) => (
          <li key={e} className="apparait flex items-center gap-3 text-[15px]">
            <span className="grid size-5 shrink-0 place-items-center rounded-full bg-violet text-white">
              <Icone nom="coche" className="size-3" />
            </span>
            {e}
          </li>
        ))}
        <li className="flex items-center gap-3 text-[15px] text-encre-2">
          <span aria-hidden="true" className="tourne size-5 shrink-0 rounded-full border-2 border-lavande border-t-framboise" />
          {etapes.length ? "Étape suivante…" : "Envoi de la question…"}
        </li>
      </ol>
      <div aria-hidden="true" className="mt-7 space-y-3">
        <div className="reflet h-3 w-full rounded-full" />
        <div className="reflet h-3 w-11/12 rounded-full" />
        <div className="reflet h-3 w-3/5 rounded-full" />
      </div>
    </div>
  );
}

/** Panne du serveur ou du LLM : ce qui se passe, et un moyen de recommencer. */
export function Erreur({ message, reessayer }: { message: string; reessayer?: () => void }) {
  return (
    <div role="alert" className="apparait rounded-[1.75rem] border border-[#f3c3d6] bg-[#fff7fa] p-5 sm:p-8">
      <EnTete titre="La question n'a pas abouti" icone="alerte" />
      <p className="mt-4 break-words leading-relaxed">{message}</p>
      {reessayer && (
        <button type="button" onClick={reessayer} className="btn btn-violet mt-5 h-11 px-5 text-[15px]">
          <Icone nom="relancer" className="size-4" />
          Réessayer
        </button>
      )}
    </div>
  );
}

/** Refus de l'agent (agent/nodes/abstain.py) : une issue normale, pas une erreur. */
const REFUS: Record<string, { titre: string; icone: NomIcone }> = {
  hors_sujet: { titre: "Question hors du sujet", icone: "info" },
  personnalise: { titre: "À voir avec un professionnel", icone: "bouclier" },
  citations_invalides: { titre: "Réponse non vérifiable", icone: "bouclier" },
};
const ABSENT = { titre: "Absent des notices", icone: "loupe" } as const;

const TYPES_QUESTION: Record<string, string> = {
  info_generale: "Information sur le médicament",
  interaction: "Interaction",
  effets_indesirables: "Effets indésirables",
};

/** Sources montrées sous la réponse ; les suivantes sont dans le panneau. */
const NB_APERCU = 4;

export function Reponse({
  reponse,
  active,
  ouvert,
  choisir,
  basculer,
}: {
  reponse: ReponseChat;
  active: number | null;
  ouvert: boolean;
  choisir: (n: number) => void;
  basculer: () => void;
}) {
  const { sources } = reponse;
  const corps = <TexteCite texte={reponse.reponse} sources={sources} active={active} surCitation={choisir} />;
  const duree = `${Math.max(1, Math.round(reponse.duree_ms / 1000))} s`;

  if (reponse.abstention) {
    return (
      <div className={CARTE}>
        <EnTete {...(REFUS[reponse.abstention] ?? ABSENT)} />
        <div className="mt-5">{corps}</div>
      </div>
    );
  }
  return (
    <div className={CARTE}>
      <EnTete
        titre={sources.length ? "Réponse sourcée" : "Réponse"}
        detail={[reponse.type_question && TYPES_QUESTION[reponse.type_question], duree].filter(Boolean).join(" · ")}
      />
      {sources.map(
        (s) =>
          s.niveau &&
          s.paire && (
            <div key={s.numero} className={`mt-6 rounded-2xl bg-linear-to-r ${STYLES[s.niveau].fond} to-white p-5`}>
              <Niveau paire={s.paire} niveau={s.niveau} libelle={s.libelle_niveau ?? s.niveau} />
            </div>
          ),
      )}
      <div className="mt-6">{corps}</div>

      {sources.length > 0 && (
        <section aria-label="Sources de la réponse" className={`mt-8 border-t border-trait pt-5 ${ouvert ? "max-lg:hidden" : ""}`}>
          <ul className="grid gap-2.5 sm:grid-cols-2">
            {sources.slice(0, NB_APERCU).map((s) => (
              <li key={s.numero} className="min-w-0">
                <button
                  type="button"
                  onClick={() => choisir(s.numero)}
                  aria-pressed={active === s.numero}
                  className={`flex w-full items-center gap-3 rounded-2xl border p-3 text-left transition-colors ${
                    active === s.numero ? "border-violet/40 bg-[#faf7fe]" : "border-trait hover:border-violet/40 hover:bg-[#faf7fe]"
                  }`}
                >
                  <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-lavande text-xs font-semibold text-violet">{s.numero}</span>
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium">{s.drug_name ?? s.reference}</span>
                    <span className="block truncate text-[13px] text-encre-2">{origine(s)}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <BoutonCopier reponse={reponse} />
        {sources.length > 0 && (
          <button type="button" onClick={basculer} aria-expanded={ouvert} className="btn btn-doux">
            <Icone nom="livre" className="size-4" />
            {sources.length > 1 ? `Les ${sources.length} sources` : "La source"}
          </button>
        )}
      </div>
      {/* petit écran : pas de panneau latéral, les sources suivent la réponse */}
      {ouvert && (
        <div className="mt-4 lg:hidden">
          <ListeSources sources={sources} active={active} choisir={choisir} />
        </div>
      )}
    </div>
  );
}
