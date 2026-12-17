// Niveau d'interaction ANSM : symbole, libellé et place dans l'échelle (page Interactions et chat).
import type { NiveauInteraction } from "../api";
import { Icone, type NomIcone } from "./Icones";

// Le niveau n'est jamais porté par la couleur seule : symbole + libellé. `cran` : échelle des 4 niveaux de l'ANSM.
// `sens` : définition de l'ANSM, abrégée (ansm.sante.fr, page « Thésaurus des interactions médicamenteuses »).
export const STYLES: Record<
  NiveauInteraction,
  { symbole: string; icone: NomIcone; texte: string; barre: string; fond: string; cran: number; sens: string }
> = {
  "à prendre en compte": {
    symbole: "●",
    icone: "info",
    texte: "text-sky-800",
    barre: "bg-sky-500",
    fond: "from-sky-50",
    cran: 1,
    sens: "Le risque existe, le plus souvent par addition d'effets indésirables. Au médecin d'évaluer.",
  },
  "précaution d'emploi": {
    symbole: "◆",
    icone: "bouclier",
    texte: "text-amber-800",
    barre: "bg-amber-500",
    fond: "from-amber-50",
    cran: 2,
    sens: "Association possible si les recommandations sont respectées, surtout en début de traitement.",
  },
  déconseillée: {
    symbole: "▲",
    icone: "alerte",
    texte: "text-orange-700",
    barre: "bg-orange-500",
    fond: "from-orange-50",
    cran: 3,
    sens: "À éviter le plus souvent, sauf après examen approfondi du rapport bénéfice/risque.",
  },
  "contre-indiquée": {
    symbole: "✕",
    icone: "interdit",
    texte: "text-red-700",
    barre: "bg-red-600",
    fond: "from-red-50",
    cran: 4,
    sens: "Caractère absolu : elle ne doit pas être transgressée.",
  },
  "aucune trouvée": { symbole: "○", icone: "loupe", texte: "text-prune", barre: "", fond: "from-[#f5effd]", cran: 0, sens: "" },
};
export const ECHELLE = (Object.keys(STYLES) as NiveauInteraction[]).filter((n) => STYLES[n].cran > 0);

interface Props {
  paire: string;
  niveau: NiveauInteraction;
  libelle: string;
}

function Symbole({ niveau }: { niveau: NiveauInteraction }) {
  return (
    <span aria-hidden="true" className="mr-[0.3em] align-[0.18em] text-[0.5em]">
      {STYLES[niveau].symbole}
    </span>
  );
}

/** Version du chat : nom de la paire, niveau, quatre crans. */
export function Niveau({ paire, niveau, libelle }: Props) {
  const s = STYLES[niveau];
  return (
    <div>
      <p className="text-xs text-encre-2">{paire}</p>
      <h2 className={`mt-1 text-2xl leading-[1.05] font-light text-balance ${s.texte}`}>
        <Symbole niveau={niveau} />
        {libelle}
      </h2>
      {s.cran > 0 && (
        <div className="mt-3 flex max-w-44 gap-1.5" role="img" aria-label={`Niveau ${s.cran} sur 4`}>
          {ECHELLE.map((n) => (
            <span key={n} className={`h-[3px] flex-1 rounded-full ${STYLES[n].cran <= s.cran ? s.barre : "bg-[#ece7ef]"}`} />
          ))}
        </div>
      )}
    </div>
  );
}

/** Version de la page Interactions : carte teintée, icône, grand titre et échelle légendée. */
export function NiveauDetaille({ paire, niveau, libelle }: Props) {
  const s = STYLES[niveau];
  return (
    <div className={`flex h-full flex-col rounded-[1.75rem] border border-trait bg-linear-to-br ${s.fond} to-white to-70% p-7 ombre sm:p-9`}>
      <div className="flex items-center gap-4">
        <span className={`grid size-14 shrink-0 place-items-center rounded-2xl bg-white ombre ${s.texte}`}>
          <Icone nom={s.icone} className="size-7" />
        </span>
        <p className="text-balance text-encre-2">{paire}</p>
      </div>
      <h2 className={`mt-7 text-4xl leading-[1.06] font-light text-balance sm:text-5xl ${s.texte}`}>{libelle}</h2>
      {s.cran > 0 && (
        <>
          <p className="mt-4 text-encre-2">{s.sens}</p>
          <ol className="mt-auto grid grid-cols-4 gap-1.5 pt-9" aria-label="Échelle des niveaux de l'ANSM">
            {ECHELLE.map((n, i) => (
              <li key={n} aria-current={n === niveau || undefined}>
                <span className="block h-1.5 overflow-hidden rounded-full bg-[#e9e2ef]">
                  {STYLES[n].cran <= s.cran && (
                    <span className={`remplit block h-full rounded-full ${s.barre}`} style={{ animationDelay: `${0.25 + i * 0.14}s` }} />
                  )}
                </span>
                <span className={`mt-2.5 block text-[10px] leading-snug sm:text-xs ${n === niveau ? `font-semibold ${s.texte}` : "text-encre-2"}`}>{n}</span>
              </li>
            ))}
          </ol>
        </>
      )}
    </div>
  );
}
