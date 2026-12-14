// Page effets indésirables : tableau trié par gravité ou par fréquence (GET /api/side-effects).
import { useEffect, useMemo, useState } from "react";

import { api, type EffetIndesirable, type Frequence, type Gravite, type Medicament, type ResultatEffets } from "../api";

const GRAVITES: Gravite[] = ["grave", "modéré", "bénin", "non classé"];
const FREQUENCES: Frequence[] = [
  "très fréquent",
  "fréquent",
  "peu fréquent",
  "rare",
  "très rare",
  "fréquence indéterminée",
  "non précisée",
];
// La gravité n'est jamais portée par la couleur seule : symbole + libellé.
const STYLE_GRAVITE: Record<Gravite, { symbole: string; classes: string }> = {
  grave: { symbole: "▲", classes: "border-red-300 bg-red-50 text-red-900" },
  modéré: { symbole: "◆", classes: "border-amber-300 bg-amber-50 text-amber-900" },
  bénin: { symbole: "●", classes: "border-emerald-300 bg-emerald-50 text-emerald-900" },
  "non classé": { symbole: "○", classes: "border-trait bg-plan text-encre-2" },
};

type Tri = "gravite" | "frequence";

function trier(effets: EffetIndesirable[], tri: Tri): EffetIndesirable[] {
  const g = (e: EffetIndesirable) => GRAVITES.indexOf(e.gravite);
  const f = (e: EffetIndesirable) => FREQUENCES.indexOf(e.frequence);
  return [...effets].sort((a, b) => (tri === "gravite" ? g(a) - g(b) || f(a) - f(b) : f(a) - f(b) || g(a) - g(b)));
}

export default function SideEffectsPage() {
  const [medicaments, setMedicaments] = useState<Medicament[]>([]);
  const [saisie, setSaisie] = useState("amoxicilline");
  const [resultat, setResultat] = useState<ResultatEffets | null>(null);
  const [charge, setCharge] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [tri, setTri] = useState<Tri>("gravite");
  const [filtre, setFiltre] = useState<Gravite | "toutes">("toutes");

  useEffect(() => {
    api.medicaments().then(setMedicaments).catch(() => setMedicaments([]));
  }, []);

  async function chercher(nom: string) {
    if (nom.trim().length < 2) return;
    setCharge(true);
    setErreur(null);
    try {
      setResultat(await api.effets(nom.trim()));
      setFiltre("toutes");
    } catch (err) {
      setResultat(null);
      setErreur(err instanceof Error ? err.message : String(err));
    } finally {
      setCharge(false);
    }
  }

  const compte = useMemo(() => {
    const c: Record<string, number> = {};
    for (const e of resultat?.effets ?? []) c[e.gravite] = (c[e.gravite] ?? 0) + 1;
    return c;
  }, [resultat]);
  const lignes = useMemo(
    () => trier((resultat?.effets ?? []).filter((e) => filtre === "toutes" || e.gravite === filtre), tri),
    [resultat, tri, filtre],
  );

  return (
    <section>
      <h1 className="text-2xl font-semibold">Effets indésirables</h1>
      <p className="mt-1 text-encre-2">
        Liste extraite de la rubrique « effets indésirables » de la notice officielle, avec la fréquence indiquée par la
        notice et une gravité estimée.
      </p>

      <form
        className="mt-4 flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void chercher(saisie);
        }}
      >
        <div>
          <label htmlFor="medicament" className="block text-sm font-medium">
            Médicament (substance ou nom commercial)
          </label>
          <input
            id="medicament"
            list="liste-medicaments"
            value={saisie}
            onChange={(e) => setSaisie(e.target.value)}
            className="mt-1 w-72 rounded-md border border-trait bg-surface px-3 py-2"
          />
          <datalist id="liste-medicaments">
            {medicaments.map((m) => (
              <option key={m.cle} value={m.nom} />
            ))}
          </datalist>
        </div>
        <button type="submit" disabled={charge} className="rounded-md bg-marque px-4 py-2 text-white disabled:opacity-50">
          {charge ? "Recherche…" : "Afficher"}
        </button>
      </form>

      <div aria-live="polite" className="mt-4">
        {erreur && <p className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">{erreur}</p>}
        {resultat?.message && (
          <p className="rounded-md border border-trait bg-surface p-3 text-sm">{resultat.message}</p>
        )}
      </div>

      {resultat && resultat.nb_effets > 0 && (
        <>
          <div className="mt-2 rounded-md border border-trait bg-surface p-4 text-sm">
            <p>
              <span className="font-medium">{resultat.drug_name}</span> · {resultat.source}{" "}
              {resultat.doc_type === "rcp" ? "RCP" : "Notice"}
              {resultat.revision_date && ` · révisé le ${resultat.revision_date}`} · {resultat.nb_effets} effets
            </p>
            <ul className="mt-1 list-inside list-disc text-encre-2">
              {resultat.sources.map((s) => (
                <li key={s.chunk_id}>
                  <a className="text-marque underline" href={s.url} target="_blank" rel="noreferrer">
                    {s.reference}
                    {s.page ? ` · p. ${s.page}` : ""}
                  </a>
                </li>
              ))}
            </ul>
            {resultat.methode === "texte" && (
              <p className="mt-2 text-encre-2">
                Extraction à partir du texte de la notice : certaines fréquences peuvent manquer (« non précisée »).
              </p>
            )}
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
            <fieldset className="flex items-center gap-2">
              <legend className="sr-only">Filtrer par gravité</legend>
              <span className="text-encre-2">Gravité :</span>
              {(["toutes", ...GRAVITES] as const).map((g) => (
                <button
                  key={g}
                  type="button"
                  aria-pressed={filtre === g}
                  onClick={() => setFiltre(g)}
                  className={`rounded-full border px-3 py-1 ${filtre === g ? "border-marque bg-marque text-white" : "border-trait bg-surface"}`}
                >
                  {g === "toutes" ? `toutes (${resultat.nb_effets})` : `${g} (${compte[g] ?? 0})`}
                </button>
              ))}
            </fieldset>
            <label className="flex items-center gap-2">
              <span className="text-encre-2">Trier par :</span>
              <select
                value={tri}
                onChange={(e) => setTri(e.target.value as Tri)}
                className="rounded-md border border-trait bg-surface px-2 py-1"
              >
                <option value="gravite">gravité, puis fréquence</option>
                <option value="frequence">fréquence, puis gravité</option>
              </select>
            </label>
          </div>

          <div className="mt-3 overflow-x-auto rounded-md border border-trait bg-surface">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead className="border-b border-trait text-encre-2">
                <tr>
                  <th scope="col" className="px-3 py-2 font-medium">Effet</th>
                  <th scope="col" className="px-3 py-2 font-medium">Gravité (estimée)</th>
                  <th scope="col" className="px-3 py-2 font-medium">Fréquence</th>
                  <th scope="col" className="px-3 py-2 font-medium">Classe d'organes</th>
                </tr>
              </thead>
              <tbody>
                {lignes.map((e, i) => (
                  <tr key={`${e.effet}-${e.frequence}-${i}`} className="border-b border-trait last:border-0">
                    <td className="px-3 py-2">{e.effet}</td>
                    <td className="px-3 py-2">
                      <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 ${STYLE_GRAVITE[e.gravite].classes}`}>
                        <span aria-hidden="true">{STYLE_GRAVITE[e.gravite].symbole}</span>
                        {e.gravite}
                      </span>
                    </td>
                    <td className="px-3 py-2" title={resultat.definitions_frequence[e.frequence] ?? ""}>
                      {e.frequence}
                    </td>
                    <td className="px-3 py-2 text-encre-2">{e.classe_organe ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-encre-2">
            La gravité est une estimation automatique par mots-clés, pas une information de la notice. Fréquences :{" "}
            {Object.entries(resultat.definitions_frequence)
              .map(([f, d]) => `${f} (${d})`)
              .join(" ; ")}
            .
          </p>
        </>
      )}
    </section>
  );
}
