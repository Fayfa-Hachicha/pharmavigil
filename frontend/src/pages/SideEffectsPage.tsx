// Page effets indésirables : tableau trié par gravité ou par fréquence (GET /api/side-effects).
import { useEffect, useMemo, useState } from "react";

import { api, type EffetIndesirable, type Frequence, type Gravite, type Medicament, type ResultatEffets } from "../api";
import { Attente, ChampsMedicaments, DeuxColonnes, Titre } from "../components/Recherche";
import { dateLongue } from "../dates";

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
  grave: { symbole: "▲", classes: "text-red-700" },
  modéré: { symbole: "◆", classes: "text-amber-800" },
  bénin: { symbole: "●", classes: "text-emerald-800" },
  "non classé": { symbole: "○", classes: "text-encre-2" },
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

  const trouve = resultat && resultat.nb_effets > 0 ? resultat : null;
  const formulaire = (
    <>
      <ChampsMedicaments
        champs={[{ id: "medicament", libelle: "Substance ou nom commercial", valeur: saisie, changer: setSaisie }]}
        medicaments={medicaments}
        charge={charge}
        action="Afficher"
        soumettre={() => void chercher(saisie)}
      />
      {trouve && (
        <>
          <fieldset className="mt-6">
            <legend className="pb-1 text-xs text-encre-2">Gravité estimée</legend>
            {(["toutes", ...GRAVITES] as const).map((g) => (
              <button
                key={g}
                type="button"
                aria-pressed={filtre === g}
                onClick={() => setFiltre(g)}
                className={`flex w-full items-center justify-between py-1.5 text-left text-sm transition-colors ${
                  filtre === g ? "text-[#a8144f]" : "text-encre-2 hover:text-encre"
                }`}
              >
                {g}
                <span className="tabular-nums">{g === "toutes" ? trouve.nb_effets : (compte[g] ?? 0)}</span>
              </button>
            ))}
          </fieldset>
          <label className="mt-5 block text-xs text-encre-2">
            Trier par
            <select
              value={tri}
              onChange={(e) => setTri(e.target.value as Tri)}
              className="-ml-1 mt-1 block w-full border-b border-[#e2e2e6] bg-transparent pb-1.5 text-sm text-encre"
            >
              <option value="gravite">gravité, puis fréquence</option>
              <option value="frequence">fréquence, puis gravité</option>
            </select>
          </label>
        </>
      )}
    </>
  );

  return (
    <section>
      <Titre>Effets indésirables</Titre>
      <DeuxColonnes
        gauche={formulaire}
        droite={
          <div aria-live="polite">
            {!trouve && (
              <Attente>
                {erreur ??
                  resultat?.message ??
                  "Choisissez un médicament pour voir les effets listés dans sa notice, avec leur fréquence."}
              </Attente>
            )}
            {trouve && (
              <div className="apparait" key={trouve.drug}>
                <p className="text-sm text-encre-2">
                  {trouve.source} {trouve.doc_type === "rcp" ? "RCP" : "Notice"}
                  {trouve.revision_date && ` · révisé le ${dateLongue(trouve.revision_date)}`}
                </p>
                <h2 className="mt-1 text-balance text-[1.75rem] font-light leading-tight">
                  {trouve.drug_name}
                </h2>
                <ul className="mt-2 text-sm">
                  {trouve.sources.map((s) => (
                    <li key={s.chunk_id}>
                      <a className="text-[#a8144f] hover:underline" href={s.url} title={s.reference} target="_blank" rel="noreferrer">
                        Voir la notice{s.page ? `, page ${s.page}` : ""} ↗
                      </a>
                    </li>
                  ))}
                </ul>
                {trouve.methode === "texte" && (
                  <p className="mt-2 text-sm text-encre-2">
                    Extraction à partir du texte de la notice : certaines fréquences peuvent manquer (« non précisée »).
                  </p>
                )}
                <ul className="mt-4 sm:hidden">
                  {lignes.map((e, i) => (
                    <li key={`${e.effet}-${e.frequence}-${i}`} className="border-b border-[#ececef] py-3 last:border-0">
                      <p>{e.effet}</p>
                      <p className="mt-0.5 text-sm text-encre-2">
                        <span className={STYLE_GRAVITE[e.gravite].classes}>
                          <span aria-hidden="true">{STYLE_GRAVITE[e.gravite].symbole}</span> {e.gravite}
                        </span>{" "}
                        · {e.frequence}
                      </p>
                      {e.classe_organe && <p className="mt-0.5 text-xs text-encre-2">{e.classe_organe}</p>}
                    </li>
                  ))}
                </ul>
                <div className="mt-3 hidden overflow-x-auto sm:block">
                  <table className="w-full min-w-[640px] text-left text-sm">
                    <thead className="border-b border-[#e2e2e6] text-encre-2">
                      <tr>
                        <th scope="col" className="px-3 py-3 first:pl-0 text-xs font-normal">Effet</th>
                        <th scope="col" className="px-3 py-3 first:pl-0 text-xs font-normal">Gravité</th>
                        <th scope="col" className="px-3 py-3 first:pl-0 text-xs font-normal">Fréquence</th>
                        <th scope="col" className="px-3 py-3 first:pl-0 text-xs font-normal">Classe d'organes</th>
                      </tr>
                    </thead>
                    <tbody>
                      {lignes.map((e, i) => (
                        <tr key={`${e.effet}-${e.frequence}-${i}`} className="border-b border-[#ececef] last:border-0">
                          <td className="px-3 py-3 first:pl-0">{e.effet}</td>
                          <td className="px-3 py-3 first:pl-0">
                            <span className={`inline-flex items-center gap-2 whitespace-nowrap ${STYLE_GRAVITE[e.gravite].classes}`}>
                              <span aria-hidden="true">{STYLE_GRAVITE[e.gravite].symbole}</span>
                              {e.gravite}
                            </span>
                          </td>
                          <td className="px-3 py-3 first:pl-0" title={trouve.definitions_frequence[e.frequence] ?? ""}>
                            {e.frequence}
                          </td>
                          <td className="px-3 py-3 first:pl-0 text-encre-2">{e.classe_organe ?? "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <p className="mt-2 text-xs text-encre-2">
                  La gravité est une estimation automatique par mots-clés, pas une information de la notice. Fréquences :{" "}
                  {Object.entries(trouve.definitions_frequence)
                    .map(([f, d]) => `${f} (${d})`)
                    .join(" ; ")}
                  .
                </p>
              </div>
            )}
          </div>
        }
      />
    </section>
  );
}
