// Squelette branché sur l'API (POST /api/chat/stream). La page chat complète (citations cliquables,
// panneau latéral des sources) est la partie de Yosra (plan, section 6).
import { type FormEvent, useState } from "react";

import { chatEnFlux, type ReponseChat } from "../api";

export default function ChatPage() {
  const [question, setQuestion] = useState("");
  const [etape, setEtape] = useState<string | null>(null);
  const [reponse, setReponse] = useState<ReponseChat | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);

  async function envoyer(e: FormEvent) {
    e.preventDefault();
    if (question.trim().length < 3 || etape) return;
    setReponse(null);
    setErreur(null);
    setEtape("Envoi de la question");
    try {
      setReponse(await chatEnFlux(question.trim(), setEtape));
    } catch (err) {
      setErreur(err instanceof Error ? err.message : String(err));
    } finally {
      setEtape(null);
    }
  }

  return (
    <section className="max-w-3xl">
      <h1 className="text-2xl font-semibold">Poser une question sur un médicament</h1>
      <form onSubmit={envoyer} className="mt-4 flex gap-2">
        <label htmlFor="question" className="sr-only">
          Question
        </label>
        <input
          id="question"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Quelle est la posologie du paracétamol chez l'adulte ?"
          className="min-w-0 flex-1 rounded-md border border-trait bg-surface px-3 py-2"
        />
        <button type="submit" disabled={!!etape} className="rounded-md bg-marque px-4 py-2 text-white disabled:opacity-50">
          Envoyer
        </button>
      </form>
      <div aria-live="polite" className="mt-4">
        {etape && <p className="text-sm text-encre-2">{etape}…</p>}
        {erreur && <p className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">{erreur}</p>}
        {reponse && (
          <article className="rounded-md border border-trait bg-surface p-4">
            <p className="whitespace-pre-wrap">{reponse.reponse}</p>
            {reponse.sources.length > 0 && (
              <ol className="mt-4 space-y-2 border-t border-trait pt-3 text-sm">
                {reponse.sources.map((s) => (
                  <li key={s.numero}>
                    <span className="font-medium">[{s.numero}]</span>{" "}
                    {s.url ? (
                      <a className="text-marque underline" href={s.url} target="_blank" rel="noreferrer">
                        {s.reference}
                      </a>
                    ) : (
                      s.reference
                    )}
                    <p className="text-encre-2">« {s.extrait} »</p>
                  </li>
                ))}
              </ol>
            )}
          </article>
        )}
      </div>
    </section>
  );
}
