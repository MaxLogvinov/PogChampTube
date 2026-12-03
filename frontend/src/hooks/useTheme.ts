import { useCallback, useEffect, useState } from "react";

export type ThemeChoice = "system" | "light" | "dark";
const STORAGE_KEY = "pct-theme";

function readChoice(): ThemeChoice {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system"; // storage may be blocked (private mode)
  }
}

function systemTheme(): "light" | "dark" {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

/** Applies the theme to <html data-theme>. Called once before the first render. */
export function applyTheme(choice: ThemeChoice = readChoice()): void {
  document.documentElement.dataset.theme = choice === "system" ? systemTheme() : choice;
}

/** Follows the OS theme while the choice is "system". Installed once at startup: the theme
 *  menu (where useTheme lives) is not always mounted. */
export function followSystemTheme(): void {
  window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener("change", () => {
    if (readChoice() === "system") applyTheme("system");
  });
}

export function useTheme() {
  const [choice, setChoice] = useState<ThemeChoice>(readChoice);

  useEffect(() => applyTheme(choice), [choice]);

  const update = useCallback((next: ThemeChoice) => {
    try {
      if (next === "system") localStorage.removeItem(STORAGE_KEY);
      else localStorage.setItem(STORAGE_KEY, next);
    } catch {
      /* ignore: the choice still applies for this tab */
    }
    setChoice(next);
  }, []);

  return { choice, setChoice: update };
}
