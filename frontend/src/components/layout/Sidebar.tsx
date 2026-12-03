import { useQuery } from "@tanstack/react-query";
import type { ComponentType, SVGProps } from "react";
import { NavLink } from "react-router";

import { getMySubscriptions } from "../../api/social";
import { Avatar } from "../ui/Avatar";

import { useMe } from "../../hooks/useAuth";
import {
  HistoryIcon,
  HomeIcon,
  MyVideosIcon,
  PlaylistIcon,
  ShortsIcon,
  SubscriptionsIcon,
} from "../ui/icons";
import { NAVIGATOR } from "./navigator";
import styles from "./Sidebar.module.css";

interface Item {
  to: string;
  label: string;
  icon: ComponentType<SVGProps<SVGSVGElement>>;
  auth?: boolean;
}

const MAIN: Item[] = [
  { to: "/", label: "Главная", icon: HomeIcon },
  { to: "/shorts", label: "Shorts", icon: ShortsIcon },
  { to: "/feed/subscriptions", label: "Подписки", icon: SubscriptionsIcon, auth: true },
];

const YOU: Item[] = [
  { to: "/studio", label: "Мои видео", icon: MyVideosIcon, auth: true },
  { to: "PLAYLISTS", label: "Плейлисты", icon: PlaylistIcon, auth: true },
  { to: "/feed/history", label: "История", icon: HistoryIcon, auth: true },
];

interface Props {
  mode: "full" | "mini" | "hidden";
  onNavigate?: () => void;
}

export function Sidebar({ mode, onNavigate }: Props) {
  const { data: me } = useMe();
  const subs = useQuery({
    queryKey: ["subscriptions"],
    queryFn: getMySubscriptions,
    enabled: Boolean(me) && mode === "full",
  });
  if (mode === "hidden") return null;

  const link = (item: Item) => (
    <NavLink
      key={item.to}
      // "Плейлисты" opens the playlists tab of my own channel.
      to={item.to === "PLAYLISTS" && me ? `/@${me.channel.handle}?tab=playlists` : item.to}
      end={item.to === "/"} // "Shorts" stays highlighted on /shorts/:id
      onClick={onNavigate}
      className={({ isActive }) => `${styles.item} ${isActive ? styles.active : ""}`}
    >
      <item.icon />
      <span className={styles.label}>{item.label}</span>
    </NavLink>
  );

  if (mode === "mini") {
    return (
      <nav className={styles.mini} aria-label="Основная навигация">
        {MAIN.filter((i) => !i.auth || me).map(link)}
        {me && link(YOU[0]!)}
      </nav>
    );
  }

  return (
    <nav className={styles.full} aria-label="Основная навигация">
      <div className={styles.section}>{MAIN.filter((i) => !i.auth || me).map(link)}</div>
      {me ? (
        <div className={styles.section}>
          <div className={styles.heading}>Вы</div>
          {YOU.map(link)}
        </div>
      ) : null}
      {me && subs.data && subs.data.length > 0 ? (
        <div className={styles.section}>
          <div className={styles.heading}>Подписки</div>
          {subs.data.map((c) => (
            <NavLink
              key={c.id}
              to={`/@${c.handle}`}
              onClick={onNavigate}
              className={({ isActive }) => `${styles.item} ${isActive ? styles.active : ""}`}
            >
              <Avatar title={c.title} seed={c.id} src={c.avatar_url} size={24} />
              <span className={styles.label}>{c.title}</span>
            </NavLink>
          ))}
        </div>
      ) : null}
      <div className={styles.section}>
        <div className={styles.heading}>Навигатор</div>
        {NAVIGATOR.map((n) => link({ to: `/feed/${n.slug}`, label: n.label, icon: n.icon }))}
      </div>
      {!me && (
        <div className={`${styles.section} ${styles.hint}`}>
          Войдите, чтобы ставить отметки «Нравится», писать комментарии и подписываться.
        </div>
      )}
      <footer className={styles.footer}>© 2026 PogChampTube — тестовый проект</footer>
    </nav>
  );
}
