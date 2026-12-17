// Éléments communs aux pages de consultation : liste des médicaments, sources repliées.
import type { ReactNode } from "react";

import type { Medicament } from "../api";
import { Icone, type NomIcone } from "./Icones";

/** Bloc replié (sources). */
export function Repli({ titre, nombre, icone, children }: { titre: string; nombre: number; icone: NomIcone; children: ReactNode }) {
  return (
    <details className="group border-t border-trait first:border-t-0">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-4 py-5 text-base [&::-webkit-details-marker]:hidden">
        <span className="flex items-center gap-3.5">
          <Icone nom={icone} className="size-5 text-framboise" />
          <span>
            {titre} <span className="text-encre-2">({nombre})</span>
          </span>
        </span>
        <svg viewBox="0 0 20 20" className="size-4 shrink-0 text-encre-2 transition-transform group-open:rotate-180" aria-hidden="true">
          <path d="m5 7.500 5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.200" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </summary>
      <div className="pb-7 sm:pl-[2.125rem]">{children}</div>
    </details>
  );
}

export function ListeMedicaments({ medicaments }: { medicaments: Medicament[] }) {
  return (
    <datalist id="liste-medicaments">
      {medicaments.map((m) => (
        <option key={m.cle} value={m.nom} />
      ))}
    </datalist>
  );
}
