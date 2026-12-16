// Mise en page commune aux pages Interactions et Effets indésirables : formulaire à gauche, résultat à droite.
import type { ReactNode } from "react";

import type { Medicament } from "../api";
import { GeluleOuverte } from "./Illustrations";

export function Titre({ children }: { children: ReactNode }) {
  return <h1 className="text-[2rem] font-light">{children}</h1>;
}

export function DeuxColonnes({ gauche, droite }: { gauche: ReactNode; droite: ReactNode }) {
  return (
    <div className="mt-7 grid items-start gap-10 lg:grid-cols-[15rem_minmax(0,1fr)] lg:gap-20">
      <div className="min-w-0 lg:sticky lg:top-6">{gauche}</div>
      <div className="min-w-0">{droite}</div>
    </div>
  );
}

/** Colonne de droite avant la première recherche, ou en cas d'erreur. */
export function Attente({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center text-center lg:min-h-[20rem]">
      <GeluleOuverte className="w-full max-w-xs" />
      <p className="mt-2 max-w-[44ch] text-balance text-[15px] text-encre-2">{children}</p>
    </div>
  );
}

/** Bloc replié (sources). */
export function Repli({ titre, nombre, children }: { titre: string; nombre: number; children: ReactNode }) {
  return (
    <details className="group border-t border-[#ececef]">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-4 py-3.5 text-[15px] [&::-webkit-details-marker]:hidden">
        <span>
          {titre} <span className="text-encre-2">({nombre})</span>
        </span>
        <svg viewBox="0 0 20 20" className="size-4 shrink-0 text-encre-2 transition-transform group-open:rotate-180" aria-hidden="true">
          <path d="m5 7.500 5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.200" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </summary>
      <div className="pb-6">{children}</div>
    </details>
  );
}

interface Champ {
  id: string;
  libelle: string;
  valeur: string;
  changer: (v: string) => void;
}

export function ChampsMedicaments({
  champs,
  medicaments,
  charge,
  action,
  soumettre,
}: {
  champs: Champ[];
  medicaments: Medicament[];
  charge: boolean;
  action: string;
  soumettre: () => void;
}) {
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        soumettre();
      }}
      className="space-y-3"
    >
      {champs.map((c) => (
        <label
          key={c.id}
          htmlFor={c.id}
          className="block border-b border-[#e2e2e6] pb-1.5 pt-1 transition-colors focus-within:border-framboise"
        >
          <span className="block text-xs text-encre-2">{c.libelle}</span>
          <input
            id={c.id}
            list="liste-medicaments"
            value={c.valeur}
            onChange={(e) => c.changer(e.target.value)}
            onFocus={(e) => e.target.select()}
            autoComplete="off"
            className="w-full bg-transparent font-titre text-xl font-light outline-none"
          />
        </label>
      ))}
      <datalist id="liste-medicaments">
        {medicaments.map((m) => (
          <option key={m.cle} value={m.nom} />
        ))}
      </datalist>
      <button
        type="submit"
        disabled={charge}
        className="degrade mt-3 h-10 w-full rounded-full text-[15px] text-white transition hover:brightness-110 disabled:opacity-70"
      >
        {charge ? "Un instant…" : action}
      </button>
    </form>
  );
}
