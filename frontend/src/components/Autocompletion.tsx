// Champ de recherche avec autocomplétion (motif « combobox » : flèches, Entrée, Échap, souris).
import { useId, useState } from "react";

import type { Medicament } from "../api";
import { Icone } from "./Icones";

const MAX_PROPOSITIONS = 7;

/** Sans accents ni majuscules ; la longueur est conservée, pour surligner la partie saisie. */
function simplifier(texte: string): string {
  return [...texte].map((c) => c.normalize("NFD")[0].toLowerCase()).join("");
}

/** La liste s'ouvre sous le parent positionné le plus proche : la barre de recherche de la page. */
export function Autocompletion({
  id,
  libelle,
  valeur,
  changer,
  choisir,
  medicaments,
}: {
  id: string;
  libelle: string;
  valeur: string;
  changer: (v: string) => void;
  /** une proposition est choisie : la recherche part tout de suite */
  choisir: (nom: string) => void;
  medicaments: Medicament[];
}) {
  const liste = useId();
  const [ouverte, setOuverte] = useState(false);
  const [active, setActive] = useState(-1);
  const cherche = simplifier(valeur.trim());
  // les noms qui commencent par la saisie d'abord
  const propositions = medicaments
    .map((m) => ({ ...m, position: simplifier(m.nom).indexOf(cherche) }))
    .filter((m) => m.position >= 0)
    .sort((x, y) => Number(x.position > 0) - Number(y.position > 0) || x.nom.localeCompare(y.nom, "fr"))
    .slice(0, MAX_PROPOSITIONS);
  const visible = ouverte && propositions.length > 0;

  function fermer() {
    setOuverte(false);
    setActive(-1);
  }
  function prendre(nom: string) {
    fermer();
    choisir(nom);
  }

  return (
    <div className="min-w-0 flex-1">
      <label htmlFor={id} className="flex cursor-text items-center gap-3.5 py-1 pl-4 sm:pl-5">
        <Icone nom="loupe" className="size-6 text-framboise" />
        <span className="min-w-0 flex-1">
          <span className="block text-xs text-encre-2 sm:text-sm">{libelle}</span>
          <input
            id={id}
            role="combobox"
            aria-expanded={visible}
            aria-controls={liste}
            aria-autocomplete="list"
            aria-activedescendant={visible && active >= 0 ? `${liste}-${active}` : undefined}
            value={valeur}
            onChange={(e) => {
              changer(e.target.value);
              setOuverte(true);
              setActive(-1);
            }}
            onFocus={(e) => e.target.select()}
            onBlur={fermer}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                e.preventDefault();
                if (!visible) {
                  setOuverte(true);
                  return;
                }
                const pas = e.key === "ArrowDown" ? 1 : -1;
                setActive((n) => (n + pas + propositions.length + (n < 0 && pas < 0 ? 1 : 0)) % propositions.length);
              } else if (e.key === "Escape") fermer();
              else if (e.key === "Enter") {
                if (visible && active >= 0) {
                  e.preventDefault();
                  prendre(propositions[active].nom);
                } else fermer();
              }
            }}
            autoComplete="off"
            className="w-full bg-transparent font-titre text-xl outline-none sm:text-2xl"
          />
        </span>
      </label>
      <ul
        id={liste}
        role="listbox"
        aria-label="Médicaments proposés"
        hidden={!visible}
        className="propositions absolute inset-x-0 top-full z-20 mt-2 rounded-3xl border border-trait bg-white p-2 shadow-[0_30px_60px_-28px_rgb(44_17_56/0.5)]"
      >
        {propositions.map((m, i) => (
          <li
            key={m.cle}
            id={`${liste}-${i}`}
            role="option"
            aria-selected={i === active}
            // avant la perte du focus, qui ferme la liste
            onPointerDown={(e) => {
              e.preventDefault();
              prendre(m.nom);
            }}
            onPointerEnter={() => setActive(i)}
            className={`flex cursor-pointer items-center gap-3 rounded-2xl px-3.5 py-2.5 transition-colors ${i === active ? "bg-[#f3eafd]" : ""}`}
          >
            <Icone nom="gelule" className="size-5 text-[#8a5cc9]" />
            <span>
              {m.nom.slice(0, m.position)}
              <strong>{m.nom.slice(m.position, m.position + cherche.length)}</strong>
              {m.nom.slice(m.position + cherche.length)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
