import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";

import { isStaff } from "../../api/moderation";
import { useLogout, useMe } from "../../hooks/useAuth";
import { type ThemeChoice, useTheme } from "../../hooks/useTheme";
import { Avatar } from "../ui/Avatar";
import {
  BackIcon,
  CheckIcon,
  CreateIcon,
  LogoutIcon,
  MenuIcon,
  SearchIcon,
  ShieldIcon,
  ThemeIcon,
  UserIcon,
} from "../ui/icons";
import { Logo } from "../ui/Logo";
import styles from "./Header.module.css";

interface Props {
  onToggleSidebar: () => void;
}

export function Header({ onToggleSidebar }: Props) {
  const { data: me, isPending } = useMe();
  const location = useLocation();
  const next = encodeURIComponent(location.pathname + location.search);

  return (
    <header className={styles.header}>
      <div className={styles.start}>
        <button
          type="button"
          className={styles.iconButton}
          onClick={onToggleSidebar}
          aria-label="Меню"
        >
          <MenuIcon />
        </button>
        <Link to="/" aria-label="PogChampTube — главная">
          <Logo />
        </Link>
      </div>

      <SearchBox />

      <div className={styles.end}>
        {isPending ? null : me ? (
          <>
            <Link to="/upload" className={styles.createButton}>
              <CreateIcon />
              <span>Создать</span>
            </Link>
            <AccountMenu />
          </>
        ) : (
          <>
            <ThemeMenu />
            <Link to={`/login?next=${next}`} className={styles.signIn}>
              <UserIcon />
              <span>Войти</span>
            </Link>
          </>
        )}
      </div>
    </header>
  );
}

function SearchBox() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [query, setQuery] = useState(params.get("q") ?? "");
  // Narrow screens: the search collapses to an icon and expands over the whole header.
  const [expanded, setExpanded] = useState(false);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const q = query.trim();
    if (q) {
      setExpanded(false);
      navigate(`/results?q=${encodeURIComponent(q)}`);
    }
  };

  return (
    <form
      className={`${styles.search} ${expanded ? styles.searchExpanded : ""}`}
      role="search"
      onSubmit={submit}
    >
      <button
        type="button"
        className={`${styles.iconButton} ${styles.searchOpen}`}
        aria-label={expanded ? "Закрыть поиск" : "Открыть поиск"}
        onClick={() => setExpanded(!expanded)}
      >
        {expanded ? <BackIcon /> : <SearchIcon />}
      </button>
      <input
        className={styles.searchInput}
        type="search"
        name="q"
        placeholder="Введите запрос"
        aria-label="Поиск"
        maxLength={100}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      <button type="submit" className={styles.searchButton} aria-label="Найти">
        <SearchIcon />
      </button>
    </form>
  );
}

/** Closes a popup on outside click and Escape. */
function usePopup() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  return { open, setOpen, ref };
}

const THEMES: { value: ThemeChoice; label: string }[] = [
  { value: "system", label: "Как на устройстве" },
  { value: "dark", label: "Тёмная" },
  { value: "light", label: "Светлая" },
];

function ThemeOptions() {
  const { choice, setChoice } = useTheme();
  return (
    <div role="group" aria-label="Тема">
      {THEMES.map((t) => (
        <button
          key={t.value}
          type="button"
          role="menuitemradio"
          aria-checked={choice === t.value}
          className={styles.menuItem}
          onClick={() => setChoice(t.value)}
        >
          <span className={styles.menuCheck}>{choice === t.value && <CheckIcon />}</span>
          {t.label}
        </button>
      ))}
    </div>
  );
}

function ThemeMenu() {
  const { open, setOpen, ref } = usePopup();
  return (
    <div className={styles.popupAnchor} ref={ref}>
      <button
        type="button"
        className={styles.iconButton}
        aria-label="Тема оформления"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <ThemeIcon />
      </button>
      {open && (
        <div className={styles.menu} role="menu">
          <div className={styles.menuTitle}>Тема</div>
          <ThemeOptions />
        </div>
      )}
    </div>
  );
}

function AccountMenu() {
  const { data: me } = useMe();
  const logout = useLogout();
  const navigate = useNavigate();
  const { open, setOpen, ref } = usePopup();
  if (!me) return null;

  return (
    <div className={styles.popupAnchor} ref={ref}>
      <button
        type="button"
        className={styles.avatarButton}
        aria-label="Аккаунт"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <Avatar title={me.channel.title} seed={me.channel.id} src={me.channel.avatar_url} />
      </button>
      {open && (
        <div className={styles.menu} role="menu">
          <div className={styles.account}>
            <Avatar
              title={me.channel.title}
              seed={me.channel.id}
              src={me.channel.avatar_url}
              size={40}
            />
            <div>
              <div className={styles.accountTitle}>{me.channel.title}</div>
              <div className={styles.accountHandle}>@{me.channel.handle}</div>
              <Link
                to={`/@${me.channel.handle}`}
                className={styles.accountLink}
                onClick={() => setOpen(false)}
              >
                Перейти на канал
              </Link>
            </div>
          </div>
          {isStaff(me) && (
            <>
              <hr className={styles.menuDivider} />
              <Link
                to="/moderation"
                role="menuitem"
                className={styles.menuItem}
                onClick={() => setOpen(false)}
              >
                <span className={styles.menuCheck}>
                  <ShieldIcon />
                </span>
                Модерация
              </Link>
            </>
          )}
          <hr className={styles.menuDivider} />
          <div className={styles.menuTitle}>Тема</div>
          <ThemeOptions />
          <hr className={styles.menuDivider} />
          <button
            type="button"
            role="menuitem"
            className={styles.menuItem}
            disabled={logout.isPending}
            onClick={() =>
              logout.mutate(undefined, {
                onSuccess: () => {
                  setOpen(false);
                  navigate("/");
                },
              })
            }
          >
            <span className={styles.menuCheck}>
              <LogoutIcon />
            </span>
            Выйти
          </button>
          {logout.isError && (
            <div className={styles.menuError} role="alert">
              Не удалось выйти. Попробуйте ещё раз.
            </div>
          )}
        </div>
      )}
    </div>
  );
}
