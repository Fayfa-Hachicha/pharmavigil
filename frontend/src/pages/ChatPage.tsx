// Page chat (plan, section 6, partie de Yosra) : conversation avec l'agent LangGraph (POST /api/chat/stream),
// étapes du graphe affichées en direct, citations [n] cliquables et panneau latéral des sources
// (extrait, rubrique, page, lien vers la notice).
import { type FormEvent, Fragment, useEffect, useRef, useState } from "react";

import { chatEnFlux, type ReponseChat, type SourceCitee } from "../api";

interface Echange {
  id: number;
  question: string;
  etapes: string[];
  reponse: ReponseChat | null;
  erreur: string | null;
}

const EXEMPLES = [
  "Quelle est la posologie du paracétamol chez l'adulte ?",
  "Quelles sont les contre-indications de l'ibuprofène ?",
  "Peut-on prendre de la metformine pendant la grossesse ?",
];

/** Titre de l'encart selon la raison d'abstention (agent/state.py). */
const TITRES_ABSTENTION: Record<string, string> = {
  hors_sujet: "Question hors du périmètre",
  personnalise: "Demande personnalisée refusée",
  erreur_llm: "Service momentanément indisponible",
  citations_invalides: "Réponse non vérifiable",
};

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

function TexteCite({
  texte,
  sources,
  active,
  surCitation,
}: {
  texte: string;
  sources: SourceCitee[];
  active: number | null;
  surCitation: (n: number) => void;
}) {
  const connus = new Set(sources.map((s) => s.numero));
  return (
    <p className="whitespace-pre-wrap leading-relaxed">
      {decouperCitations(texte).map((m, i) =>
        typeof m === "string" ? (
          <Fragment key={i}>{m}</Fragment>
        ) : (
          <Fragment key={i}>
            {m.map((n) =>
              connus.has(n) ? (
                <button
                  key={n}
                  type="button"
                  onClick={() => surCitation(n)}
                  aria-label={`Voir la source ${n}`}
                  className={`mx-0.5 inline-flex min-w-6 items-center justify-center rounded px-1 align-baseline text-xs font-semibold ${
                    active === n ? "bg-marque text-white" : "bg-marque/10 text-marque hover:bg-marque/20"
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
      )}
    </p>
  );
}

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
      onClick={surClic}
      className={`cursor-pointer rounded-md border p-3 text-sm transition-colors ${
        active ? "border-marque bg-marque/5" : "border-trait bg-surface hover:border-encre-2/40"
      }`}
    >
      <div className="flex items-start gap-2">
        <span className="rounded bg-marque px-1.5 text-xs font-semibold leading-5 text-white">{source.numero}</span>
        <div className="min-w-0 flex-1">
          <p className="font-medium">{source.drug_name ?? source.reference}</p>
          {source.section && <p className="text-encre-2">{source.section}</p>}
          {details.length > 0 && <p className="text-xs text-encre-2">{details.join(" · ")}</p>}
        </div>
      </div>
      <blockquote className="mt-2 border-l-2 border-trait pl-2 text-encre-2">« {source.extrait} »</blockquote>
      {lien && (
        <a
          href={lien}
          target="_blank"
          rel="noreferrer"
          onClick={(e) => e.stopPropagation()}
          className="mt-2 inline-block text-marque underline"
        >
          {source.doc_type === "thesaurus"
            ? "Site de l'ANSM"
            : `Ouvrir la notice${source.page ? ` (page ${source.page})` : ""}`}{" "}
          ↗
        </a>
      )}
    </li>
  );
}

export default function ChatPage() {
  const [question, setQuestion] = useState("");
  const [echanges, setEchanges] = useState<Echange[]>([]);
  const [enCours, setEnCours] = useState(false);
  const [selection, setSelection] = useState<{ echange: number; numero: number | null } | null>(null);
  const finRef = useRef<HTMLDivElement>(null);
  const compteur = useRef(0);

  useEffect(() => {
    finRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [echanges]);

  function maj(id: number, modif: (e: Echange) => Echange) {
    setEchanges((liste) => liste.map((e) => (e.id === id ? modif(e) : e)));
  }

  async function envoyer(texte: string) {
    const q = texte.trim();
    if (q.length < 3 || enCours) return;
    const id = ++compteur.current;
    setEchanges((liste) => [...liste, { id, question: q, etapes: [], reponse: null, erreur: null }]);
    setQuestion("");
    setEnCours(true);
    try {
      const reponse = await chatEnFlux(q, (libelle) =>
        maj(id, (e) => (e.etapes.at(-1) === libelle ? e : { ...e, etapes: [...e.etapes, libelle] })),
      );
      maj(id, (e) => ({ ...e, reponse }));
      setSelection({ echange: id, numero: null });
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

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <section className="flex min-w-0 flex-col">
        <h1 className="text-2xl font-semibold">Poser une question sur un médicament</h1>
        <p className="mt-1 text-sm text-encre-2">
          Réponses tirées uniquement des notices officielles (ANSM, EMA), avec leurs sources. Cet outil ne remplace pas
          l'avis d'un médecin ou d'un pharmacien.
        </p>

        <div className="mt-4 flex-1 space-y-6" aria-live="polite">
          {echanges.length === 0 && (
            <div className="rounded-md border border-dashed border-trait p-4">
              <p className="text-sm text-encre-2">Exemples de questions :</p>
              <ul className="mt-2 flex flex-wrap gap-2">
                {EXEMPLES.map((ex) => (
                  <li key={ex}>
                    <button
                      type="button"
                      onClick={() => void envoyer(ex)}
                      className="rounded-full border border-trait bg-surface px-3 py-1 text-left text-sm hover:border-marque"
                    >
                      {ex}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {echanges.map((e) => {
            const actif = selection?.echange === e.id;
            return (
              <article key={e.id} className="space-y-3">
                <p className="ml-auto w-fit max-w-[85%] rounded-lg bg-marque px-3 py-2 text-white">{e.question}</p>

                {!e.reponse && !e.erreur && (
                  <ol className="space-y-1 text-sm text-encre-2">
                    {(e.etapes.length ? e.etapes : ["Envoi de la question"]).map((et, i, tab) => (
                      <li key={i} className="flex items-center gap-2">
                        <span aria-hidden>{i === tab.length - 1 ? "…" : "✓"}</span>
                        {et}
                      </li>
                    ))}
                  </ol>
                )}

                {e.erreur && (
                  <p className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">{e.erreur}</p>
                )}

                {e.reponse && (
                  <div
                    className={`rounded-lg border p-4 ${
                      e.reponse.abstention ? "border-amber-300 bg-amber-50" : "border-trait bg-surface"
                    }`}
                  >
                    {e.reponse.abstention && (
                      <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-amber-900">
                        {TITRES_ABSTENTION[e.reponse.abstention] ?? "Information non trouvée dans les notices"}
                      </p>
                    )}
                    <TexteCite
                      texte={e.reponse.reponse}
                      sources={e.reponse.sources}
                      active={actif ? (selection?.numero ?? null) : null}
                      surCitation={(n) => setSelection({ echange: e.id, numero: n })}
                    />
                    <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-encre-2">
                      {e.reponse.sources.length > 0 && (
                        <button
                          type="button"
                          onClick={() => setSelection({ echange: e.id, numero: null })}
                          className={`underline ${actif ? "text-marque" : ""}`}
                        >
                          {e.reponse.sources.length} source{e.reponse.sources.length > 1 ? "s" : ""}
                        </button>
                      )}
                      <span>{(e.reponse.duree_ms / 1000).toFixed(1)} s</span>
                    </div>
                  </div>
                )}
              </article>
            );
          })}
          <div ref={finRef} />
        </div>

        <form onSubmit={soumettre} className="sticky bottom-0 mt-6 flex gap-2 bg-plan py-3">
          <label htmlFor="question" className="sr-only">
            Question
          </label>
          <input
            id="question"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Posez une question sur un médicament…"
            className="min-w-0 flex-1 rounded-md border border-trait bg-surface px-3 py-2"
          />
          <button
            type="submit"
            disabled={enCours || question.trim().length < 3}
            className="rounded-md bg-marque px-4 py-2 text-white disabled:opacity-50"
          >
            Envoyer
          </button>
        </form>
      </section>

      <aside className="lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:self-start lg:overflow-y-auto">
        <h2 className="text-sm font-semibold uppercase tracking-wide text-encre-2">Sources</h2>
        {sources.length === 0 ? (
          <p className="mt-2 text-sm text-encre-2">
            Les passages cités apparaîtront ici. Cliquez sur un numéro dans la réponse pour voir l'extrait.
          </p>
        ) : (
          <ol className="mt-2 space-y-2">
            {sources.map((s) => (
              <CarteSource
                key={s.numero}
                source={s}
                active={selection?.numero === s.numero}
                surClic={() => setSelection({ echange: echangeSources!.id, numero: s.numero })}
              />
            ))}
          </ol>
        )}
      </aside>
    </div>
  );
}
