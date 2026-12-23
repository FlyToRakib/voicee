import { AudioLines, Code2, History as HistoryIcon, Layers, Mic2, Settings2 } from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router";
import { Toaster } from "sonner";
import { EngineBanner, EngineStatus } from "./components/Engine";
import { Player } from "./components/Player";
import { SignIn } from "./components/SignIn";
import { cn } from "./components/ui";
import { ApiPage } from "./features/ApiPage";
import { Batch } from "./features/Batch";
import { History } from "./features/History";
import { SettingsPage } from "./features/SettingsPage";
import { Studio } from "./features/Studio";
import { Voices } from "./features/Voices";
import { setUnauthorizedHandler } from "./lib/api";
import { useStore } from "./lib/store";

const PAGES = [
  { to: "/", label: "Studio", icon: AudioLines, element: <Studio /> },
  { to: "/batch", label: "Batch", icon: Layers, element: <Batch /> },
  { to: "/voices", label: "Voices", icon: Mic2, element: <Voices /> },
  { to: "/history", label: "History", icon: HistoryIcon, element: <History /> },
  { to: "/api", label: "API", icon: Code2, element: <ApiPage /> },
  { to: "/settings", label: "Settings", icon: Settings2, element: <SettingsPage /> },
];

const isDark = () => {
  const { theme } = useStore.getState();
  return theme === "dark" || (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
};
// Set before the first paint, so a dark page never flashes white.
document.documentElement.classList.toggle("dark", isDark());

function useDarkMode() {
  const theme = useStore((s) => s.theme);
  const [dark, setDark] = useState(isDark);
  useEffect(() => {
    const system = matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const on = isDark();
      document.documentElement.classList.toggle("dark", on);
      setDark(on);
    };
    apply();
    system.addEventListener("change", apply);
    return () => system.removeEventListener("change", apply);
  }, [theme]);
  return dark;
}

export function App() {
  const dark = useDarkMode();
  const [locked, setLocked] = useState(false);
  useEffect(() => setUnauthorizedHandler(() => setLocked(true)), []);
  if (locked) return <SignIn onDone={() => setLocked(false)} />;
  return (
    <div className="flex h-full flex-col">
      <div className="flex min-h-0 flex-1 flex-col-reverse md:flex-row">
        <nav
          aria-label="Main"
          className="border-line bg-panel flex shrink-0 border-t md:w-52 md:flex-col md:border-t-0 md:border-r md:p-3"
        >
          <div className="hidden items-center gap-2.5 px-2 pt-1 pb-5 md:flex">
            <img src="/icon.svg" alt="" className="size-7" />
            <span className="text-lg font-semibold tracking-tight">Voicee</span>
          </div>
          {PAGES.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                cn(
                  "text-soft hover:text-ink flex min-w-0 flex-1 flex-col items-center gap-0.5 py-2 text-xs md:mb-0.5 md:flex-none md:flex-row md:gap-3 md:rounded-lg md:px-3 md:text-[15px]",
                  isActive && "text-accent md:bg-accent-tint md:text-ink font-medium",
                )
              }
            >
              <Icon className="size-5 md:size-[18px]" aria-hidden />
              {label}
            </NavLink>
          ))}
          <div className="mt-auto hidden md:block">
            <EngineStatus />
          </div>
        </nav>
        <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-y-auto">
          <EngineBanner />
          <Routes>
            {PAGES.map((page) => (
              <Route key={page.to} path={page.to} element={page.element} />
            ))}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
      <Player />
      <Toaster theme={dark ? "dark" : "light"} position="top-center" richColors closeButton />
    </div>
  );
}
