import { type FormEvent, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";

import { ApiError } from "../api/client";
import { useLogin, useMe } from "../hooks/useAuth";
import styles from "./AuthPage.module.css";
import { safeNext } from "./safeNext";

const MESSAGES: Record<string, string> = {
  invalid_credentials: "Неверный адрес электронной почты или пароль.",
  account_banned: "Этот аккаунт заблокирован.",
  network_error: "Нет соединения с сервером. Попробуйте ещё раз.",
};

export function LoginPage() {
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const navigate = useNavigate();
  const { data: me } = useMe();
  const login = useLogin();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  if (me) return <Navigate to={next} replace />;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    login.mutate({ email, password }, { onSuccess: () => navigate(next, { replace: true }) });
  };

  const error =
    login.error instanceof ApiError
      ? (MESSAGES[login.error.code] ??
        (login.error.status === 429 ? "Слишком много попыток. Подождите немного." : null) ??
        "Не удалось войти. Попробуйте ещё раз.")
      : null;

  return (
    <div className={styles.page}>
      <div className={styles.card}>
        <h1 className={styles.title}>Вход</h1>
        <p className={styles.subtitle}>Перейдите на PogChampTube</p>
        <form className={styles.form} onSubmit={submit} noValidate>
          {error && (
            <div className={styles.formError} role="alert">
              {error}
            </div>
          )}
          <label className={styles.field}>
            <span className={styles.label}>Электронная почта</span>
            <input
              className={styles.input}
              type="email"
              autoComplete="email"
              required
              maxLength={254}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label className={styles.field}>
            <span className={styles.label}>Пароль</span>
            <input
              className={styles.input}
              type="password"
              autoComplete="current-password"
              required
              maxLength={128}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          <div className={styles.actions}>
            <Link to={`/register?next=${encodeURIComponent(next)}`} className={styles.link}>
              Создать аккаунт
            </Link>
            <button
              type="submit"
              className={styles.primary}
              disabled={login.isPending || !email || !password}
            >
              {login.isPending ? "Вход…" : "Войти"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
