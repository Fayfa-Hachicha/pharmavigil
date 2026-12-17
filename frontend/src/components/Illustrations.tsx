// Identité visuelle : logo et gélule ouverte. La gélule est un rendu 3D en trois calques superposés
// (public/gelule/), ce qui permet de l'ouvrir à l'affichage et de donner de la profondeur au survol.
import { useEffect, useRef, useState } from "react";

/** Les calques suivent légèrement la souris, chacun à sa profondeur (--profondeur dans index.css). */
function useProfondeur() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!window.matchMedia("(hover: hover) and (prefers-reduced-motion: no-preference)").matches) return;
    function bouger(e: PointerEvent) {
      ref.current?.style.setProperty("--sx", (e.clientX / window.innerWidth - 0.5).toFixed(3));
      ref.current?.style.setProperty("--sy", (e.clientY / window.innerHeight - 0.5).toFixed(3));
    }
    window.addEventListener("pointermove", bouger);
    return () => window.removeEventListener("pointermove", bouger);
  }, []);
  return ref;
}

export function Logo() {
  return <img src="/favicon.svg" alt="" className="size-7" />;
}

/** Du fond vers l'avant. */
const CALQUES = [
  { nom: "verre", flotte: "flotte-2" },
  { nom: "rose", flotte: "flotte" },
  { nom: "perles", flotte: "" },
] as const;

/** `fermee` : les deux moitiés se rejoignent (page Interactions, paire vérifiée). */
export function GeluleOuverte({ className = "", fermee = false }: { className?: string; fermee?: boolean }) {
  const ref = useProfondeur();
  const [charges, setCharges] = useState(0);

  return (
    <div ref={ref} className={`gelule ${charges >= CALQUES.length ? "gelule-prete" : ""} ${fermee ? "gelule-fermee" : ""} ${className}`} aria-hidden="true">
      {CALQUES.map((c) => (
        <div key={c.nom} className={`gelule-${c.nom}`}>
          <img
            src={`/gelule/${c.nom}.webp`}
            alt=""
            width={1300}
            height={1408}
            draggable={false}
            className={c.flotte}
            onLoad={() => setCharges((n) => n + 1)}
          />
        </div>
      ))}
    </div>
  );
}

/** Page Effets indésirables : un point d'exclamation fait d'une gélule et d'un comprimé, sur un triangle de verre. */
export function SigneAlerte({ className = "" }: { className?: string }) {
  const ref = useProfondeur();
  const [charges, setCharges] = useState(0);
  return (
    <div ref={ref} className={`signe ${charges >= 3 ? "signe-pret" : ""} ${className}`} aria-hidden="true">
      {(["plaque", "orbite", "signe"] as const).map((nom) => (
        <div key={nom} className={`signe-${nom}`}>
          <img src={`/alerte/${nom}.webp`} alt="" width={1300} height={1218} draggable={false} onLoad={() => setCharges((n) => n + 1)} />
        </div>
      ))}
    </div>
  );
}
