import styles from "./Page.module.css";

/** Home feed. Videos arrive in stage 5; until then an empty state like YouTube's. */
export function HomePage() {
  return (
    <div className={styles.empty}>
      <h1 className={styles.emptyTitle}>Здесь пока нет видео</h1>
      <p className={styles.emptyText}>
        Загрузка и просмотр видео появятся на следующих этапах. Уже можно создать аккаунт и войти.
      </p>
    </div>
  );
}
