// Page Benchmarks : résultats versionnés de eval/results/ (GET /api/benchmarks). Un onglet par type de résultat
// (préfixe du fichier), les mesures du plus récent au plus ancien, puis : chiffres clés, graphiques, tableau.
//   retrieval  : hit@k (k de 1 à 10) tiré du détail par question, scores par configuration ;
//   embeddings : une métrique choisie, par taille de passage et par retriever, et le classement ;
//   generation : agent complet contre RAG naïf, réponses notées par un LLM-juge (eval/run_generation.py) ;
//   classifier : entraînement (meta.historique), perte, scores par configuration ;
//   latency    : temps par nœud de l'agent, latences p50 et p95.
import { type ReactNode, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, type DetailBenchmark, type ResumeBenchmark } from "../api";
import { Icone, type NomIcone } from "../components/Icones";
import { Kpi, TableauScores } from "../components/Mesures";
import { Carte, Classement, GraphiqueDurees, GraphiquePerte, GraphiqueReglable, GraphiqueScores } from "../components/TableauDeBord";
import { dateLongue, heure } from "../dates";
import { classer, couleur, meilleure, type Moyennes, nombre, NOEUDS, PLAFOND, pourcent, SCORES, titre } from "../mesures";

const ONGLETS: { type: string; nom: string; icone: NomIcone }[] = [
  { type: "retrieval", nom: "Retrieval", icone: "loupe" },
  { type: "embeddings", nom: "Embeddings", icone: "couches" },
  { type: "generation", nom: "Génération", icone: "message" },
  { type: "classifier", nom: "Classifieur", icone: "cible" },
  { type: "latency", nom: "Latence", icone: "chrono" },
];
const ICONES: Record<string, NomIcone> = {
  "hit@5": "cible",
  "recall@5": "couches",
  "recall@10": "couches",
  mrr: "rang",
  "ndcg@10": "courbe",
  fidelite: "bouclier",
  exactitude_citations: "sceau",
  accord_reference: "cible",
  abstention_rappel: "interdit",
  fausses_abstentions: "info",
  f1_macro: "trophee",
  rappel_grave: "alerte",
  precision_grave: "cible",
  exactitude: "sceau",
};
const NOMS_TYPES: Record<string, string> = {
  info_generale: "infos générales",
  effets_indesirables: "effets indésirables",
  interaction: "interactions",
  non_repondable: "sans réponse possible",
};
const REFERENCE = "bm25";
const SEPARATEUR = " · ";

/** « 20 novembre 2026 », avec l'heure s'il y a deux mesures du même type ce jour-là. */
function dateMesure(x: ResumeBenchmark, memeType: ResumeBenchmark[]): string {
  const jour = dateLongue(x.date);
  return memeType.some((y) => y !== x && dateLongue(y.date) === jour) ? `${jour}, ${heure(x.date)}` : jour;
}

function Grille({ children, colonnes }: { children: ReactNode; colonnes: string }) {
  return <div className={`grid gap-4 ${colonnes}`}>{children}</div>;
}

function Choix({ nom, options, valeur, changer }: { nom: string; options: string[]; valeur: string; changer: (v: string) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={nom}>
      <span className="mr-1 text-[13px] text-encre-2">{nom}</span>
      {options.map((o) => (
        <button
          key={o}
          type="button"
          aria-pressed={o === valeur}
          onClick={() => changer(o)}
          className={`btn btn-doux ${o === PLAFOND ? "border-dashed" : ""}`}
          title={o === PLAFOND ? "Plafond théorique : la bonne rubrique est donnée par le jeu de test" : undefined}
        >
          {titre(o)}
        </button>
      ))}
    </div>
  );
}

const lignesScores = (moyennes: Moyennes, metriques: string[]) =>
  metriques.map((m) => ({
    nom: m,
    valeurs: Object.fromEntries(Object.entries(moyennes).map(([c, v]) => [c, v[m] ?? 0])),
    meilleure: meilleure(moyennes, m),
  }));

/** hit@k pour k de 1 à 10. Le rang du premier bon passage est 1 / mrr (mrr = 0 : aucun parmi les 10). */
function GraphiqueHitK({ nom, moyennes, choisie }: { nom: string; moyennes: Moyennes; choisie: string }) {
  const [detail, setDetail] = useState<DetailBenchmark | null>(null);
  const [echec, setEchec] = useState(false);
  useEffect(() => {
    let actuel = true;
    api.benchmark(nom).then((d) => actuel && setDetail(d)).catch(() => actuel && setEchec(true));
    return () => {
      actuel = false;
    };
  }, [nom]);
  const configs = Object.keys(moyennes);
  const rangs = Object.entries(detail?.configs ?? {})
    .filter(([, c]) => c.details?.length)
    .map(([config, c]) => ({ config, rangs: c.details!.map((q) => (q.mrr > 0 ? Math.round(1 / q.mrr) : Infinity)) }));
  const entete = "hit@k : questions avec au moins un bon passage parmi les k premiers";
  if (!rangs.some((r) => r.config === choisie)) {
    return (
      <Carte titre={entete}>
        {echec || detail ? (
          <p className="mt-4 text-encre-2">Le détail par question n'est pas disponible pour ce résultat.</p>
        ) : (
          <div className="attend mt-4 h-[24rem] rounded-2xl" role="status" aria-label="Chargement du détail par question" />
        )}
      </Carte>
    );
  }
  const donnees: Record<string, number>[] = Array.from({ length: 10 }, (_, i) => ({
    k: i + 1,
    ...Object.fromEntries(rangs.map((r) => [r.config, r.rangs.filter((x) => x <= i + 1).length / r.rangs.length])),
  }));
  const autres = rangs.map((r) => r.config).filter((c) => c !== choisie);
  const avecReference = autres.includes(REFERENCE);
  const premiere = classer(moyennes, "hit@5")[0].nom;
  return (
    <Carte
      titre={entete}
      texte={
        choisie === PLAFOND
          ? "Plafond théorique : la bonne rubrique est fournie par le jeu de test. Ce n'est pas un score de l'agent."
          : `${choisie} place un bon passage parmi les 5 premiers pour ${pourcent(donnees[4][choisie])} des ${rangs[0].rangs.length} questions.`
      }
    >
      <GraphiqueReglable
        key={choisie}
        graphique={{
          donnees,
          cleX: "k",
          nomX: (v) => `k = ${v}`,
          titreAxe: "k : nombre de passages lus",
          barres: { cle: choisie, nom: choisie },
          accent: 5,
          comparer: avecReference ? REFERENCE : undefined,
        }}
        courbes={autres.map((c) => ({
          cle: c,
          nom: c === PLAFOND ? `${c} (plafond théorique)` : c,
          couleur: couleur(c, configs),
          pointille: c === REFERENCE || c === PLAFOND,
        }))}
        parDefaut={[REFERENCE, choisie === "dense" ? premiere : "dense"].filter((c) => autres.includes(c))}
        repere={
          avecReference
            ? { valeur: donnees[9][REFERENCE], libelle: `BM25, 10 PASSAGES : ${pourcent(donnees[9][REFERENCE])}`, nom: "repère bm25 (k = 10)" }
            : undefined
        }
      />
    </Carte>
  );
}

function VueRetrieval({ b, scores, choisie }: { b: ResumeBenchmark; scores: string[]; choisie: string }) {
  return (
    <>
      <Grille colonnes="grid-cols-2 lg:grid-cols-4">
        {scores.filter((m) => m !== "recall@10").map((m, i) => (
          <Kpi key={m} icone={ICONES[m]} moyennes={b.moyennes} metrique={m} config={choisie} reference={REFERENCE} principal={i === 0} delai={i}
            enPourcent={m.startsWith("hit")} />
        ))}
      </Grille>
      <Grille colonnes="lg:grid-cols-2 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <GraphiqueHitK key={b.nom} nom={b.nom} moyennes={b.moyennes} choisie={choisie} />
        <Carte titre="Scores par configuration" texte="De 0 à 1, plus haut = meilleur. Le meilleur score mesuré est écrit sur sa barre.">
          <GraphiqueScores lignes={lignesScores(b.moyennes, scores)} series={Object.keys(b.moyennes)} etiquette={titre} />
        </Carte>
      </Grille>
    </>
  );
}

/** Configurations « taille · modèle · retriever » : un groupe par taille, une barre par retriever. */
function VueEmbeddings({ b, scores, metrique, changer }: { b: ResumeBenchmark; scores: string[]; metrique: string; changer: (m: string) => void }) {
  const tailles = new Map<string, Record<string, number>>();   // l'ordre du fichier est gardé
  const series: string[] = [];
  for (const [config, m] of Object.entries(b.moyennes)) {
    const [taille, ...reste] = config.split(SEPARATEUR);
    const serie = reste.join(SEPARATEUR);
    if (!series.includes(serie)) series.push(serie);
    tailles.set(taille, { ...tailles.get(taille), [serie]: m[metrique] ?? 0 });
  }
  const top = meilleure(b.moyennes, metrique);
  return (
    <>
      <Grille colonnes="grid-cols-2 md:grid-cols-3 xl:grid-cols-5">
        {scores.map((m, i) => {
          const c = classer(b.moyennes, m);
          const premiers = c.filter((x) => x.valeur === c[0].valeur).map((x) => x.nom);
          return (
            <Kpi key={m} icone={ICONES[m]} moyennes={b.moyennes} metrique={m} config={c[0].nom} principal={m === metrique} choisir={() => changer(m)} delai={i}
              reference={c[c.length - 1].nom} enPourcent={m.startsWith("hit")}
              detail={`${premiers.join(" et ")}${premiers.length > 1 ? " (ex æquo)" : ""}, écart avec ${c[c.length - 1].nom}`} />
          );
        })}
      </Grille>
      <Grille colonnes="lg:grid-cols-2 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Carte titre={`${titre(metrique)} par taille de passage et par retriever`} texte="De 0 à 1, plus haut = meilleur. Le meilleur score mesuré est écrit sur sa barre.">
          <GraphiqueScores lignes={[...tailles].map(([nom, valeurs]) => ({ nom, valeurs, meilleure: top }))} series={series} etiquette={(n) => `passages : ${n}`} />
        </Carte>
        <Carte titre={`Classement selon ${titre(metrique)}`} texte="Taille des passages · modèle · retriever">
          <Classement moyennes={b.moyennes} metrique={metrique} />
        </Carte>
      </Grille>
    </>
  );
}

/** Scores de validation à chaque époque de l'entraînement (classifier.train) ; la perte a sa propre échelle. */
function VueClassifieur({ b, scores }: { b: ResumeBenchmark; scores: string[] }) {
  const historique = Array.isArray(b.meta.historique) && b.meta.historique.length > 1 ? (b.meta.historique as Record<string, number>[]) : null;
  const f1 = historique?.map((h) => h.f1_macro_val) ?? [];
  const meilleureEpoque = historique?.[f1.indexOf(Math.max(...f1))].epoque ?? 0;
  return (
    <>
      <Grille colonnes="grid-cols-2 lg:grid-cols-4">
        {scores.map((m, i) => {
          const c = classer(b.moyennes, m);
          const dernier = c[c.length - 1];
          return (
            <Kpi key={m} icone={ICONES[m]} moyennes={b.moyennes} metrique={m} config={c[0].nom} reference={dernier.nom} principal={i === 0} delai={i}
              enPourcent detail={`${c[0].nom}, écart avec ${dernier.nom}`} />
          );
        })}
      </Grille>
      <Grille colonnes={historique ? "lg:grid-cols-2 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1.1fr)_minmax(0,0.8fr)]" : ""}>
        {historique && (
          <Carte titre="Entraînement : jeu de validation" texte={`Meilleure époque : ${meilleureEpoque}, F1 macro ${pourcent(Math.max(...f1))}.`}>
            <GraphiqueReglable
              graphique={{
                donnees: historique,
                cleX: "epoque",
                nomX: (v) => `époque ${v}`,
                titreAxe: "époque d'entraînement",
                axeCourt: true,
                barres: { cle: "f1_macro_val", nom: "F1 macro" },
                accent: meilleureEpoque,
                etiquettesEnBas: true,
              }}
              courbes={[{ cle: "rappel_grave_val", nom: "Rappel « grave »", couleur: "#6a30b5" }]}
              parDefaut={["rappel_grave_val"]}
            />
          </Carte>
        )}
        <Carte titre="Scores sur le jeu de test" texte="De 0 à 1, plus haut = meilleur. Le meilleur est écrit sur sa barre.">
          <GraphiqueScores lignes={lignesScores(b.moyennes, scores)} series={Object.keys(b.moyennes)} etiquette={titre} />
        </Carte>
        {historique && (
          <Carte titre="Perte d'entraînement" texte="Plus bas = meilleur." classe="lg:col-span-2 xl:col-span-1">
            <GraphiquePerte donnees={historique} cleX="epoque" cle="perte" />
          </Carte>
        )}
      </Grille>
    </>
  );
}

const NAIF = "rag_naif";
/** Notes du juge dans le graphique, avec un nom court ; le reste est dans les cartes et le tableau. */
const NOTES_JUGE: Record<string, string> = {
  fidelite: "fidélité",
  exactitude_citations: "citations",
  pertinence: "pertinence",
  accord_reference: "référence",
};

/** Une métrique mesurée pour une seule configuration ne se compare pas : elle reste dans le tableau. */
function VueGeneration({ b, choisie }: { b: ResumeBenchmark; choisie: string }) {
  const comparables = (metriques: string[]) => metriques.filter((m) => Object.values(b.moyennes).every((v) => m in v));
  const parType = Object.entries((b.meta.questions_par_type ?? {}) as Record<string, number>);
  return (
    <>
      <Grille colonnes="grid-cols-2 md:grid-cols-3 xl:grid-cols-5">
        {comparables(["fidelite", "exactitude_citations", "accord_reference", "abstention_rappel", "fausses_abstentions"]).map((m, i) => (
          <Kpi key={m} icone={ICONES[m]} moyennes={b.moyennes} metrique={m} config={choisie} reference={NAIF} principal={i === 0} delai={i} enPourcent />
        ))}
      </Grille>
      <Grille colonnes="lg:grid-cols-2 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Carte
          titre="Qualité des réponses"
          texte={`De 0 à 1, plus haut = meilleur. Notes d'un LLM-juge, sur les réponses données : à lire avec les fausses abstentions.${parType.length ? ` Questions : ${parType.map(([t, n]) => `${n} ${NOMS_TYPES[t] ?? t}`).join(", ")}.` : ""}`}
        >
          <GraphiqueScores lignes={lignesScores(b.moyennes, comparables(Object.keys(NOTES_JUGE)))} series={Object.keys(b.moyennes)} etiquette={(m) => NOTES_JUGE[m]} />
        </Carte>
        <Carte titre="Latence médiane (p50) et p95" texte="Secondes par question, plus bas = meilleur.">
          <GraphiqueDurees moyennes={b.moyennes} series={["latence_p50_s", "latence_p95_s"]} empile={false} />
        </Carte>
      </Grille>
    </>
  );
}

function VueLatence({ b, choisie }: { b: ResumeBenchmark; choisie: string }) {
  const m = b.moyennes[choisie];
  const commun = { moyennes: b.moyennes, config: choisie, reference: REFERENCE };
  const prixConnu = Number(b.meta.prix_entree_usd_par_million ?? 0) > 0 || Number(b.meta.prix_sortie_usd_par_million ?? 0) > 0;
  return (
    <>
      <Grille colonnes="grid-cols-2 md:grid-cols-3 xl:grid-cols-6">
        <Kpi {...commun} icone="chrono" metrique="latence_p50_s" valeur={`${nombre(m.latence_p50_s, "_s")} s`} principal />
        <Kpi {...commun} icone="courbe" metrique="latence_p95_s" valeur={`${nombre(m.latence_p95_s, "_s")} s`} delai={1} />
        <Kpi {...commun} icone="message" metrique="appels_llm" detail="par question" delai={2} />
        <Kpi
          {...commun}
          icone="couches"
          moyennes={Object.fromEntries(Object.entries(b.moyennes).map(([c, x]) => [c, { tokens: (x.tokens_entree ?? 0) + (x.tokens_sortie ?? 0) }]))}
          metrique="tokens"
          detail={`${nombre(m.tokens_entree)} entrée · ${nombre(m.tokens_sortie)} sortie`}
          delai={3}
        />
        <Kpi {...commun} icone="piece" metrique="cout_usd" reference={prixConnu ? REFERENCE : undefined} valeur={prixConnu ? `${nombre(m.cout_usd, "cout")} $` : "—"}
          detail={prixConnu ? "par question" : "prix non renseigné"} delai={4} />
        <Kpi {...commun} icone="info" metrique="taux_abstention" reference={undefined} valeur={`${Math.round((m.taux_abstention ?? 0) * 100)} %`} detail="questions sans réponse" delai={5} />
      </Grille>
      <Grille colonnes="lg:grid-cols-2 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Carte titre="Temps moyen par nœud de l'agent" texte="Secondes par question.">
          <GraphiqueDurees moyennes={b.moyennes} series={NOEUDS.map((n) => `${n}_s`)} empile />
        </Carte>
        <Carte titre="Latence médiane (p50) et p95" texte="Secondes, plus bas = meilleur.">
          <GraphiqueDurees moyennes={b.moyennes} series={["latence_p50_s", "latence_p95_s"]} empile={false} />
        </Carte>
      </Grille>
    </>
  );
}

export default function BenchmarksPage() {
  const [benchmarks, setBenchmarks] = useState<ResumeBenchmark[] | null>(null);
  const [erreur, setErreur] = useState<string | null>(null);
  // ?resultat=<nom du fichier> : lien direct vers un résultat (utile pour la démo et le rapport)
  const [parametres, setParametres] = useSearchParams();
  const [metriqueChoisie, setMetriqueChoisie] = useState<string | null>(null);
  const [configChoisie, setConfigChoisie] = useState<string | null>(null);

  useEffect(() => {
    api.benchmarks().then(setBenchmarks).catch((e: Error) => setErreur(e.message));
  }, []);

  if (erreur) return <p className="text-[#a8144f]">{erreur}</p>;
  if (!benchmarks) return <div className="attend h-96 rounded-3xl" role="status" aria-label="Chargement" />;
  const b = benchmarks.find((x) => x.nom === parametres.get("resultat")) ?? benchmarks[0];
  if (!b) return <p className="text-encre-2">Aucun résultat dans eval/results/.</p>;

  const memeType = benchmarks.filter((x) => x.type === b.type);
  const autresTypes = [...new Set(benchmarks.map((x) => x.type))].filter((t) => !ONGLETS.some((o) => o.type === t));
  const onglets = [...ONGLETS, ...autresTypes.map((t) => ({ type: t, nom: t, icone: "document" as const }))].filter((o) =>
    benchmarks.some((x) => x.type === o.type),
  );
  const configs = Object.keys(b.moyennes);
  const toutesMetriques = [...new Set(Object.values(b.moyennes).flatMap((m) => Object.keys(m)))];
  const scores = (SCORES[b.type] ?? []).filter((m) => toutesMetriques.includes(m));
  const metrique = metriqueChoisie && scores.includes(metriqueChoisie) ? metriqueChoisie : scores[0];
  const principale = b.type === "latency" ? "latence_p50_s" : ((b.type === "embeddings" ? metrique : scores[0]) ?? toutesMetriques[0]);
  const avecConfig = b.type === "retrieval" || b.type === "latency" || b.type === "generation";
  const choisie = configChoisie && configs.includes(configChoisie) ? configChoisie : b.type === "generation" && "agent" in b.moyennes ? "agent" : (classer(b.moyennes, principale)[0]?.nom ?? configs[0]);
  const ouvrir = (x: ResumeBenchmark) => setParametres({ resultat: x.nom }, { replace: true });

  return (
    <section className="space-y-4 sm:-mt-10">
      <header className="flex flex-wrap items-end justify-between gap-x-8 gap-y-2">
        <h1 className="text-4xl leading-none font-[250] sm:text-[2.75rem]">Benchmarks</h1>
        <p className="text-[15px] text-encre-2">Nos mesures réelles sur le jeu de test.</p>
      </header>

      <div className="ombre rounded-3xl border border-trait bg-white p-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex max-w-full overflow-x-auto sm:gap-1 rounded-2xl bg-[#f6f0fc] p-1" role="group" aria-label="Type de résultat">
            {onglets.map((o) => {
              const actif = o.type === b.type;
              return (
                <button
                  key={o.type}
                  type="button"
                  aria-pressed={actif}
                  onClick={() => !actif && ouvrir(benchmarks.find((x) => x.type === o.type)!)}
                  className={`flex items-center gap-2 rounded-xl px-[0.45rem] py-2 text-[12.5px] whitespace-nowrap transition sm:px-4 sm:text-[15px] ${actif ? "bg-white shadow-[0_6px_16px_-8px_rgb(74_30_120/0.5)]" : "text-encre-2 hover:text-encre"}`}
                >
                  <Icone nom={o.icone} className={`size-[1.1rem] max-sm:hidden ${actif ? "text-framboise" : ""}`} />
                  {o.nom}
                </button>
              );
            })}
          </div>
          <label className="flex max-w-full items-center gap-2 px-1 text-sm">
            <span className="shrink-0 text-encre-2">Mesure du</span>
            <select
              value={b.nom}
              disabled={memeType.length < 2}
              onChange={(e) => ouvrir(memeType.find((x) => x.nom === e.target.value)!)}
              className="btn-doux liste min-w-0 rounded-full"
            >
              {memeType.map((x) => (
                <option key={x.nom} value={x.nom}>
                  {dateMesure(x, memeType)}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-x-6 gap-y-2.5 border-t border-[#f3eef7] px-1 pt-3">
          {avecConfig && <Choix nom="Configuration" options={configs} valeur={choisie} changer={setConfigChoisie} />}
          {b.type === "embeddings" && scores.length > 0 && <Choix nom="Métrique" options={scores} valeur={metrique} changer={setMetriqueChoisie} />}
          <p className="text-[13px] text-encre-2">
            {String(b.meta.nb_questions ?? "?")} {b.type === "classifier" ? "exemples de test" : "questions"}
            {b.type !== "classifier" && ` · passages : ${String(b.meta.mode ?? "?")}`}
            {typeof b.meta.modele === "string" && ` · ${b.meta.modele}`} · commit {b.commit ?? "?"}
          </p>
        </div>
      </div>

      <div key={b.nom} className="space-y-4">
        {b.type === "retrieval" && scores.length > 0 && <VueRetrieval b={b} scores={scores} choisie={choisie} />}
        {b.type === "embeddings" && metrique && <VueEmbeddings b={b} scores={scores} metrique={metrique} changer={setMetriqueChoisie} />}
        {b.type === "classifier" && scores.length > 0 && <VueClassifieur b={b} scores={scores} />}
        {b.type === "generation" && <VueGeneration b={b} choisie={choisie} />}
        {b.type === "latency" && <VueLatence b={b} choisie={choisie} />}
        {typeof b.meta.note === "string" && (
          <p className="flex items-start gap-2.5 px-2 text-[13px] text-encre-2">
            <Icone nom="info" className="size-[1.1rem]" />
            Note : {b.meta.note}.
          </p>
        )}
        <TableauScores moyennes={b.moyennes} metriques={toutesMetriques} principale={principale} choisie={avecConfig ? choisie : undefined} />
        {PLAFOND in b.moyennes && (
          <p className="px-2 text-[13px] text-encre-2">
            {PLAFOND} : plafond théorique, la bonne rubrique est fournie par le jeu de test. Ce n'est pas un score de l'agent.
          </p>
        )}
      </div>
    </section>
  );
}
