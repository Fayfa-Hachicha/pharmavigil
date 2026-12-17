// Client de l'API FastAPI (voir api/main.py). Les types reprennent les modèles Pydantic du backend.

export type Gravite = "grave" | "modéré" | "bénin" | "non classé";
export type Frequence =
  | "très fréquent"
  | "fréquent"
  | "peu fréquent"
  | "rare"
  | "très rare"
  | "fréquence indéterminée"
  | "non précisée";

export interface Medicament {
  cle: string;
  nom: string;
}

export interface EffetIndesirable {
  effet: string;
  frequence: Frequence;
  classe_organe: string | null;
  gravite: Gravite;
  gravite_methode: "regles" | "classifieur";
  chunk_id: string;
  reference: string;
  url: string;
  page: number | null;
}

export interface ResultatEffets {
  drug: string;
  drug_name: string | null;
  source: string | null;
  doc_type: string | null;
  revision_date: string | null;
  methode: "tableaux_html" | "texte" | "aucune";
  nb_effets: number;
  effets: EffetIndesirable[];
  sources: { chunk_id: string; reference: string; url: string; page: number | null }[];
  definitions_frequence: Record<string, string>;
  message: string | null;
}

export type NiveauInteraction =
  | "contre-indiquée"
  | "déconseillée"
  | "précaution d'emploi"
  | "à prendre en compte"
  | "aucune trouvée";

export interface EntreeThesaurus {
  sujet: string;
  partenaire: string;
  niveaux: string[];
  conduite: string;
  mecanisme: string;
  page: number;
  reference: string;
}

export interface PassageTrouve {
  rang: number;
  chunk_id: string;
  texte: string;
  reference: string;
  drug_name: string;
  source: string;
  doc_type: string;
  section: string;
  url: string;
  page: number | null;
  niveau: string | null;
  interaction_avec: string | null;
  extrait: string;
}

export interface ResultatInteraction {
  drug_a: string;
  drug_b: string;
  molecules_a: string[];
  molecules_b: string[];
  niveau: NiveauInteraction;
  libelle_niveau: string;
  methode: "thesaurus" | "notices" | "aucune";
  mecanisme: string | null;
  conduite: string | null;
  entrees_thesaurus: EntreeThesaurus[];
  passages: PassageTrouve[];
  sources: string[];
  avertissement: string;
  message: string | null;
}

export interface ResumeBenchmark {
  nom: string;
  type: string;
  date: string | null;
  commit: string | null;
  meta: Record<string, unknown>;
  moyennes: Record<string, Record<string, number>>;
}

/** Fichier de résultat complet ; seuls les champs lus par la page Benchmarks sont décrits. */
export interface DetailBenchmark {
  configs: Record<string, { details?: { id: string; mrr: number }[] }>;
}

/** Une citation [numero] de la réponse (Passage.source_ui côté backend, rag/types.py). */
export interface SourceCitee {
  numero: number;
  chunk_id?: string;
  reference: string;
  extrait: string;
  drug_name?: string | null;
  source?: string | null;
  doc_type?: string | null;
  section?: string | null;
  url: string | null;
  page: number | null;
  /** Seulement pour une entrée du thésaurus : niveau de l'interaction et médicaments concernés. */
  niveau?: NiveauInteraction;
  libelle_niveau?: string;
  paire?: string;
}

export interface ReponseChat {
  question: string;
  reponse: string;
  sources: SourceCitee[];
  abstention: string | null;
  type_question: string | null;
  molecules: string[];
  duree_ms: number;
}

async function lire<T>(chemin: string): Promise<T> {
  const r = await fetch(chemin);
  if (!r.ok) {
    const corps = await r.json().catch(() => null);
    throw new Error(corps?.detail ?? `Erreur ${r.status}`);
  }
  return r.json() as Promise<T>;
}

export const api = {
  medicaments: () => lire<Medicament[]>("/api/drugs"),
  effets: (drug: string) => lire<ResultatEffets>(`/api/side-effects?drug=${encodeURIComponent(drug)}`),
  interaction: (a: string, b: string) =>
    lire<ResultatInteraction>(`/api/interactions?drug_a=${encodeURIComponent(a)}&drug_b=${encodeURIComponent(b)}`),
  benchmarks: () => lire<ResumeBenchmark[]>("/api/benchmarks"),
  benchmark: (nom: string) => lire<DetailBenchmark>(`/api/benchmarks/${encodeURIComponent(nom)}`),
};

/** POST /api/chat/stream : lit le flux SSE et appelle `surEtape` à chaque nœud du graphe. */
export async function chatEnFlux(question: string, surEtape: (libelle: string) => void): Promise<ReponseChat> {
  const r = await fetch("/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
  if (!r.ok || !r.body) throw new Error(`Erreur ${r.status}`);
  const lecteur = r.body.getReader();
  const decodeur = new TextDecoder();
  let tampon = "";
  for (;;) {
    const { done, value } = await lecteur.read();
    if (done) break;
    tampon += decodeur.decode(value, { stream: true });
    let fin: number;
    while ((fin = tampon.indexOf("\n\n")) >= 0) {
      const bloc = tampon.slice(0, fin);
      tampon = tampon.slice(fin + 2);
      const evenement = /^event: (.+)$/m.exec(bloc)?.[1];
      const donnees = JSON.parse(/^data: (.+)$/m.exec(bloc)?.[1] ?? "null");
      if (evenement === "etape") surEtape(donnees.libelle);
      if (evenement === "reponse") return donnees as ReponseChat;
      if (evenement === "erreur") throw new Error(donnees.detail);
    }
  }
  throw new Error("Flux interrompu avant la réponse.");
}
