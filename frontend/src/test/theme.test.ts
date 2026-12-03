import { afterEach, describe, expect, it, vi } from "vitest";

import { applyTheme, followSystemTheme } from "../hooks/useTheme";

describe("theme (UI-03)", () => {
  const original = window.matchMedia;
  afterEach(() => {
    window.matchMedia = original;
    localStorage.clear();
  });

  function fakeSystem(dark: boolean) {
    const listeners: (() => void)[] = [];
    const mq = {
      get matches() {
        return dark;
      },
      addEventListener: (_: string, cb: () => void) => listeners.push(cb),
    };
    window.matchMedia = vi.fn(() => mq) as unknown as typeof window.matchMedia;
    return {
      set(next: boolean) {
        dark = next;
        listeners.forEach((cb) => cb());
      },
    };
  }

  it("follows the OS theme while the choice is 'system', without the menu mounted", () => {
    const os = fakeSystem(false);
    applyTheme();
    followSystemTheme();
    expect(document.documentElement.dataset.theme).toBe("light");
    os.set(true);
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("keeps an explicit choice when the OS theme changes", () => {
    localStorage.setItem("pct-theme", "light");
    const os = fakeSystem(false);
    applyTheme();
    followSystemTheme();
    os.set(true);
    expect(document.documentElement.dataset.theme).toBe("light");
  });
});
