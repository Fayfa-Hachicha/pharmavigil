// Niveau d'interaction ANSM : symbole, libellé et place dans l'échelle (page Interactions et chat).
import type { NiveauInteraction } from "../api";

// Le niveau n'est jamais porté par la couleur seule : symbole + libellé. `cran` : échelle des 4 niveaux de l'ANSM.
const STYLES: Record<NiveauInteraction, { symbole: string; texte: string; barre: string; cran: number }> = {
  "contre-indiquée": { symbole: "✕", texte: "text-red-700", barre: "bg-red-600", cran: 4 },
  déconseillée: { symbole: "▲", texte: "text-orange-700", barre: "bg-orange-500", cran: 3 },
  "précaution d'emploi": { symbole: "◆", texte: "text-amber-800", barre: "bg-amber-500", cran: 2 },
  "à prendre en compte": { symbole: "●", texte: "text-sky-800", barre: "bg-sky-500", cran: 1 },
  "aucune trouvée": { symbole: "○", texte: "text-encre", barre: "", cran: 0 },
};

export function Niveau({
  paire,
  niveau,
  libelle,
  compact = false,
}: {
  paire: string;
  niveau: NiveauInteraction;
  libelle: string;
  compact?: boolean;
}) {
  const s = STYLES[niveau];
  return (
    <div>
      <p className={`text-encre-2 ${compact ? "text-xs" : "text-sm"}`}>{paire}</p>
      <h2 className={`text-balance font-light leading-tight ${compact ? "text-xl" : "mt-1 text-[2rem]"} ${s.texte}`}>
        <span aria-hidden="true" className="mr-2.5 align-[0.15em] text-[0.55em]">
          {s.symbole}
        </span>
        {libelle}
      </h2>
      {s.cran > 0 && (
        <div
          className={`flex gap-1 ${compact ? "mt-2 max-w-40" : "mt-4 max-w-56"}`}
          role="img"
          aria-label={`Niveau ${s.cran} sur 4`}
        >
          {[1, 2, 3, 4].map((n) => (
            <span key={n} className={`h-[3px] flex-1 rounded-full ${n <= s.cran ? s.barre : "bg-[#e2e2e6]"}`} />
          ))}
        </div>
      )}
    </div>
  );
}
