// Page chat (plan, section 6, partie de Yosra) : conversation avec l'agent LangGraph (POST /api/chat/stream),
// étapes du graphe affichées en direct, citations [n] cliquables et panneau latéral des sources
// (extrait, rubrique, page, lien vers la notice).
import { type FormEvent, Fragment, type ReactNode, useEffect, useRef, useState } from "react";

import { chatEnFlux, type ReponseChat, type SourceCitee } from "../api";
import { GeluleOuverte, Icone, type NomIcone } from "../components/Illustrations";
import { Niveau } from "../components/Niveau";

interface Echange {
  id: number;
  question: string;
  etapes: string[];
  reponse: ReponseChat | null;
  erreur: string | null;
}

const EXEMPLES: { theme: string; question: string; icone: NomIcone; teinte: string }[] = [
  {
    theme: "Posologie",
    question: "Quelle est la posologie du paracétamol chez l'adulte ?",
    icone: "gelule",
    teinte: "bg-[#ffe9d6] text-[#9a4308]",
  },
  {
    theme: "Interaction",
    question: "Puis-je prendre de l'ibuprofène avec de la warfarine ?",
    icone: "interaction",
    teinte: "bg-[#ffe0eb] text-[#a8144f]",
  },
  {
    theme: "Contre-indications",
    question: "Quelles sont les contre-indications de l'ibuprofène ?",
    icone: "interdit",
    teinte: "bg-[#eae2ff] text-[#5a2a9a]",
  },
  {
    theme: "Grossesse",
    question: "Peut-on prendre de la metformine pendant la grossesse ?",
    icone: "coeur",
    teinte: "bg-[#d6f3f8] text-[#0a5f73]",
  },
];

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
  return decouperCitations(texte).map((m, i) =>
    typeof m === "string" ? (
      <Fragment key={i}>{gras(m)}</Fragment>
    ) : (
      <Fragment key={i}>
        {m.map((n) =>
          connus.has(n) ? (
            <button
              key={n}
              type="button"
              onClick={() => surCitation(n)}
              aria-label={`Voir la source ${n}`}
              className={`mx-0.5 inline-flex h-[1.15rem] min-w-[1.15rem] items-center justify-center rounded-full px-1 align-[0.12em] text-[11px] font-medium transition-colors ${
                active === n ? "bg-framboise text-white" : "text-[#a8144f] ring-1 ring-framboise/40 hover:bg-framboise hover:text-white"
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
      </Fragment>
    ),
  );
}

function TexteCite(props: PropsTexte) {
  return (
    <div className="max-w-[68ch] space-y-3 text-base leading-[1.7]">
      {decouperBlocs(props.texte).map((b, i) =>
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

/** Source repliée (nom, document, début de l'extrait) ; dépliée quand elle est choisie. */
function CarteSource({ source, active, surClic }: { source: SourceCitee; active: boolean; surClic: () => void }) {
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (active) ref.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [active]);
  const lien = lienSource(source);
  const details = [
    source.source,
    source.doc_type ? (TYPES_DOCUMENT[source.doc_type] ?? source.doc_type) : null,
    source.page ? `page ${source.page}` : null,
  ].filter(Boolean);
  return (
    <li
      ref={ref}
      className={`rounded-2xl transition-colors ${active ? "ring-1 ring-framboise/30" : "hover:bg-plan"}`}
    >
      <button type="button" onClick={surClic} aria-expanded={active} className="flex w-full items-start gap-3 rounded-2xl p-3 text-left">
        <span
          className={`mt-px flex size-5 shrink-0 items-center justify-center rounded-full text-xs font-medium ${
            active ? "bg-framboise text-white" : "text-[#a8144f] ring-1 ring-framboise/40"
          }`}
        >
          {source.numero}
        </span>
        <span className="min-w-0 flex-1 break-words">
          <span className={`block text-[15px] font-medium leading-snug ${active ? "" : "line-clamp-1"}`}>
            {source.drug_name ?? source.reference}
          </span>
          {details.length > 0 && <span className="mt-0.5 block text-[13px] text-encre-2">{details.join(" · ")}</span>}
        </span>
      </button>
      {active && (
        <div className="pb-4 pl-11 pr-4 text-sm leading-relaxed">
          {source.section && <p className="text-[13px] text-encre-2">{source.section}</p>}
          <blockquote className="mt-2">« {source.extrait} »</blockquote>
          {lien && (
            <a
              href={lien}
              target="_blank"
              rel="noreferrer"
              className="mt-2 inline-block font-medium text-[#a8144f] underline decoration-framboise/40 underline-offset-4 hover:decoration-framboise"
            >
              {source.doc_type === "thesaurus"
                ? "Site de l'ANSM"
                : `Ouvrir la notice${source.page ? ` (page ${source.page})` : ""}`}{" "}
              ↗
            </a>
          )}
        </div>
      )}
    </li>
  );
}

/** Étape en cours de l'agent, sur une seule ligne. */
function Etapes({ etapes }: { etapes: string[] }) {
  return (
    <p className="flex items-center gap-3 text-encre-2">
      <span aria-hidden className="size-2.5 shrink-0 animate-pulse rounded-full bg-framboise" />
      {etapes.at(-1) ?? "Envoi de la question"}…
    </p>
  );
}

/** Questions d'exemple avec leur icône (accueil et réponses impossibles). */
function Suggestions({ envoyer, enCours, classe }: { envoyer: (q: string) => void; enCours: boolean; classe: string }) {
  return (
    <ul aria-label="Exemples de questions" className={`grid w-full gap-2 text-left sm:grid-cols-2 ${classe}`}>
      {EXEMPLES.map((ex) => (
        <li key={ex.theme}>
          <button
            type="button"
            disabled={enCours}
            onClick={() => envoyer(ex.question)}
            className="flex h-full w-full items-start gap-3 rounded-2xl p-3 text-left transition-colors hover:bg-plan"
          >
            <span className={`flex size-9 shrink-0 items-center justify-center rounded-full ${ex.teinte}`}>
              <Icone nom={ex.icone} />
            </span>
            <span className="min-w-0">
              <span className="block text-[15px] font-medium">{ex.theme}</span>
              <span className="mt-0.5 block text-pretty text-sm leading-snug text-encre-2">{ex.question}</span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

const ACTION =
  "flex h-8 items-center gap-1.5 rounded-lg px-2 text-[13px] text-encre-2 transition-colors hover:bg-[#f4f4f5] hover:text-encre disabled:opacity-40";

/** Petite icône au trait (20 × 20). */
function Trait({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 20 20" className="size-[1.1rem]" aria-hidden="true">
      <path d={d} fill="none" stroke="currentColor" strokeWidth="1.500" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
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
      className={ACTION}
    >
      <Trait d="M7.500 7.500h9v9h-9zM12.500 7.500v-4h-9v9h4" />
      {etat === "copie" ? "Copié" : etat === "echec" ? "Copie impossible" : "Copier"}
    </button>
  );
}

function Saisie({
  valeur,
  changer,
  soumettre,
  enCours,
}: {
  valeur: string;
  changer: (v: string) => void;
  soumettre: (e: FormEvent) => void;
  enCours: boolean;
}) {
  return (
    <form
      onSubmit={soumettre}
      className="flex items-center gap-2 rounded-full bg-surface p-1.5 shadow-[0_4px_16px_-6px_rgb(0_0_0/0.12)] ring-1 ring-[#e8e8ea] transition-shadow focus-within:ring-framboise/60"
    >
      <label htmlFor="question" className="sr-only">
        Question
      </label>
      <input
        id="question"
        value={valeur}
        onChange={(e) => changer(e.target.value)}
        autoComplete="off"
        placeholder="Posez votre question…"
        className="h-11 min-w-0 flex-1 bg-transparent px-4 text-base text-encre outline-none placeholder:text-encre-2"
      />
      <button
        type="submit"
        disabled={enCours || valeur.trim().length < 3}
        className="degrade flex size-11 shrink-0 items-center justify-center rounded-full text-white transition hover:brightness-110"
      >
        <span className="sr-only">Envoyer</span>
        <svg viewBox="0 0 20 20" className="size-5" aria-hidden="true">
          <path d="M10 16V4m-5 5 5-5 5 5" fill="none" stroke="currentColor" strokeWidth="1.600" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>
    </form>
  );
}

export default function ChatPage() {
  const [question, setQuestion] = useState("");
  const [echanges, setEchanges] = useState<Echange[]>([]);
  const [enCours, setEnCours] = useState(false);
  const [selection, setSelection] = useState<{ echange: number; numero: number | null } | null>(null);
  const dernierRef = useRef<HTMLElement>(null);
  const compteur = useRef(0);

  // Nouvelle question : la remonter en haut, pour lire la réponse depuis le début.
  useEffect(() => {
    dernierRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [echanges.length]);

  function maj(id: number, modif: (e: Echange) => Echange) {
    setEchanges((liste) => liste.map((e) => (e.id === id ? modif(e) : e)));
  }

  async function envoyer(texte: string) {
    const q = texte.trim();
    if (q.length < 3 || enCours) return;
    const id = ++compteur.current;
    setEchanges((liste) => [...liste, { id, question: q, etapes: [], reponse: null, erreur: null }]);
    setQuestion("");
    setSelection(null);
    setEnCours(true);
    try {
      const reponse = await chatEnFlux(q, (libelle) =>
        maj(id, (e) => (e.etapes.at(-1) === libelle ? e : { ...e, etapes: [...e.etapes, libelle] })),
      );
      maj(id, (e) => ({ ...e, reponse }));
    } catch (err) {
      maj(id, (e) => ({ ...e, erreur: err instanceof Error ? err.message : String(err) }));
    } finally {
      setEnCours(false);
    }
  }

  function soumettre(e: FormEvent) {
    e.preventDefault();
    void envoyer(question);
  }

  const echangeSources = echanges.find((e) => e.id === selection?.echange) ?? null;
  const sources = echangeSources?.reponse?.sources ?? [];

  const saisie = <Saisie valeur={question} changer={setQuestion} soumettre={soumettre} enCours={enCours} />;
  const listeSources = (
    <ol className="space-y-1">
      {sources.map((s) => (
        <CarteSource
          key={s.numero}
          source={s}
          active={selection?.numero === s.numero}
          surClic={() => setSelection({ echange: echangeSources!.id, numero: s.numero })}
        />
      ))}
    </ol>
  );

  if (echanges.length === 0) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center px-4 pb-8 sm:px-6">
        <GeluleOuverte className="w-full max-w-[34rem]" />
        <h1 className="-mt-2 text-balance text-center text-3xl font-light leading-[1.12] sm:text-[2.75rem]">
          Que dit la notice de votre médicament ?
        </h1>
        <p className="mt-3 text-balance text-center text-base text-encre-2">
          Réponses tirées uniquement des notices officielles (ANSM, EMA), avec leurs sources.
        </p>
        <div className="mt-8 w-full max-w-xl">{saisie}</div>
        <p className="mt-3 text-center text-[13px] text-encre-2">
          Cet outil ne remplace pas l'avis d'un médecin ou d'un pharmacien.
        </p>
        <Suggestions envoyer={(q) => void envoyer(q)} enCours={enCours} classe="mt-9 max-w-5xl lg:grid-cols-4" />
      </div>
    );
  }

  return (
    <div className="flex flex-1 lg:absolute lg:inset-0">
      <section
        className="relative flex min-h-0 min-w-0 flex-1 flex-col"
        aria-label="Conversation"
      >
        <button
          type="button"
          disabled={enCours}
          onClick={() => {
            setEchanges([]);
            setSelection(null);
          }}
          aria-label="Nouvelle conversation"
          title="Nouvelle conversation"
          className="absolute left-2 top-2 z-10 flex size-10 items-center justify-center rounded-xl text-encre-2 transition-colors hover:bg-[#f4f4f5] hover:text-encre disabled:opacity-40 lg:left-8"
        >
          <Trait d="M10 3.500H5.500a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2V10M8 12l.5-2.500 6.500-6.500 2 2-6.500 6.500z" />
        </button>
        <div className="min-h-0 flex-1 px-4 sm:px-8 lg:overflow-y-auto" aria-live="polite">
          <div className="mx-auto max-w-3xl space-y-12 pb-10 pt-14 lg:pt-8">
            {echanges.map((e, i) => {
              const actif = selection?.echange === e.id;
              return (
                <article key={e.id} ref={i === echanges.length - 1 ? dernierRef : null} className="scroll-mt-8 space-y-7">
                  <h2 className="ml-auto w-fit max-w-[80%] break-words rounded-3xl bg-[#f4f4f5] px-5 py-2.5 font-sans text-base font-normal leading-relaxed tracking-normal">
                    {e.question}
                  </h2>
                  {!e.reponse && !e.erreur && <Etapes etapes={e.etapes} />}
                  {e.erreur && <p>La question n'a pas abouti : {e.erreur}</p>}
                  {e.reponse && (
                    <div className="apparait">
                      {e.reponse.sources.map(
                        (s) =>
                          s.niveau &&
                          s.paire && (
                            <div key={s.numero} className="mb-5">
                              <Niveau compact paire={s.paire} niveau={s.niveau} libelle={s.libelle_niveau ?? s.niveau} />
                            </div>
                          ),
                      )}
                      <TexteCite
                        texte={e.reponse.reponse}
                        sources={e.reponse.sources}
                        active={actif ? (selection?.numero ?? null) : null}
                        surCitation={(n) => setSelection({ echange: e.id, numero: n })}
                      />
                      {!e.reponse.abstention && (
                        <div className="-ml-2 mt-3 flex items-center gap-1">
                          <BoutonCopier reponse={e.reponse} />
                          {e.reponse.sources.length > 0 && (
                            <button
                              type="button"
                              onClick={() => setSelection(actif ? null : { echange: e.id, numero: null })}
                              aria-expanded={actif}
                              className={ACTION}
                            >
                              <Trait d="M4 5.500h12M4 10h12M4 14.500h7" />
                              {e.reponse.sources.length} source{e.reponse.sources.length > 1 ? "s" : ""}
                            </button>
                          )}
                        </div>
                      )}
                      {/* petit écran : pas de panneau latéral, les sources suivent la réponse */}
                      {actif && sources.length > 0 && <div className="-mx-2 mt-3 lg:hidden">{listeSources}</div>}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        </div>

        <div className="sticky bottom-0 bg-surface px-4 pb-4 pt-2 sm:px-8 lg:static">
          <div className="mx-auto max-w-3xl">
            {saisie}
            <p className="mt-2.5 text-center text-xs text-encre-2">
              Cet outil ne remplace pas l'avis d'un médecin ou d'un pharmacien.
            </p>
          </div>
        </div>
      </section>

      {sources.length > 0 && (
        <aside className="apparait hidden w-80 shrink-0 overflow-y-auto border-l border-trait px-4 py-6 lg:block">
          <div className="mb-2 flex items-center justify-between pl-3">
            <h2 className="font-sans text-base font-medium tracking-normal">Sources</h2>
            <button type="button" onClick={() => setSelection(null)} aria-label="Fermer les sources" className={ACTION}>
              <Trait d="m5 5 10 10M15 5 5 15" />
            </button>
          </div>
          {listeSources}
        </aside>
      )}
    </div>
  );
}
