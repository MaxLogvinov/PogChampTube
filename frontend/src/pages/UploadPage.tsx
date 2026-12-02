import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type DragEvent, type FormEvent, useEffect, useRef, useState } from "react";
import { Link, Navigate } from "react-router";

import { ApiError } from "../api/client";
import {
  completeUpload,
  createVideo,
  deleteVideo,
  getVideo,
  grantAccess,
  listAccess,
  revokeAccess,
  updateVideo,
  uploadToStorage,
  UploadError,
  videoKeys,
  type Video,
  type Visibility,
} from "../api/videos";
import { UploadIcon } from "../components/ui/icons";
import { useMe } from "../hooks/useAuth";
import { formatBytes } from "../lib/format";
import styles from "./UploadPage.module.css";

const MAX_BYTES = 2 * 1024 ** 3;
const VISIBILITY: { value: Visibility; label: string; hint: string }[] = [
  { value: "public", label: "Открытый доступ", hint: "Видео видят все" },
  { value: "unlisted", label: "Доступ по ссылке", hint: "Только у кого есть ссылка" },
  { value: "private", label: "Ограниченный доступ", hint: "Только вы и те, кого вы добавите" },
];

type Phase = "pick" | "uploading" | "processing" | "error";

const titleFromFile = (name: string) =>
  name.replace(/\.[^.]+$/, "").slice(0, 100) || "Без названия";

export function UploadPage() {
  const { data: me, isPending } = useMe();
  const qc = useQueryClient();
  const [phase, setPhase] = useState<Phase>("pick");
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [videoId, setVideoId] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [visibility, setVisibility] = useState<Visibility>("public");
  const [dragging, setDragging] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  // Status polling until processing ends (UI-05).
  const status = useQuery({
    queryKey: videoKeys.one(videoId ?? ""),
    queryFn: () => getVideo(videoId!),
    enabled: videoId !== null && phase === "processing",
    refetchInterval: (q) => {
      const s = q.state.data?.status;
      return s === "ready" || s === "failed" ? false : 2000;
    },
  });
  const video = status.data;

  // Leaving the page mid-upload loses it: warn like YouTube does.
  useEffect(() => {
    if (phase !== "uploading") return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [phase]);

  const save = useMutation({
    mutationFn: () => updateVideo(videoId!, { title, description, visibility }),
    onSuccess: (v) => qc.setQueryData(videoKeys.one(v.id), v),
  });

  // Latest form values for the async upload flow (its closure would see stale state).
  const formRef = useRef({ title, description, visibility });
  useEffect(() => {
    formRef.current = { title, description, visibility };
  }, [title, description, visibility]);

  if (isPending) return null;
  if (!me) return <Navigate to="/login?next=%2Fupload" replace />;

  const start = async (picked: File) => {
    if (picked.size > MAX_BYTES) {
      setError(`Файл больше 2 ГБ (${formatBytes(picked.size)})`);
      return;
    }
    setFile(picked);
    setError(null);
    const initialTitle = title || titleFromFile(picked.name);
    setTitle(initialTitle);
    setPhase("uploading");
    abortRef.current = new AbortController();
    const sent = { title: initialTitle, description, visibility };
    let createdId: string | null = null;
    try {
      const { video: created, upload } = await createVideo(sent);
      createdId = created.id;
      setVideoId(created.id);
      await uploadToStorage(upload, picked, setProgress, abortRef.current.signal);
      let current = await completeUpload(created.id);
      // Edits made while the file was uploading are kept, not lost (UPL-02).
      const latest = formRef.current;
      if (
        latest.title.trim() &&
        (latest.title !== sent.title ||
          latest.description !== sent.description ||
          latest.visibility !== sent.visibility)
      ) {
        current = await updateVideo(created.id, latest);
      }
      qc.setQueryData(videoKeys.one(created.id), current);
      setPhase("processing");
    } catch (e) {
      setPhase("error");
      // An unfinished draft would count against the pending-upload limit: drop it.
      if (createdId) void deleteVideo(createdId).catch(() => undefined);
      setVideoId(null);
      if (e instanceof UploadError) setError(e.message);
      else if (e instanceof ApiError && e.code === "too_many_uploads")
        setError("Слишком много незавершённых загрузок. Подождите или удалите их.");
      else if (e instanceof ApiError && e.code === "too_many_in_flight")
        setError("Уже обрабатываются три ваших видео. Дождитесь их готовности.");
      else setError("Не удалось загрузить видео. Попробуйте ещё раз.");
    }
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const picked = e.dataTransfer.files[0];
    if (picked) void start(picked);
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (videoId) save.mutate();
  };

  const reset = () => {
    setPhase("pick");
    setFile(null);
    setProgress(0);
    setVideoId(null);
    setTitle("");
    setDescription("");
    setError(null);
  };

  if (phase === "pick") {
    return (
      <div className={styles.page}>
        <h1 className={styles.heading}>Загрузка видео</h1>
        <div
          className={`${styles.drop} ${dragging ? styles.dragging : ""}`}
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
        >
          <div className={styles.dropIcon}>
            <UploadIcon width={64} height={64} />
          </div>
          <p className={styles.dropTitle}>Перетащите файл сюда</p>
          <p className={styles.dropHint}>
            Видео до 2 ГБ и до 60 минут. Пока файл загружается, можно заполнить описание.
          </p>
          <button
            type="button"
            className={styles.primary}
            onClick={() => inputRef.current?.click()}
          >
            Выбрать файл
          </button>
          <input
            ref={inputRef}
            type="file"
            accept="video/*"
            className="visually-hidden"
            aria-label="Выбрать видеофайл"
            onChange={(e) => {
              const picked = e.target.files?.[0];
              if (picked) void start(picked);
            }}
          />
          {error && (
            <p className={styles.error} role="alert">
              {error}
            </p>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className={styles.page}>
      <h1 className={styles.heading}>{title || "Загрузка видео"}</h1>
      <div className={styles.layout}>
        <form className={styles.form} onSubmit={submit}>
          <label className={styles.field}>
            <span className={styles.label}>Название (обязательно)</span>
            <input
              className={styles.input}
              value={title}
              maxLength={100}
              required
              onChange={(e) => {
                setTitle(e.target.value);
                save.reset();
              }}
            />
            <span className={styles.counter}>{title.length}/100</span>
          </label>
          <label className={styles.field}>
            <span className={styles.label}>Описание</span>
            <textarea
              className={styles.textarea}
              value={description}
              maxLength={5000}
              rows={6}
              placeholder="Расскажите, о чём ваше видео"
              onChange={(e) => {
                setDescription(e.target.value);
                save.reset();
              }}
            />
            <span className={styles.counter}>{description.length}/5000</span>
          </label>
          <fieldset className={styles.fieldset}>
            <legend className={styles.label}>Доступ</legend>
            {VISIBILITY.map((v) => (
              <label key={v.value} className={styles.radio}>
                <input
                  type="radio"
                  name="visibility"
                  value={v.value}
                  checked={visibility === v.value}
                  onChange={() => {
                    setVisibility(v.value);
                    save.reset();
                  }}
                />
                <span>
                  <span className={styles.radioLabel}>{v.label}</span>
                  <span className={styles.radioHint}>{v.hint}</span>
                </span>
              </label>
            ))}
          </fieldset>
          {visibility === "private" && videoId && video?.visibility === "private" && (
            <AccessPanel videoId={videoId} />
          )}
          <div className={styles.actions}>
            {save.isSuccess && !save.isPending && <span className={styles.saved}>Сохранено</span>}
            {save.isError && <span className={styles.error}>Не удалось сохранить</span>}
            <button
              type="submit"
              className={styles.primary}
              disabled={!videoId || save.isPending || !title.trim()}
            >
              Сохранить
            </button>
          </div>
        </form>

        <aside className={styles.statusCard}>
          <div className={styles.preview}>
            {video?.thumbnail_url ? (
              <img src={video.thumbnail_url} alt="" className={styles.thumb} />
            ) : (
              <span className={styles.previewText}>{file?.name}</span>
            )}
          </div>
          <StatusLine phase={phase} progress={progress} video={video} error={error} />
          {video?.status === "ready" && (
            <Link className={styles.watchLink} to={`/watch?v=${video.id}`}>
              Смотреть видео
            </Link>
          )}
          {(phase === "error" || video?.status === "failed" || video?.status === "ready") && (
            <button type="button" className={styles.secondary} onClick={reset}>
              Загрузить другое видео
            </button>
          )}
          {phase === "uploading" && (
            <button
              type="button"
              className={styles.secondary}
              onClick={() => abortRef.current?.abort()}
            >
              Отменить загрузку
            </button>
          )}
        </aside>
      </div>
    </div>
  );
}

function StatusLine({
  phase,
  progress,
  video,
  error,
}: {
  phase: Phase;
  progress: number;
  video: Video | undefined;
  error: string | null;
}) {
  if (phase === "error") return <p className={styles.statusError}>{error}</p>;
  if (phase === "uploading") {
    const pct = Math.floor(progress * 100);
    return (
      <div>
        <p className={styles.status}>Загрузка… {pct}%</p>
        <div
          className={styles.bar}
          role="progressbar"
          aria-valuenow={pct}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Прогресс загрузки"
        >
          <div className={styles.barFill} style={{ width: `${pct}%` }} />
        </div>
      </div>
    );
  }
  switch (video?.status) {
    case "ready":
      return <p className={styles.statusOk}>Видео обработано и готово к просмотру</p>;
    case "failed":
      return <p className={styles.statusError}>{video.failure_reason ?? "Ошибка обработки"}</p>;
    case "processing":
      return <p className={styles.status}>Обработка… Это может занять несколько минут.</p>;
    default:
      return <p className={styles.status}>Загружено. Ожидание обработки…</p>;
  }
}

function AccessPanel({ videoId }: { videoId: string }) {
  const qc = useQueryClient();
  const key = videoKeys.access(videoId);
  const list = useQuery({ queryKey: key, queryFn: () => listAccess(videoId) });
  const [handle, setHandle] = useState("");
  const grant = useMutation({
    mutationFn: (h: string) => grantAccess(videoId, h),
    onSuccess: () => {
      setHandle("");
      void qc.invalidateQueries({ queryKey: key });
    },
  });
  const revoke = useMutation({
    mutationFn: (h: string) => revokeAccess(videoId, h),
    onSuccess: () => void qc.invalidateQueries({ queryKey: key }),
  });

  const grantError =
    grant.error instanceof ApiError
      ? grant.error.code === "channel_not_found"
        ? "Канал не найден"
        : grant.error.code === "cannot_share_with_self"
          ? "У вас уже есть доступ"
          : "Не удалось добавить"
      : null;

  return (
    <div className={styles.access}>
      <span className={styles.label}>Кто может смотреть</span>
      <div className={styles.accessAdd}>
        <input
          className={styles.input}
          placeholder="@идентификатор канала"
          value={handle}
          maxLength={31}
          onChange={(e) => setHandle(e.target.value)}
        />
        <button
          type="button"
          className={styles.secondary}
          disabled={!handle.trim() || grant.isPending}
          onClick={() => grant.mutate(handle.trim().replace(/^@/, ""))}
        >
          Добавить
        </button>
      </div>
      {grantError && <span className={styles.error}>{grantError}</span>}
      <ul className={styles.accessList}>
        {list.data?.map(({ channel }) => (
          <li key={channel.id}>
            <span>
              {channel.title} <span className={styles.radioHint}>@{channel.handle}</span>
            </span>
            <button
              type="button"
              className={styles.link}
              onClick={() => revoke.mutate(channel.handle)}
            >
              Убрать
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
