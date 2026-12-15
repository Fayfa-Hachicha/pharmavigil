import { NavLink, Route, Routes } from "react-router-dom";

import BenchmarksPage from "./pages/BenchmarksPage";
import ChatPage from "./pages/ChatPage";
import InteractionsPage from "./pages/InteractionsPage";
import SideEffectsPage from "./pages/SideEffectsPage";

const PAGES = [
  { chemin: "/", libelle: "Chat" },
  { chemin: "/interactions", libelle: "Interactions" },
  { chemin: "/effets-indesirables", libelle: "Effets indésirables" },
  { chemin: "/benchmarks", libelle: "Benchmarks" },
];

export default function App() {
  return (
    <div className="min-h-screen">
      <header className="border-b border-trait bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-8 gap-y-2 px-4 py-3">
          <span className="text-lg font-semibold text-marque">PharmaVigil</span>
          <nav className="flex flex-wrap gap-1" aria-label="Pages">
            {PAGES.map((p) => (
              <NavLink
                key={p.chemin}
                to={p.chemin}
                end={p.chemin === "/"}
                className={({ isActive }) =>
                  `rounded-md px-3 py-1.5 text-sm ${isActive ? "bg-marque text-white" : "text-encre-2 hover:bg-plan"}`
                }
              >
                {p.libelle}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      {/* Avertissement exigé par le plan (section 4) : visible sur toutes les pages */}
      <p role="note" className="border-b border-trait bg-amber-50 px-4 py-2 text-center text-sm text-amber-900">
        Outil d'information fondé sur les notices officielles (ANSM, EMA). Ce n'est pas un dispositif médical : il ne
        remplace pas l'avis d'un médecin ou d'un pharmacien.
      </p>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Routes>
          <Route path="/" element={<ChatPage />} />
          <Route path="/interactions" element={<InteractionsPage />} />
          <Route path="/effets-indesirables" element={<SideEffectsPage />} />
          <Route path="/benchmarks" element={<BenchmarksPage />} />
        </Routes>
      </main>
    </div>
  );
}
