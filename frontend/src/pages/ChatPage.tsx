// Page chat (plan, section 6, partie de Yosra) : accueil, puis conversation avec l'agent LangGraph
// (POST /api/chat/stream). Étapes du graphe en direct, citations [n] cliquables et panneau latéral des sources.
import { useEffect, useRef, useState } from "react";

import { chatEnFlux, type ReponseChat } from "../api";
import { Icone, type NomIcone } from "../components/Icones";
import { GeluleOuverte } from "../components/Illustrations";
import { Attente, Erreur, ListeSources, Reponse } from "../components/Reponse";
import { Saisie } from "../components/Saisie";

interface Echange {
  id: number;
  question: string;
  etapes: string[];
  reponse: ReponseChat | null;
  erreur: string | null;
}

const EXEMPLES: { theme: string; icone: NomIcone; question: string }[] = [
  { theme: "Posologie", icone: "consigne", question: "Quelle est la posologie du paracétamol chez l'adulte ?" },
  { theme: "Interaction", icone: "gelules", question: "Puis-je prendre de l'ibuprofène avec de la warfarine ?" },
  { theme: "Contre-indications", icone: "interdit", question: "Quelles sont les contre-indications de l'ibuprofène ?" },
  { theme: "Grossesse", icone: "grossesse", question: "Peut-on prendre de la metformine pendant la grossesse ?" },
];

const SOURCES: { icone: NomIcone; nom: string; detail: string }[] = [
  { icone: "document", nom: "ANSM", detail: "RCP et notices" },
  { icone: "livre", nom: "Thésaurus ANSM", detail: "Interactions" },
  { icone: "sceau", nom: "EMA", detail: "Informations produit" },
];

const AVERTISSEMENT = "Cet outil ne remplace pas l'avis d'un médecin ou d'un pharmacien.";

/** Documents consultés par l'agent. */
function Sources({ className = "" }: { className?: string }) {
  return (
    <section aria-label="Sources officielles" className={className}>
      <h2 className="text-[15px] font-medium tracking-normal text-encre">Sources officielles</h2>
      <ul className="mt-3 space-y-3 max-lg:grid max-lg:gap-3 max-lg:space-y-0 sm:max-lg:grid-cols-3">
        {SOURCES.map((s) => (
          <li key={s.nom} className="flex items-center gap-3">
            <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-lavande text-violet">
              <Icone nom={s.icone} className="size-[1.1rem]" />
            </span>
            <span className="leading-tight">
              <span className="block text-sm font-medium">{s.nom}</span>
              <span className="block text-[13px] text-encre-2">{s.detail}</span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Questions d'exemple : un clic les envoie. */
function Suggestions({ envoyer, enCours }: { envoyer: (q: string) => void; enCours: boolean }) {
  return (
    <ul aria-label="Exemples de questions" className="grid gap-3 sm:grid-cols-2 sm:gap-4 xl:grid-cols-4">
      {EXEMPLES.map((ex, i) => (
        <li key={ex.theme} className="apparait" style={{ animationDelay: `${0.35 + i * 0.07}s` }}>
          <button type="button" disabled={enCours} onClick={() => envoyer(ex.question)} className="theme group">
            <span className="theme-icone">
              <Icone nom={ex.icone} className="size-[1.35rem]" />
            </span>
            <span className="min-w-0 flex-1">
              <span className="block font-titre text-lg leading-tight">{ex.theme}</span>
              <span className="theme-question">{ex.question}</span>
            </span>
            <svg viewBox="0 0 20 20" className="theme-fleche" aria-hidden="true">
              <path d="M5.500 14.500 14.500 5.500M7 5.500h7.500V13" fill="none" stroke="currentColor" strokeWidth="1.400" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
        </li>
      ))}
    </ul>
  );
}

export default function ChatPage() {
  const [question, setQuestion] = useState("");
  const [echanges, setEchanges] = useState<Echange[]>([]);
  const [enCours, setEnCours] = useState(false);
  const [selection, setSelection] = useState<{ echange: number; numero: number | null } | null>(null);
  const dernierRef = useRef<HTMLElement>(null);
  const compteur = useRef(0);

  // Nouvelle question : la remonter en haut, pour lire la réponse depuis le début (le dernier échange a une hauteur
  // minimale, sinon il n'y aurait pas assez de place dessous pour défiler).
  useEffect(() => {
    dernierRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [echanges.length]);

  function maj(id: number, modif: (e: Echange) => Echange) {
    setEchanges((liste) => liste.map((e) => (e.id === id ? modif(e) : e)));
  }

  async function demander(id: number, q: string) {
    setSelection(null);
    setEnCours(true);
    try {
      const reponse = await chatEnFlux(q, (libelle) =>
        maj(id, (e) => (e.etapes.includes(libelle) ? e : { ...e, etapes: [...e.etapes, libelle] })),
      );
      maj(id, (e) => ({ ...e, reponse }));
    } catch (err) {
      // fetch lève une TypeError quand le serveur est injoignable
      const message = err instanceof TypeError ? "Le serveur ne répond pas. Vérifiez votre connexion." : err instanceof Error ? err.message : String(err);
      maj(id, (e) => ({ ...e, erreur: message }));
    } finally {
      setEnCours(false);
    }
  }

  function envoyer(texte: string) {
    const q = texte.trim();
    if (q.length < 3 || enCours) return;
    const id = ++compteur.current;
    setEchanges((liste) => [...liste, { id, question: q, etapes: [], reponse: null, erreur: null }]);
    setQuestion("");
    void demander(id, q);
  }

  function reessayer(e: Echange) {
    if (enCours) return;
    maj(e.id, (x) => ({ ...x, etapes: [], reponse: null, erreur: null }));
    void demander(e.id, e.question);
  }

  const ouvert = echanges.find((e) => e.id === selection?.echange) ?? null;
  const sources = ouvert?.reponse?.sources ?? [];
  const fond = <div aria-hidden="true" className="lumiere fixed inset-0 -z-10" />;
  const saisie = (grande: boolean) => (
    <Saisie valeur={question} changer={setQuestion} envoyer={() => envoyer(question)} enCours={enCours} grande={grande} />
  );

  if (echanges.length === 0) {
    return (
      <div className="mx-auto flex w-full max-w-[84rem] flex-1 flex-col justify-center gap-7 px-5 pb-8 sm:px-8 lg:gap-9 lg:px-12">
        {fond}
        <div className="grid items-center gap-7 lg:grid-cols-[1.12fr_1fr] lg:gap-14">
          {/* la gélule déborde de sa scène ; petit écran : couchée, au-dessus du titre */}
          <div className="scene relative h-44 sm:h-64 lg:order-2 lg:h-[min(62vh,34rem)] lg:min-h-[27rem]">
            <div className="flotte-scene absolute inset-0 grid place-items-center lg:-left-16 lg:-top-6">
              <GeluleOuverte className="w-60 shrink-0 max-lg:rotate-[42deg] sm:w-[25rem] lg:w-[min(38vw,66vh,36rem)]" />
            </div>
            <Sources className="verre-depoli absolute bottom-6 right-6 hidden rounded-3xl p-5 lg:block xl:bottom-8 xl:right-8" />
          </div>
          <div>
            <h1 className="apparait text-[clamp(2.5rem,min(5vw,9.2vh),4.75rem)] leading-[1.04] font-[300] tracking-[-0.035em] text-balance">
              Que dit la notice de votre médicament&nbsp;?
            </h1>
            <p className="apparait mt-5 max-w-[46ch] text-pretty leading-relaxed text-encre-2 sm:text-lg" style={{ animationDelay: "0.08s" }}>
              Posez votre question. L'agent lit les documents officiels et cite le passage exact.
            </p>
            <div className="apparait mt-7 max-w-[40rem]" style={{ animationDelay: "0.16s" }}>
              {saisie(true)}
            </div>
            <p className="mt-4 flex items-start gap-2 text-sm text-encre-2">
              <Icone nom="bouclier" className="mt-px size-[1.1rem] text-violet" />
              {AVERTISSEMENT}
            </p>
          </div>
        </div>
        <Suggestions envoyer={envoyer} enCours={enCours} />
        <Sources className="rounded-3xl border border-trait bg-white/70 p-5 lg:hidden" />
      </div>
    );
  }

  return (
    <div className="flex flex-1 lg:absolute lg:inset-0">
      {fond}
      <section className="flex min-h-0 min-w-0 flex-1 flex-col" aria-label="Conversation">
        <div className="defile min-h-0 flex-1 px-4 sm:px-8 lg:overflow-y-auto">
          <div className="mx-auto max-w-3xl space-y-12 pb-10 pt-4">
            {echanges.map((e, i) => {
              const actif = selection?.echange === e.id;
              const panne = e.reponse?.abstention === "erreur_llm" ? e.reponse.reponse : e.erreur;
              return (
                <article key={e.id} ref={i === echanges.length - 1 ? dernierRef : null} className={`scroll-mt-6 space-y-5 ${i > 0 && i === echanges.length - 1 ? "min-h-[calc(100dvh-15rem)]" : ""}`} aria-busy={!e.reponse && !e.erreur}>
                  <h2 className="apparait ml-auto w-fit max-w-[88%] rounded-[1.5rem] rounded-br-lg bg-violet px-5 py-3 font-sans text-base font-normal leading-relaxed tracking-normal break-words whitespace-pre-wrap text-white sm:max-w-[80%]">
                    {e.question}
                  </h2>
                  <div aria-live="polite">
                    {panne ? (
                      <Erreur message={panne} reessayer={enCours ? undefined : () => reessayer(e)} />
                    ) : e.reponse ? (
                      <Reponse
                        reponse={e.reponse}
                        ouvert={actif}
                        active={actif ? (selection?.numero ?? null) : null}
                        choisir={(n) => setSelection({ echange: e.id, numero: n })}
                        basculer={() => setSelection(actif ? null : { echange: e.id, numero: null })}
                      />
                    ) : (
                      <Attente etapes={e.etapes} />
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        </div>

        <div className="fondu sticky bottom-0 px-4 pb-4 pt-6 sm:px-8 lg:static lg:pt-3">
          <div className="mx-auto max-w-3xl">
            {saisie(false)}
            <div className="mt-2.5 flex items-center justify-between gap-4 px-1 text-xs text-encre-2">
              <p>{AVERTISSEMENT}</p>
              <button
                type="button"
                disabled={enCours}
                onClick={() => {
                  setEchanges([]);
                  setSelection(null);
                }}
                className="btn btn-doux shrink-0"
              >
                <Icone nom="ecrire" className="size-4" />
                <span>
                  Nouvelle<span className="max-sm:sr-only"> conversation</span>
                </span>
              </button>
            </div>
          </div>
        </div>
      </section>

      {sources.length > 0 && (
        <aside aria-label="Sources" className="apparait mb-4 mr-4 hidden w-[23rem] shrink-0 flex-col overflow-hidden rounded-[1.75rem] border border-trait bg-white/80 lg:flex">
          <div className="flex items-center justify-between py-3 pl-5 pr-3">
            <h2 className="text-lg font-normal">
              Sources officielles <span className="text-encre-2">({sources.length})</span>
            </h2>
            <button type="button" onClick={() => setSelection(null)} aria-label="Fermer les sources" className="btn btn-icone">
              <Icone nom="fermer" className="size-5" />
            </button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-4">
            <ListeSources sources={sources} active={selection?.numero ?? null} choisir={(n) => setSelection({ echange: ouvert!.id, numero: n })} />
          </div>
        </aside>
      )}
    </div>
  );
}
