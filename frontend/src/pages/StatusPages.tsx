import { Link } from "react-router";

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
