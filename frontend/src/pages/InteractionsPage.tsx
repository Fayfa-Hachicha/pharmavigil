// Page interactions (plan, section 6 : page de Fayfa, réalisée avec l'outil check_interaction) : choix de 2
// médicaments, badge de niveau de risque, explication citée (thésaurus ANSM + passages des notices).
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, type Medicament, type NiveauInteraction, type ResultatInteraction } from "../api";

// Le niveau n'est jamais porté par la couleur seule : symbole + libellé.
const STYLE_NIVEAU: Record<NiveauInteraction, { symbole: string; classes: string }> = {
  "contre-indication": { symbole: "⛔", classes: "border-red-400 bg-red-50 text-red-900" },
  "association déconseillée": { symbole: "▲", classes: "border-orange-300 bg-orange-50 text-orange-900" },
  "précaution d'emploi": { symbole: "◆", classes: "border-amber-300 bg-amber-50 text-amber-900" },
  "à prendre en compte": { symbole: "●", classes: "border-sky-300 bg-sky-50 text-sky-900" },
  "aucune trouvée": { symbole: "○", classes: "border-trait bg-plan text-encre-2" },
};
const SOURCES: Record<ResultatInteraction["source"], string> = {
  thesaurus: "Thésaurus des interactions médicamenteuses de l'ANSM",
  rcp: "rubrique 4.5 des RCP (paire absente du thésaurus)",
  aucune: "aucune source",
};

function premiereMajuscule(texte: string): string {
  return texte.charAt(0).toUpperCase() + texte.slice(1);
}
const EXEMPLES: [string, string][] = [
  ["ibuprofène", "warfarine"],
  ["simvastatine", "clarithromycine"],
  ["paracétamol", "amoxicilline"],
];

export default function InteractionsPage() {
  // ?a=…&b=… : lien direct vers une paire (démo, rapport) ; la vérification part au chargement
  const [parametres, setParametres] = useSearchParams();
  const [medicaments, setMedicaments] = useState<Medicament[]>([]);
  const [a, setA] = useState(parametres.get("a") ?? "ibuprofène");
  const [b, setB] = useState(parametres.get("b") ?? "warfarine");
  const [resultat, setResultat] = useState<ResultatInteraction | null>(null);
  const [charge, setCharge] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);

  useEffect(() => {
    api.medicaments().then(setMedicaments).catch(() => setMedicaments([]));
    const [x, y] = [parametres.get("a"), parametres.get("b")];
    if (x && y) void verifier(x, y, false);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- seulement au premier affichage
  }, []);

  async function verifier(x: string, y: string, majUrl = true) {
    if (x.trim().length < 2 || y.trim().length < 2) return;
    if (majUrl) setParametres({ a: x.trim(), b: y.trim() }, { replace: true });
    setCharge(true);
    setErreur(null);
    try {
      setResultat(await api.interaction(x.trim(), y.trim()));
    } catch (err) {
      setResultat(null);
      setErreur(err instanceof Error ? err.message : String(err));
    } finally {
      setCharge(false);
    }
  }

  const style = resultat ? STYLE_NIVEAU[resultat.niveau] : null;

  return (
    <section>
      <h1 className="text-2xl font-semibold">Interactions médicamenteuses</h1>
      <p className="mt-1 text-encre-2">
        Niveau d'interaction entre deux médicaments selon le Thésaurus de l'ANSM, avec les passages des notices qui en
        parlent.
      </p>

      <form
        className="mt-4 flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void verifier(a, b);
        }}
      >
        {[
          { id: "medicament-a", libelle: "Premier médicament", valeur: a, changer: setA },
          { id: "medicament-b", libelle: "Second médicament", valeur: b, changer: setB },
        ].map((champ) => (
          <div key={champ.id}>
            <label htmlFor={champ.id} className="block text-sm font-medium">
              {champ.libelle}
            </label>
            <input
              id={champ.id}
              list="liste-medicaments"
              value={champ.valeur}
              onChange={(e) => champ.changer(e.target.value)}
              className="mt-1 w-56 rounded-md border border-trait bg-surface px-3 py-2"
            />
          </div>
        ))}
        <datalist id="liste-medicaments">
          {medicaments.map((m) => (
            <option key={m.cle} value={m.nom} />
          ))}
        </datalist>
        <button type="submit" disabled={charge} className="rounded-md bg-marque px-4 py-2 text-white disabled:opacity-50">
          {charge ? "Vérification…" : "Vérifier"}
        </button>
      </form>
      <p className="mt-2 flex flex-wrap gap-2 text-sm text-encre-2">
        Exemples :
        {EXEMPLES.map(([x, y]) => (
          <button
            key={`${x}-${y}`}
            type="button"
            className="text-marque underline"
            onClick={() => {
              setA(x);
              setB(y);
              void verifier(x, y);
            }}
          >
            {x} + {y}
          </button>
        ))}
      </p>

      <div aria-live="polite" className="mt-4">
        {erreur && <p className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">{erreur}</p>}
      </div>

      {resultat && style && (
        <div className="mt-2 space-y-4">
          <div className="rounded-md border border-trait bg-surface p-4">
            <p className="text-sm text-encre-2">
              {resultat.drug_a} ({resultat.molecules_a.join(", ") || "inconnu"}) + {resultat.drug_b} (
              {resultat.molecules_b.join(", ") || "inconnu"})
            </p>
            <p
              className={`mt-2 inline-flex items-center gap-2 rounded-full border px-3 py-1 text-lg font-semibold ${style.classes}`}
            >
              <span aria-hidden="true">{style.symbole}</span>
              {premiereMajuscule(resultat.niveau)}
            </p>
            <p className="mt-1 text-xs text-encre-2">Source du niveau : {SOURCES[resultat.source]}.</p>
            {resultat.niveaux_possibles.length > 0 && (
              <p className="mt-1 text-sm text-encre-2">
                Selon la dose ou le contexte : {resultat.niveaux_possibles.join(", ")}.
              </p>
            )}
            {resultat.conduite_a_tenir && (
              <p className="mt-3">
                <span className="font-medium">Conduite à tenir : </span>
                {resultat.conduite_a_tenir}
              </p>
            )}
            {resultat.mecanisme && (
              <p className="mt-1">
                <span className="font-medium">Mécanisme : </span>
                {resultat.mecanisme}
              </p>
            )}
            {resultat.message && <p className="mt-3 text-sm">{resultat.message}</p>}
          </div>

          {resultat.entrees_thesaurus.length > 0 && (
            <div>
              <h2 className="text-lg font-semibold">
                <a className="text-marque underline" href={resultat.url_thesaurus} target="_blank" rel="noreferrer">
                  Thésaurus ANSM (septembre 2023)
                </a>
              </h2>
              <ul className="mt-2 space-y-2">
                {resultat.entrees_thesaurus.map((e) => (
                  <li key={`${e.sujet}-${e.partenaire}-${e.page}`} className="rounded-md border border-trait bg-surface p-3 text-sm">
                    <p className="font-medium">
                      {e.sujet} + {e.partenaire} · {e.niveaux.join(" / ")} · p. {e.page}
                      {e.retenue && " · entrée retenue"}
                    </p>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {resultat.passages.length > 0 && (
            <div>
              <h2 className="text-lg font-semibold">Ce que disent les RCP</h2>
              <ol className="mt-2 space-y-2">
                {resultat.passages.map((p, i) => (
                  <li key={p.chunk_id} className="rounded-md border border-trait bg-surface p-3 text-sm">
                    <a className="font-medium text-marque underline" href={p.url} target="_blank" rel="noreferrer">
                      [{i + 1}] {p.drug_name} · {p.section}
                      {p.page != null && ` · p. ${p.page}`}
                    </a>
                    {(p.niveau || p.interaction_avec) && (
                      <p className="mt-1 text-encre-2">
                        {p.niveau && `${p.niveau}`}
                        {p.niveau && p.interaction_avec && " · "}
                        {p.interaction_avec && `avec : ${p.interaction_avec}`}
                      </p>
                    )}
                    <p className="mt-1">{p.extrait}</p>
                  </li>
                ))}
              </ol>
            </div>
          )}

          <p className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-900">
            {resultat.avertissement}
          </p>
        </div>
      )}
    </section>
  );
}
