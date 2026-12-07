import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

export type ThemeChoice = "light" | "dark" | "system";

const media = () => window.matchMedia("(prefers-color-scheme: dark)");

function apply(choice: ThemeChoice) {
  const dark = choice === "dark" || (choice === "system" && media().matches);
  document.documentElement.classList.toggle("dark", dark);
  window.dispatchEvent(new Event("themechange"));
}

export function useTheme() {
  const [choice, setChoice] = useState<ThemeChoice>(
    () => (localStorage.getItem("theme") as ThemeChoice | null) ?? "system",
  );
  useEffect(() => {
    apply(choice);
    if (choice !== "system") return;
    const mq = media();
    const listener = () => apply("system");
    mq.addEventListener("change", listener);
    return () => mq.removeEventListener("change", listener);
  }, [choice]);
  const set = useCallback((next: ThemeChoice) => {
    localStorage.setItem("theme", next);
    setChoice(next);
  }, []);
  return { choice, setChoice: set };
}

/** True while the dark theme is active (re-renders on theme switches). */
export function useIsDark() {
  return useSyncExternalStore(
    (cb) => {
      window.addEventListener("themechange", cb);
      return () => window.removeEventListener("themechange", cb);
    },
    () => document.documentElement.classList.contains("dark"),
  );
}
