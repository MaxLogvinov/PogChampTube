import { Link, useParams } from "react-router";

import { NAVIGATOR } from "../components/layout/navigator";

import styles from "./Page.module.css";

export function NotFoundPage() {
  return (
    <div className={styles.empty}>
      <h1 className={styles.emptyTitle}>Страница не найдена</h1>
      <p className={styles.emptyText}>Возможно, она удалена или ссылка неверна.</p>
      <Link to="/" className={styles.button}>
        На главную
      </Link>
    </div>
  );
}

/** Routes that already have a place in the navigation but are built in later stages. */
export function ComingSoonPage({ title }: { title: string }) {
  return (
    <div className={styles.empty}>
      <h1 className={styles.emptyTitle}>{title}</h1>
      <p className={styles.emptyText}>Этот раздел появится на одном из следующих этапов.</p>
    </div>
  );
}

/** «Навигатор» sections (Музыка, Фильмы, …): present in the menu, no content yet. */
export function EmptySectionPage() {
  const { section } = useParams();
  const item = NAVIGATOR.find((n) => n.slug === section);
  if (!item) return <NotFoundPage />;
  return (
    <div className={styles.empty}>
      <item.icon width={64} height={64} aria-hidden="true" />
      <h1 className={styles.emptyTitle}>{item.label}</h1>
      <p className={styles.emptyText}>
        В этом разделе пока нет контента. Загляните на главную — там уже есть что посмотреть.
      </p>
      <Link to="/" className={styles.button}>
        На главную
      </Link>
    </div>
  );
}
