import { NavLink, Outlet, Route, Routes } from "react-router-dom";

import { Logo } from "./components/Illustrations";
import BenchmarksPage from "./pages/BenchmarksPage";
import ChatPage from "./pages/ChatPage";
import InteractionsPage from "./pages/InteractionsPage";
import SideEffectsPage from "./pages/SideEffectsPage";

/** `suite` : fin du libellé, masquée sur téléphone. */
const PAGES: { chemin: string; libelle: string; suite?: string }[] = [
  { chemin: "/", libelle: "Chat" },
  { chemin: "/interactions", libelle: "Interactions" },
  { chemin: "/effets-indesirables", libelle: "Effets", suite: "indésirables" },
  { chemin: "/benchmarks", libelle: "Benchmarks" },
];

/** Largeur commune à l'en-tête et aux pages. */
const CADRE = "mx-auto w-full max-w-[84rem] px-5 sm:px-8 lg:px-12";

/** Cadre des pages de consultation ; le chat occupe toute la hauteur. */
function PageCentree() {
  return (
    <div className={`${CADRE} pb-24 pt-10 sm:pt-16`}>
      <Outlet />
    </div>
  );
}

export default function App() {
  return (
    <div className="flex min-h-dvh flex-col overflow-x-clip">
      <header>
        <div className={`${CADRE} flex flex-wrap items-center justify-between gap-x-8 gap-y-3 py-4 sm:py-5`}>
          <NavLink to="/" className="flex items-center gap-2.5 rounded-full pr-2 font-titre text-xl tracking-tight text-encre">
            <Logo />
            PharmaVigil
          </NavLink>
          <nav
            className="flex rounded-full border border-trait bg-white/80 p-1 max-sm:w-full max-sm:justify-between"
            aria-label="Pages"
          >
            {PAGES.map((p) => (
              <NavLink
                key={p.chemin}
                to={p.chemin}
                end={p.chemin === "/"}
                className={({ isActive }) =>
                  `shrink-0 rounded-full px-3 py-2 text-[13px] transition-colors sm:px-4 sm:text-sm ${
                    isActive ? "bg-violet text-white" : "text-encre-2 hover:bg-lavande hover:text-violet"
                  }`
                }
              >
                {p.libelle}
                {p.suite && <span className="max-sm:sr-only"> {p.suite}</span>}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <main className="relative flex min-h-0 flex-1 flex-col">
        <Routes>
          <Route path="/" element={<ChatPage />} />
          <Route element={<PageCentree />}>
            <Route path="/interactions" element={<InteractionsPage />} />
            <Route path="/effets-indesirables" element={<SideEffectsPage />} />
            <Route path="/benchmarks" element={<BenchmarksPage />} />
          </Route>
        </Routes>
      </main>
    </div>
  );
}
