// Page interactions (plan, section 6 : page de Fayfa, réalisée avec l'outil check_interaction) : choix de 2
// médicaments, badge de niveau de risque, explication citée (thésaurus ANSM + passages des notices).
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, type Medicament, type ResultatInteraction } from "../api";
import { Icone } from "../components/Icones";
import { GeluleOuverte } from "../components/Illustrations";
import { ECHELLE, NiveauDetaille, STYLES } from "../components/Niveau";
import { ListeMedicaments, Repli } from "../components/Recherche";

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

function Champ({
  id,
  libelle,
  valeur,
  changer,
  teinte,
}: {
  id: string;
  libelle: string;
  valeur: string;
  changer: (v: string) => void;
  teinte: string;
}) {
  return (
    <label
      htmlFor={id}
      className="flex min-w-0 flex-1 cursor-text items-center gap-4 rounded-2xl border border-[#e3d8ee] bg-[#fbf8fe] p-3.5 transition hover:border-[#c9b3e6] focus-within:border-framboise focus-within:bg-white focus-within:ring-4 focus-within:ring-framboise/10"
    >
      <span className={`grid size-12 shrink-0 place-items-center rounded-xl ${teinte}`}>
        <Icone nom="gelule" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm text-encre-2">{libelle}</span>
        <input
          id={id}
          list="liste-medicaments"
          value={valeur}
          onChange={(e) => changer(e.target.value)}
          onFocus={(e) => e.target.select()}
          autoComplete="off"
          className="w-full bg-transparent font-titre text-xl outline-none sm:text-2xl"
        />
      </span>
    </label>
  );
}

/** Avant la première vérification : ce que veulent dire les quatre niveaux de l'ANSM. */
function GuideNiveaux() {
  return (
    <section aria-labelledby="guide-niveaux" className="mt-12">
      <h2 id="guide-niveaux" className="text-2xl font-light">
        Les quatre niveaux de l'ANSM
      </h2>
      <ol className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {ECHELLE.map((n, i) => (
          <li key={n} className="apparait ombre flex flex-col rounded-3xl border border-trait bg-white p-6" style={{ animationDelay: `${0.15 + i * 0.08}s` }}>
            <div className={`flex items-center justify-between ${STYLES[n].texte}`}>
              <Icone nom={STYLES[n].icone} className="size-7" />
              <span className="flex gap-1" role="img" aria-label={`Niveau ${STYLES[n].cran} sur 4`}>
                {ECHELLE.map((m) => (
                  <span key={m} className={`h-1 w-4 rounded-full ${STYLES[m].cran <= STYLES[n].cran ? STYLES[n].barre : "bg-[#e9e2ef]"}`} />
                ))}
              </span>
            </div>
            <h3 className="mt-5 font-titre text-lg first-letter:uppercase">{n}</h3>
            <p className="mt-1.5 text-[15px] leading-relaxed text-encre-2">{STYLES[n].sens}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}

export default function InteractionsPage() {
  // ?a=…&b=… : lien direct vers une paire (démo, rapport) ; la vérification part au chargement
  const [parametres, setParametres] = useSearchParams();
  const [medicaments, setMedicaments] = useState<Medicament[]>([]);
  const [a, setA] = useState(parametres.get("a") ?? "ibuprofène");
  const [b, setB] = useState(parametres.get("b") ?? "warfarine");
  const [resultat, setResultat] = useState<ResultatInteraction | null>(null);
  const [verifiee, setVerifiee] = useState<[string, string] | null>(null);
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
    setVerifiee([x, y]);
    if (majUrl) setParametres({ a: x.trim(), b: y.trim() }, { replace: true });
    setCharge(true);
    setErreur(null);
    try {
      setResultat(await api.interaction(x.trim(), y.trim()));
    } catch (err) {
      setResultat(null);
      setVerifiee(null);
      setErreur(err instanceof Error ? err.message : String(err));
    } finally {
      setCharge(false);
    }
  }

  // la gélule se ferme sur la paire vérifiée et se rouvre dès qu'un nom change
  const fermee = verifiee !== null && verifiee[0] === a && verifiee[1] === b;
  const connus = resultat !== null && resultat.molecules_a.length > 0 && resultat.molecules_b.length > 0;
  const explications = [
    { titre: "Que faire ?", icone: "consigne" as const, texte: resultat?.conduite },
    { titre: "Pourquoi ?", icone: "fiole" as const, texte: resultat?.mecanisme },
  ].filter((x) => x.texte);

  return (
    <section className="-mt-5 sm:-mt-8">
      <div className="bandeau relative overflow-hidden rounded-[2rem] px-6 pt-5 pb-36 text-white sm:px-12 sm:pt-14 sm:pb-40 lg:rounded-[2.5rem] lg:px-16">
        {/* la gélule se referme sur la paire vérifiée */}
        <div className="flex h-36 items-center justify-center sm:absolute sm:inset-y-0 sm:right-0 sm:h-auto sm:w-[46%] sm:pb-20 lg:w-[44%]">
          <GeluleOuverte fermee={fermee} className="w-52 shrink-0 rotate-[34deg] sm:w-72 lg:w-[27rem]" />
        </div>
        <div className="relative mt-2 sm:mt-0 sm:w-[54%]">
          <h1 className="text-4xl leading-[1.06] font-light text-balance sm:text-5xl lg:text-[3.5rem]">Interactions médicamenteuses</h1>
          <p className="mt-4 max-w-[42ch] text-pretty text-white sm:text-lg">
            Deux médicaments peuvent-ils être pris ensemble ? La réponse du thésaurus officiel de l'ANSM.
          </p>
        </div>
      </div>

      <div className="relative -mt-28 px-3 sm:px-8 lg:px-12">
        <div className="rounded-[1.75rem] bg-white p-4 shadow-[0_30px_70px_-34px_rgb(44_17_56/0.55)] ring-1 ring-trait sm:p-6">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void verifier(a, b);
            }}
            className="flex flex-col gap-3 lg:flex-row lg:items-center"
          >
            <Champ id="medicament-a" libelle="Premier médicament" valeur={a} changer={setA} teinte="bg-[#fde7ef] text-framboise" />
            <span aria-hidden="true" className="hidden font-titre text-2xl font-light text-encre-2 lg:block">
              +
            </span>
            <Champ id="medicament-b" libelle="Second médicament" valeur={b} changer={setB} teinte="bg-[#ece0fc] text-[#5b2488]" />
            <ListeMedicaments medicaments={medicaments} />
            <button type="submit" disabled={charge} className="btn btn-framboise h-14 shrink-0 gap-2.5 rounded-2xl px-8 text-base lg:h-[4.75rem]">
              {charge ? (
                <span className="size-5 animate-spin rounded-full border-2 border-white/40 border-t-white" aria-hidden="true" />
              ) : (
                <Icone nom="loupe" className="size-5" />
              )}
              {charge ? "Vérification…" : "Vérifier"}
            </button>
          </form>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <span className="mr-1 text-sm text-encre-2" id="exemples">
              Exemples :
            </span>
            <ul aria-labelledby="exemples" className="flex flex-wrap gap-2">
              {EXEMPLES.map(([x, y]) => (
                <li key={`${x}-${y}`}>
                  <button
                    type="button"
                    disabled={charge}
                    aria-pressed={a === x && b === y}
                    className="btn btn-doux"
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
          </div>
        </div>
      </div>

      <div aria-live="polite" aria-busy={charge}>
        {erreur && (
          <p className="apparait mt-10 flex items-center gap-4 rounded-3xl border border-trait p-6 text-lg">
            <Icone nom="alerte" className="size-7 text-framboise" />
            {erreur}
          </p>
        )}

        {charge && !resultat && (
          <div className="mt-10 grid gap-4 lg:grid-cols-12" role="status" aria-label="Vérification en cours">
            <div className="attend h-80 rounded-[1.75rem] lg:col-span-6" />
            <div className="attend h-80 rounded-[1.75rem] lg:col-span-6" />
          </div>
        )}

        {resultat && (
          // résultat estompé dès qu'il ne correspond plus aux noms écrits dans le formulaire
          <div className={`mt-10 transition-opacity ${fermee && !charge ? "" : "opacity-40"}`}>
            <div key={`${resultat.drug_a}-${resultat.drug_b}`}>
              <div className="grid gap-4 lg:grid-cols-2">
                <div className="apparait">
                  <NiveauDetaille
                    paire={`${resultat.drug_a} et ${resultat.drug_b}`}
                    niveau={resultat.niveau}
                    // un nom inconnu ne doit pas se lire « aucune interaction »
                    libelle={connus ? resultat.libelle_niveau : "Médicament introuvable"}
                  />
                </div>
                <div className="grid gap-4">
                  {explications.map((x, i) => (
                    <div
                      key={x.titre}
                      className="apparait ombre rounded-[1.75rem] border border-trait bg-white p-7 sm:p-8"
                      style={{ animationDelay: `${0.12 + i * 0.1}s` }}
                    >
                      <h3 className="flex items-center gap-3.5 font-titre text-xl">
                        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-[#f1e8fd] text-[#5b2488]">
                          <Icone nom={x.icone} className="size-5" />
                        </span>
                        {x.titre}
                      </h3>
                      <p className="mt-4 max-w-[62ch] text-[17px] leading-relaxed whitespace-pre-line">{x.texte}</p>
                    </div>
                  ))}
                  {resultat.message && (
                    <div
                      className="apparait ombre flex flex-col justify-center rounded-[1.75rem] border border-trait bg-white p-7 sm:p-8"
                      style={{ animationDelay: "0.12s" }}
                    >
                      <p className="max-w-[58ch] text-lg leading-relaxed">{resultat.message}</p>
                    </div>
                  )}
                </div>
              </div>

              {resultat.entrees_thesaurus.length + resultat.passages.length > 0 && (
                <div className="apparait ombre mt-4 rounded-[1.75rem] border border-trait bg-white px-6 sm:px-8" style={{ animationDelay: "0.3s" }}>
                  {resultat.entrees_thesaurus.length > 0 && (
                      <Repli titre="Thésaurus ANSM, septembre 2023" nombre={resultat.entrees_thesaurus.length} icone="livre">
                        <ul className="max-w-[80ch] space-y-6 text-[15px] leading-relaxed">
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
                      <Repli titre="Ce que disent les notices" nombre={resultat.passages.length} icone="document">
                        <ol className="max-w-[80ch] space-y-6 text-[15px] leading-relaxed">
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
  
                </div>
              )}

              <div className="mt-6 flex items-start gap-3 px-2 text-sm leading-relaxed text-encre-2">
                <Icone nom="info" className="mt-0.5 size-5" />
                <p>
                  {nomsDifferents(resultat) &&
                    `Substances : ${resultat.molecules_a.join(", ") || "inconnu"} + ${resultat.molecules_b.join(", ") || "inconnu"}. `}
                  Source du niveau : {METHODES[resultat.methode]}. {resultat.avertissement}
                </p>
              </div>
            </div>
          </div>
        )}
      </div>

      {!resultat && !charge && <GuideNiveaux />}
    </section>
  );
}
