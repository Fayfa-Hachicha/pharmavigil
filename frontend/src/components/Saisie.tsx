// Barre de conversation : s'agrandit avec le texte, Entrée envoie, Maj + Entrée passe à la ligne.
import { useEffect, useRef } from "react";

/** Limites de l'API (QuestionChat dans api/main.py). */
const MIN = 3;
const MAX = 1000;

interface Props {
  valeur: string;
  changer: (v: string) => void;
  envoyer: () => void;
  enCours: boolean;
  /** Version de l'accueil, plus haute. */
  grande?: boolean;
}

export function Saisie({ valeur, changer, envoyer, enCours, grande = false }: Props) {
  const zone = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const z = zone.current;
    if (!z) return;
    z.style.height = "auto";
    z.style.height = `${Math.min(z.scrollHeight, 168)}px`;
  }, [valeur]);

  // conversation ouverte : on peut enchaîner au clavier (pas au doigt, le clavier cacherait la réponse)
  useEffect(() => {
    if (!grande && window.matchMedia("(hover: hover)").matches) zone.current?.focus({ preventScroll: true });
  }, [grande]);

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        envoyer();
      }}
      className={`saisie flex items-end gap-2 ${grande ? "rounded-[1.75rem] p-2.5 sm:p-3" : "rounded-[1.625rem] p-2"}`}
    >
      <label htmlFor="question" className="sr-only">
        Question
      </label>
      <textarea
        ref={zone}
        id="question"
        rows={1}
        value={valeur}
        maxLength={MAX}
        onChange={(e) => changer(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            envoyer();
          }
        }}
        autoComplete="off"
        placeholder="Posez votre question…"
        className={`min-w-0 flex-1 resize-none bg-transparent px-3 leading-6 text-encre outline-none placeholder:text-encre-2 sm:px-4 ${
          grande ? "py-3.5 text-base sm:text-lg" : "py-2.5 text-base"
        }`}
      />
      <button
        type="submit"
        disabled={enCours || valeur.trim().length < MIN}
        className={`btn btn-envoi group shrink-0 text-[15px] font-medium ${grande ? "h-13 max-sm:w-13 sm:px-6" : "size-11"}`}
      >
        <span className={grande ? "max-sm:sr-only" : "sr-only"}>{enCours ? "En cours" : "Envoyer"}</span>
        {enCours ? (
          <span aria-hidden="true" className="tourne size-5 rounded-full border-2 border-current border-t-transparent" />
        ) : (
          <svg viewBox="0 0 20 20" className="size-5" aria-hidden="true">
            <path d="M10 16V4m-5 5 5-5 5 5" fill="none" stroke="currentColor" strokeWidth="1.600" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        )}
      </button>
    </form>
  );
}
