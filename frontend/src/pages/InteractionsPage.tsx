// Page interactions (plan, section 6 : page de Fayfa, réalisée avec l'outil check_interaction) : choix de 2
// médicaments, badge de niveau de risque, explication citée (thésaurus ANSM + passages des notices).
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, type Medicament, type ResultatInteraction } from "../api";
import { Niveau } from "../components/Niveau";
import { Attente, ChampsMedicaments, DeuxColonnes, Repli, Titre } from "../components/Recherche";

const METHODES: Record<ResultatInteraction["methode"], string> = {
  thesaurus: "Thésaurus des interactions médicamenteuses de l'ANSM",
  notices: "rubriques interactions des notices (paire absente du thésaurus)",
  aucune: "aucune source",
};
const EXEMPLES: [string, string][] = [
  ["ibuprofène", "warfarine"],
  ["simvastatine", "clarithromycine"],
  ["paracétamol", "amoxicilline"],
];

/** Vrai si un nom saisi (marque, association, inconnu) n'est pas déjà celui de sa substance. */
function nomsDifferents(r: ResultatInteraction): boolean {
  const simple = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  return simple(r.drug_a) !== simple(r.molecules_a.join(", ")) || simple(r.drug_b) !== simple(r.molecules_b.join(", "));
}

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

  const formulaire = (
    <>
      <ChampsMedicaments
        champs={[
          { id: "medicament-a", libelle: "Premier médicament", valeur: a, changer: setA },
          { id: "medicament-b", libelle: "Second médicament", valeur: b, changer: setB },
        ]}
        medicaments={medicaments}
        charge={charge}
        action="Vérifier"
        soumettre={() => void verifier(a, b)}
      />
      <ul aria-label="Exemples" className="mt-5">
        {EXEMPLES.map(([x, y]) => (
          <li key={`${x}-${y}`}>
            <button
              type="button"
              disabled={charge}
              className="w-full py-1.5 text-left text-sm text-encre-2 transition-colors hover:text-[#a8144f]"
              onClick={() => {
                setA(x);
                setB(y);
                void verifier(x, y);
              }}
            >
              {x} + {y}
            </button>
          </li>
        ))}
      </ul>
    </>
  );

  return (
    <section className="mx-auto max-w-5xl">
      <Titre>Interactions</Titre>
      <DeuxColonnes
        gauche={formulaire}
        droite={
          <div aria-live="polite">
            {!resultat && (
              <Attente>
                {erreur ?? "Choisissez deux médicaments pour savoir s'ils peuvent être pris ensemble, selon l'ANSM."}
              </Attente>
            )}

            {resultat && (
              <div className="apparait" key={`${resultat.drug_a}-${resultat.drug_b}`}>
                <Niveau
                  paire={`${resultat.drug_a} et ${resultat.drug_b}`}
                  niveau={resultat.niveau}
                  libelle={resultat.libelle_niveau}
                />

                <div className="mb-7 mt-6 max-w-[68ch] space-y-4 leading-relaxed">
                  {resultat.conduite && <p>{resultat.conduite}</p>}
                  {resultat.mecanisme && (
                    <p>
                      <span className="block text-xs text-encre-2">Mécanisme</span>
                      {resultat.mecanisme}
                    </p>
                  )}
                  {resultat.message && <p>{resultat.message}</p>}
                  <p className="text-xs text-encre-2">
                    {nomsDifferents(resultat) &&
                      `Substances : ${resultat.molecules_a.join(", ") || "inconnu"} + ${resultat.molecules_b.join(", ") || "inconnu"}. `}
                    Source du niveau : {METHODES[resultat.methode]}.
                  </p>
                </div>

                {resultat.entrees_thesaurus.length > 0 && (
                  <Repli titre="Thésaurus ANSM, septembre 2023" nombre={resultat.entrees_thesaurus.length}>
                    <ul className="space-y-5 text-[15px] leading-relaxed">
                      {resultat.entrees_thesaurus.map((e) => (
                        <li key={`${e.sujet}-${e.partenaire}-${e.page}`}>
                          <p className="font-medium">
                            {e.sujet} + {e.partenaire}
                          </p>
                          <p className="text-sm text-encre-2">
                            {e.niveaux.join(" / ")} · page {e.page}
                          </p>
                          {e.conduite && <p className="mt-1">{e.conduite}</p>}
                          {e.mecanisme && <p className="mt-1 text-encre-2">{e.mecanisme}</p>}
                        </li>
                      ))}
                    </ul>
                  </Repli>
                )}

                {resultat.passages.length > 0 && (
                  <Repli titre="Ce que disent les notices" nombre={resultat.passages.length}>
                    <ol className="space-y-5 text-[15px] leading-relaxed">
                      {resultat.passages.map((p) => (
                        <li key={p.chunk_id}>
                          <a className="font-medium text-[#a8144f] hover:underline" href={p.url} target="_blank" rel="noreferrer">
                            [{p.rang}] {p.reference} ↗
                          </a>
                          {(p.niveau || p.interaction_avec) && (
                            <p className="text-sm text-encre-2">
                              {p.niveau}
                              {p.niveau && p.interaction_avec && " · "}
                              {p.interaction_avec && `avec : ${p.interaction_avec}`}
                            </p>
                          )}
                          <p className="mt-1">{p.extrait}</p>
                        </li>
                      ))}
                    </ol>
                  </Repli>
                )}

                <p className="border-t border-[#ececef] pt-4 text-xs text-encre-2">{resultat.avertissement}</p>
              </div>
            )}
          </div>
        }
      />
    </section>
  );
}
