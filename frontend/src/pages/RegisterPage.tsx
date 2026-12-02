import { type ChangeEvent, type FormEvent, type InputHTMLAttributes, useId, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";

import { ApiError } from "../api/client";
import { useMe, useRegister } from "../hooks/useAuth";
import styles from "./AuthPage.module.css";
import { safeNext } from "./safeNext";

type Field = "email" | "password" | "handle" | "channel_title";

const HANDLE_RE = /^[a-z0-9_]{3,30}$/;

/** Client-side checks mirror the backend rules (AUTH-02, AUTH-03); the server stays the authority. */
function validate(v: Record<Field, string>): Partial<Record<Field, string>> {
  const errors: Partial<Record<Field, string>> = {};
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v.email.trim()))
    errors.email = "Введите адрес электронной почты.";
  if (v.password.length < 8) errors.password = "Минимум 8 символов.";
  else if (v.password.length > 128) errors.password = "Максимум 128 символов.";
  if (!HANDLE_RE.test(v.handle.trim().toLowerCase()))
    errors.handle = "3–30 символов: латинские буквы, цифры и _.";
  if (!v.channel_title.trim()) errors.channel_title = "Введите название канала.";
  return errors;
}

export function RegisterPage() {
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const navigate = useNavigate();
  const { data: me } = useMe();
  const register = useRegister();
  const [values, setValues] = useState<Record<Field, string>>({
    email: "",
    password: "",
    handle: "",
    channel_title: "",
  });
  const [touched, setTouched] = useState(false);
  const formId = useId();

  if (me) return <Navigate to={next} replace />;

  const clientErrors = touched ? validate(values) : {};
  const serverError = register.error instanceof ApiError ? register.error : null;
  const fieldErrors: Partial<Record<Field, string>> = { ...clientErrors };
  if (serverError?.code === "handle_taken") fieldErrors.handle = "Этот идентификатор уже занят.";

  const formError =
    serverError && serverError.code !== "handle_taken"
      ? serverError.code === "registration_failed"
        ? "Не удалось зарегистрироваться. Если у вас уже есть аккаунт, войдите."
        : serverError.status === 429
          ? "Слишком много попыток. Подождите немного."
          : "Не удалось зарегистрироваться. Проверьте данные и попробуйте ещё раз."
      : null;

  const set = (field: Field) => (e: ChangeEvent<HTMLInputElement>) =>
    setValues((v) => ({ ...v, [field]: e.target.value }));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setTouched(true);
    if (Object.keys(validate(values)).length) return;
    register.mutate(
      { ...values, handle: values.handle.trim().toLowerCase() },
      { onSuccess: () => navigate(next, { replace: true }) },
    );
  };

  const input = (
    field: Field,
    label: string,
    props: InputHTMLAttributes<HTMLInputElement>,
    hint?: string,
  ) => (
    <div className={styles.field}>
      <label className={styles.label} htmlFor={`${formId}-${field}`}>
        {label}
      </label>
      <input
        id={`${formId}-${field}`}
        className={styles.input}
        value={values[field]}
        onChange={set(field)}
        aria-invalid={Boolean(fieldErrors[field])}
        aria-describedby={fieldErrors[field] || hint ? `${formId}-${field}-note` : undefined}
        {...props}
      />
      {fieldErrors[field] ? (
        <span id={`${formId}-${field}-note`} className={styles.fieldError}>
          {fieldErrors[field]}
        </span>
      ) : (
        hint && (
          <span id={`${formId}-${field}-note`} className={styles.hint}>
            {hint}
          </span>
        )
      )}
    </div>
  );

  return (
    <div className={styles.page}>
      <div className={styles.card}>
        <h1 className={styles.title}>Создание аккаунта</h1>
        <p className={styles.subtitle}>Вместе с аккаунтом создаётся ваш канал</p>
        <form className={styles.form} onSubmit={submit} noValidate>
          {formError && (
            <div className={styles.formError} role="alert">
              {formError}
            </div>
          )}
          {input("email", "Электронная почта", {
            type: "email",
            autoComplete: "email",
            maxLength: 254,
          })}
          {input(
            "password",
            "Пароль",
            { type: "password", autoComplete: "new-password", maxLength: 128 },
            "Не меньше 8 символов. Лучше — фраза из нескольких слов.",
          )}
          {input(
            "handle",
            "Идентификатор канала",
            { autoComplete: "username", maxLength: 30, spellCheck: false },
            "Адрес канала: /@идентификатор. Изменить его потом нельзя.",
          )}
          {input("channel_title", "Название канала", { maxLength: 50 })}
          <div className={styles.actions}>
            <Link to={`/login?next=${encodeURIComponent(next)}`} className={styles.link}>
              Уже есть аккаунт? Войти
            </Link>
            <button type="submit" className={styles.primary} disabled={register.isPending}>
              {register.isPending ? "Создание…" : "Создать"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
