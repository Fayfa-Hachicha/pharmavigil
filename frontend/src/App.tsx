import { NavLink, Outlet, Route, Routes } from "react-router-dom";

import { Logo } from "./components/Illustrations";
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

/** Cadre centré des pages de consultation ; le chat occupe toute la largeur. */
function PageCentree() {
  return (
    <div className="mx-auto w-full max-w-6xl px-4 pb-16 pt-10 sm:px-6">
      <Outlet />
    </div>
  );
}

export default function App() {
  return (
    <div className="flex min-h-dvh flex-col">
      <header>
        <div className="flex flex-wrap items-center justify-between gap-x-8 gap-y-1 px-4 py-3 sm:px-6 lg:px-10">
          <span className="flex items-center gap-2.5 font-titre text-lg font-normal tracking-tight text-encre">
            <Logo />
            PharmaVigil
          </span>
          <nav className="flex max-w-full overflow-x-auto max-sm:w-full max-sm:justify-between max-sm:gap-2 sm:gap-1" aria-label="Pages">
            {PAGES.map((p) => (
              <NavLink
                key={p.chemin}
                to={p.chemin}
                end={p.chemin === "/"}
                className={({ isActive }) =>
                  `shrink-0 rounded-full py-1.5 text-sm sm:px-3 -outline-offset-2 transition-colors sm:px-4 ${
                    isActive ? "text-[#a8144f]" : "text-encre-2 hover:bg-plan hover:text-encre"
                  }`
                }
              >
                {p.libelle}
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
