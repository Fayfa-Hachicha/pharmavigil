// Dessins de l'interface (SVG, décoratifs) : logo et gélule ouverte de l'accueil.

export function Logo() {
  return <img src="/favicon.svg" alt="" className="size-7" />;
}

const TEINTES = ["abricot", "rose", "lilas", "bleu", "or"] as const;
const COULEURS: Record<(typeof TEINTES)[number], [string, string, string]> = {
  abricot: ["#ffe3cc", "#ff9d5c", "#e26a24"],
  rose: ["#ffd9e7", "#f4689b", "#c2205f"],
  lilas: ["#ebe2ff", "#a583ee", "#6a3fc0"],
  bleu: ["#dcf8ff", "#5cc6df", "#1f88a6"],
  or: ["#fff5cf", "#ffce54", "#dd9a14"],
};

/** Perles échappées de la gélule : positions pseudo-aléatoires fixes, plus denses au centre. */
const PERLES = (() => {
  let graine = 11;
  const alea = () => (graine = (graine * 16807) % 2147483647) / 2147483647;
  const perles: { x: number; y: number; r: number; teinte: (typeof TEINTES)[number] }[] = [];
  for (let essai = 0; essai < 4000 && perles.length < 92; essai++) {
    const t = alea() * 2 - 1;
    const x = 600 + t * 150;
    const ouverture = 62 + 62 * (1 - Math.abs(t));
    const y = 170 - t * 34 + (alea() + alea() - 1) * ouverture;
    const r = 5 + alea() * 9;
    if (perles.every((p) => Math.hypot(p.x - x, p.y - y) > p.r + r + 1.5))
      perles.push({ x, y, r, teinte: TEINTES[perles.length % TEINTES.length] });
  }
  return perles;
})();

export function GeluleOuverte({ className }: { className?: string }) {
  return (
    <svg viewBox="270 10 660 320" className={className} aria-hidden="true">
      <defs>
        {TEINTES.map((t) => (
          <radialGradient key={t} id={`perle-${t}`} cx=".35" cy=".3" r=".75">
            <stop stopColor={COULEURS[t][0]} />
            <stop offset=".5" stopColor={COULEURS[t][1]} />
            <stop offset="1" stopColor={COULEURS[t][2]} />
          </radialGradient>
        ))}
        <linearGradient id="coque-pleine" x2="0" y2="1">
          <stop stopColor="#ff9cbd" />
          <stop offset=".3" stopColor="#ee4b86" />
          <stop offset=".75" stopColor="#b0206f" />
          <stop offset="1" stopColor="#7a1f78" />
        </linearGradient>
        <linearGradient id="coque-verre" x2="0" y2="1">
          <stop stopColor="#fff" stopOpacity=".95" />
          <stop offset=".35" stopColor="#e5d8ff" stopOpacity=".75" />
          <stop offset=".8" stopColor="#b79cf2" stopOpacity=".75" />
          <stop offset="1" stopColor="#8a66d6" stopOpacity=".85" />
        </linearGradient>
        <linearGradient id="interieur" x2="0" y2="1">
          <stop stopColor="#6b1658" />
          <stop offset="1" stopColor="#c93a82" />
        </linearGradient>
      </defs>

      {/* moitié pleine, à gauche */}
      <g className="flotte">
        <g transform="translate(455 208) rotate(-13)">
          <path d="M0-66H-96a66 66 0 0 0 0 132H0z" fill="url(#coque-pleine)" />
          <ellipse rx="20" ry="66" fill="url(#interieur)" />
          <ellipse rx="20" ry="66" fill="none" stroke="#ffc2d7" strokeWidth="3" />
          <rect x="-112" y="-50" width="92" height="13" rx="6.500" fill="#fff" opacity=".6" />
        </g>
      </g>

      {/* moitié transparente, à droite */}
      <g className="flotte-2">
        <g transform="translate(745 138) rotate(-13)">
          <ellipse rx="20" ry="66" fill="#d9c8fb" />
          {[
            [28, 36, 12, "rose"],
            [52, 46, 11, "abricot"],
            [76, 42, 13, "bleu"],
            [101, 42, 11, "or"],
            [40, 14, 10, "lilas"],
            [64, 20, 11, "or"],
            [90, 18, 11, "rose"],
            [116, 22, 10, "lilas"],
            [78, -3, 9, "abricot"],
          ].map(([x, y, r, t]) => (
            <circle key={`${x}-${y}`} cx={x} cy={y} r={r} fill={`url(#perle-${t})`} />
          ))}
          <path d="M0-66H96a66 66 0 0 1 0 132H0a20 66 0 0 0 0-132z" fill="url(#coque-verre)" opacity=".72" />
          <ellipse rx="20" ry="66" fill="none" stroke="#fff" strokeWidth="3" />
          <rect x="30" y="-51" width="88" height="13" rx="6.500" fill="#fff" opacity=".9" />
        </g>
      </g>

      {[0, 1, 2].map((g) => (
        <g key={g} className={g === 1 ? "flotte" : g === 2 ? "flotte-2" : undefined}>
          {PERLES.filter((_, i) => i % 3 === g).map((p) => (
            <circle key={`${p.x}`} cx={p.x} cy={p.y} r={p.r} fill={`url(#perle-${p.teinte})`} />
          ))}
        </g>
      ))}
    </svg>
  );
}

const TRACES = {
  gelule: "M8.500 20.500a5 5 0 0 1-7-7l0 0 10-10a5 5 0 0 1 7 7zM6.500 8.500l7 7",
  interaction: "M9 17A6 6 0 1 1 9 5a6 6 0 0 1 0 12zM15 19a6 6 0 1 1 0-12 6 6 0 0 1 0 12z",
  interdit: "M12 21a9 9 0 1 1 0-18 9 9 0 0 1 0 18zM5.700 5.700l12.600 12.600",
  coeur: "M12 20.500 4 12.500a5 5 0 0 1 8-6 5 5 0 0 1 8 6z",
};
export type NomIcone = keyof typeof TRACES;

export function Icone({ nom }: { nom: NomIcone }) {
  return (
    <svg viewBox="0 0 24 24" className="size-6" aria-hidden="true">
      <path d={TRACES[nom]} fill="none" stroke="currentColor" strokeWidth="1.600" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
