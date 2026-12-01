import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router";

import { Header } from "./Header";
import styles from "./Layout.module.css";
import { Sidebar } from "./Sidebar";

const WIDE = "(min-width: 1312px)";
const MEDIUM = "(min-width: 792px)";

function useMedia(query: string): boolean {
  const [matches, setMatches] = useState(() => window.matchMedia?.(query).matches ?? true);
  useEffect(() => {
    const mq = window.matchMedia?.(query);
    if (!mq) return;
    const onChange = () => setMatches(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, [query]);
  return matches;
}

/**
 * YouTube-style responsive shell:
 * - wide: full sidebar, burger collapses it to the mini rail;
 * - medium: mini rail, burger opens the full sidebar as an overlay drawer;
 * - narrow: no rail, burger opens the drawer.
 */
export function Layout() {
  const wide = useMedia(WIDE);
  const medium = useMedia(MEDIUM);
  const [collapsed, setCollapsed] = useState(false);
  // The drawer belongs to the page it was opened on: navigating away closes it.
  const [drawerPath, setDrawerPath] = useState<string | null>(null);
  const { pathname } = useLocation();
  const drawerOpen = !wide && drawerPath === pathname;
  const setDrawerOpen = (open: boolean) => setDrawerPath(open ? pathname : null);

  const toggle = () => (wide ? setCollapsed((c) => !c) : setDrawerOpen(!drawerOpen));
  const docked = wide ? (collapsed ? "mini" : "full") : medium ? "mini" : "hidden";

  return (
    <div className={styles.app}>
      <Header onToggleSidebar={toggle} />
      <Sidebar mode={docked} />
      {drawerOpen && (
        <>
          <div className={styles.scrim} onClick={() => setDrawerOpen(false)} aria-hidden="true" />
          <div className={styles.drawer}>
            <Sidebar mode="full" onNavigate={() => setDrawerOpen(false)} />
          </div>
        </>
      )}
      <main className={`${styles.main} ${styles[docked]}`}>
        <Outlet />
      </main>
    </div>
  );
}
