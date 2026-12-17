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
        <div className={`${CADRE} flex flex-wrap items-center justify-between gap-x-8 gap-y-2 py-4 sm:py-5`}>
          <span className="flex items-center gap-2.5 font-titre text-lg font-normal tracking-tight text-encre">
            <Logo />
            PharmaVigil
          </span>
          <nav className="flex max-w-full overflow-x-auto max-sm:w-full max-sm:justify-between sm:-mr-3 sm:gap-3" aria-label="Pages">
            {PAGES.map((p) => (
              <NavLink
                key={p.chemin}
                to={p.chemin}
                end={p.chemin === "/"}
                className={({ isActive }) =>
                  `relative shrink-0 px-1 pb-2.5 pt-1 text-[13px] -outline-offset-2 transition-colors sm:px-3 sm:text-sm ${
                    isActive ? "actif text-encre" : "text-encre-2 hover:text-framboise"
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
