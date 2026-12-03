import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router";

import type { Me } from "../api/auth";
import { ApiError } from "../api/client";
import {
  type AuditAction,
  type AuditEntry,
  getAudit,
  getHidden,
  getModUser,
  getQueue,
  hideVideo,
  isStaff,
  type ModUser,
  moderationKeys,
  type QueueItem,
  REPORT_REASONS,
  type ReportReason,
  rejectReports,
  restoreVideo,
  setBanned,
  setRole,
} from "../api/moderation";
import type { VideoCard } from "../api/social";
import { ActionDialog } from "../components/moderation/ActionDialog";
import styles from "../components/moderation/Moderation.module.css";
import { Avatar } from "../components/ui/Avatar";
import { CompactVideoCard, watchUrl } from "../components/video/VideoCard";
import { useMe } from "../hooks/useAuth";
import { formatDate, plural, timeAgo } from "../lib/format";
import { NotFoundPage } from "./StatusPages";

type Tab = "queue" | "hidden" | "users" | "audit";
const TABS: { id: Tab; label: string; adminOnly?: boolean }[] = [
  { id: "queue", label: "Жалобы" },
  { id: "hidden", label: "Скрытые видео" },
  { id: "users", label: "Пользователи" },
  { id: "audit", label: "Журнал действий", adminOnly: true },
];
const ROLES = { user: "Пользователь", moderator: "Модератор", admin: "Администратор" };

/** Staff workspace (MOD-02…07). Non-staff get the 404 page: the route is not advertised. */
export function ModerationPage() {
  const { data: me, isPending } = useMe();
  const [params, setParams] = useSearchParams();
  if (isPending) return <p className={styles.page}>Загрузка…</p>;
  if (!me) return <Navigate to="/login?next=%2Fmoderation" replace />;
  if (!isStaff(me)) return <NotFoundPage />;

  const tabs = TABS.filter((t) => !t.adminOnly || me.role === "admin");
  const tab = tabs.find((t) => t.id === params.get("tab"))?.id ?? "queue";
  return (
    <div className={styles.page}>
      <h1 className={styles.title}>Модерация</h1>
      <nav className={styles.tabs} aria-label="Разделы модерации">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            className={styles.tab}
            aria-current={tab === t.id ? "page" : undefined}
            onClick={() => setParams(t.id === "queue" ? {} : { tab: t.id })}
          >
            {t.label}
          </button>
        ))}
      </nav>
      {tab === "queue" && <Queue />}
      {tab === "hidden" && <Hidden />}
      {tab === "users" && <Users me={me} />}
      {tab === "audit" && <Audit />}
    </div>
  );
}

// --- reports queue ---

type VideoAction = { kind: "hide" | "reject" | "restore"; video: VideoCard };

function useVideoAction() {
  const qc = useQueryClient();
  const [pending, setPending] = useState<VideoAction | null>(null);
  const dialog = pending && (
    <ActionDialog
      title={
        pending.kind === "hide"
          ? "Скрыть видео?"
          : pending.kind === "restore"
            ? "Восстановить видео?"
            : "Отклонить жалобы?"
      }
      confirm={
        pending.kind === "hide"
          ? "Скрыть"
          : pending.kind === "restore"
            ? "Восстановить"
            : "Отклонить"
      }
      action={(reason) =>
        pending.kind === "hide"
          ? hideVideo(pending.video.id, reason)
          : pending.kind === "restore"
            ? restoreVideo(pending.video.id, reason)
            : rejectReports(pending.video.id, reason)
      }
      onDone={() => {
        setPending(null);
        // The video appears in / disappears from every list: refresh all cached queries.
        void qc.invalidateQueries();
      }}
      onClose={() => setPending(null)}
    >
      <p className={styles.muted}>«{pending.video.title}»</p>
    </ActionDialog>
  );
  return { open: setPending, dialog };
}

function Queue() {
  const queue = useQuery({ queryKey: moderationKeys.queue, queryFn: getQueue });
  const { open, dialog } = useVideoAction();
  if (queue.isPending) return <p className={styles.muted}>Загрузка…</p>;
  if (queue.isError) return <p className={styles.muted}>Не удалось загрузить очередь.</p>;
  if (!queue.data.length) return <p className={styles.muted}>Открытых жалоб нет.</p>;
  return (
    <div className={styles.list}>
      {queue.data.map((item) => (
        <QueueRow key={item.video.id} item={item} onAction={open} />
      ))}
      {dialog}
    </div>
  );
}

function QueueRow({ item, onAction }: { item: QueueItem; onAction: (a: VideoAction) => void }) {
  const hidden = item.moderation_state === "hidden";
  return (
    <article className={styles.item}>
      <CompactVideoCard video={item.video} />
      <div className={styles.reports}>
        <div>
          <span className={styles.count}>
            {item.open_reports} {plural(item.open_reports, "жалоба", "жалобы", "жалоб")}
          </span>{" "}
          <span className={styles.muted} title={formatDate(item.last_reported_at)}>
            · последняя {timeAgo(item.last_reported_at)}
          </span>
        </div>
        <div className={styles.chips}>
          {(Object.entries(item.reasons) as [ReportReason, number][]).map(([reason, n]) => (
            <span key={reason} className={styles.chip}>
              {REPORT_REASONS[reason]}: {n}
            </span>
          ))}
        </div>
        {/* Rendered as text: reporters' comments are untrusted (SEC-02). */}
        {[...new Set(item.latest_details)].map((d) => (
          <blockquote key={d} className={styles.quote}>
            {d}
          </blockquote>
        ))}
        <div className={styles.actions}>
          {hidden ? (
            <span className={styles.badge}>Уже скрыто</span>
          ) : (
            <button
              type="button"
              className={styles.danger}
              onClick={() => onAction({ kind: "hide", video: item.video })}
            >
              Скрыть видео
            </button>
          )}
          <button
            type="button"
            className={styles.action}
            onClick={() => onAction({ kind: "reject", video: item.video })}
          >
            Отклонить жалобы
          </button>
          <Link to={watchUrl(item.video.id)} className={styles.action}>
            Открыть
          </Link>
        </div>
      </div>
    </article>
  );
}

function Hidden() {
  const hidden = useQuery({ queryKey: moderationKeys.hidden, queryFn: getHidden });
  const { open, dialog } = useVideoAction();
  if (hidden.isPending) return <p className={styles.muted}>Загрузка…</p>;
  if (hidden.isError) return <p className={styles.muted}>Не удалось загрузить список.</p>;
  if (!hidden.data.length) return <p className={styles.muted}>Скрытых видео нет.</p>;
  return (
    <div className={styles.list}>
      {hidden.data.map((v) => (
        <article key={v.id} className={styles.item}>
          <CompactVideoCard video={v} />
          <div className={styles.actions}>
            <button
              type="button"
              className={styles.action}
              onClick={() => open({ kind: "restore", video: v })}
            >
              Восстановить
            </button>
          </div>
        </article>
      ))}
      {dialog}
    </div>
  );
}

// --- users: bans and roles ---

const HANDLE_RE = /^@?[a-zA-Z0-9_]{3,30}$/;

function Users({ me }: { me: Me }) {
  const [input, setInput] = useState("");
  const [handle, setHandle] = useState<string | null>(null);
  const user = useQuery({
    queryKey: moderationKeys.user(handle ?? ""),
    queryFn: () => getModUser(handle!),
    enabled: handle !== null,
    retry: false,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const value = input.trim();
    if (HANDLE_RE.test(value)) setHandle(value.replace(/^@/, "").toLowerCase());
  };
  return (
    <>
      <form className={styles.search} onSubmit={submit} role="search">
        <input
          className={styles.input}
          placeholder="@handle"
          aria-label="Хэндл канала"
          maxLength={31}
          value={input}
          onChange={(e) => setInput(e.target.value)}
        />
        <button type="submit" className={styles.action} disabled={!HANDLE_RE.test(input.trim())}>
          Найти
        </button>
      </form>
      {user.isLoading && <p className={styles.muted}>Поиск…</p>}
      {user.isError && (
        <p className={styles.muted} role="alert">
          {user.error instanceof ApiError && user.error.status === 404
            ? "Канал не найден."
            : "Не удалось загрузить пользователя."}
        </p>
      )}
      {user.data && handle && (
        <UserCard user={user.data} handle={handle} isAdmin={me.role === "admin"} />
      )}
    </>
  );
}

type UserAction = "ban" | "unban" | "promote" | "demote";

function UserCard({ user, handle, isAdmin }: { user: ModUser; handle: string; isAdmin: boolean }) {
  const qc = useQueryClient();
  const [pending, setPending] = useState<UserAction | null>(null);
  const run = (action: UserAction, reason: string) =>
    action === "ban" || action === "unban"
      ? setBanned(handle, action === "ban", reason)
      : setRole(handle, action === "promote" ? "moderator" : "user", reason);
  const labels: Record<UserAction, [string, string]> = {
    ban: ["Заблокировать пользователя? Все его сессии будут завершены.", "Заблокировать"],
    unban: ["Разблокировать пользователя?", "Разблокировать"],
    promote: ["Назначить модератором? Пользователю нужно будет войти заново.", "Назначить"],
    demote: ["Снять роль модератора? Пользователю нужно будет войти заново.", "Снять роль"],
  };
  return (
    <div className={styles.userCard}>
      <Avatar
        title={user.channel.title}
        seed={user.channel.id}
        src={user.channel.avatar_url}
        size={48}
      />
      <div className={styles.userInfo}>
        <Link to={`/@${user.channel.handle}`}>{user.channel.title}</Link>
        <span className={styles.muted}>@{user.channel.handle}</span>
        <span className={user.is_banned ? styles.banned : styles.badge}>
          {user.is_banned ? "Заблокирован" : ROLES[user.role]}
        </span>
      </div>
      <div className={styles.actions}>
        {user.can_ban &&
          (user.is_banned ? (
            <button type="button" className={styles.action} onClick={() => setPending("unban")}>
              Разблокировать
            </button>
          ) : (
            <button type="button" className={styles.danger} onClick={() => setPending("ban")}>
              Заблокировать
            </button>
          ))}
        {isAdmin && user.can_change_role && (
          <button
            type="button"
            className={styles.action}
            onClick={() => setPending(user.role === "moderator" ? "demote" : "promote")}
          >
            {user.role === "moderator" ? "Снять роль модератора" : "Назначить модератором"}
          </button>
        )}
      </div>
      {pending && (
        <ActionDialog
          title={labels[pending][0]}
          confirm={labels[pending][1]}
          action={(reason) => run(pending, reason)}
          onDone={() => {
            setPending(null);
            void qc.invalidateQueries({ queryKey: moderationKeys.all });
          }}
          onClose={() => setPending(null)}
        />
      )}
    </div>
  );
}

// --- audit log (admin) ---

const ACTIONS: Record<AuditAction, string> = {
  hide_video: "Скрыл видео",
  restore_video: "Восстановил видео",
  ban_user: "Заблокировал",
  unban_user: "Разблокировал",
  change_role: "Сменил роль",
  resolve_report: "Принял жалобу",
  reject_report: "Отклонил жалобы",
  delete_comment: "Удалил комментарий",
  view_video: "Открыл закрытое видео",
};

function Audit() {
  const audit = useInfiniteQuery({
    queryKey: moderationKeys.audit,
    queryFn: ({ pageParam }) => getAudit(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  if (audit.isPending) return <p className={styles.muted}>Загрузка…</p>;
  if (audit.isError) return <p className={styles.muted}>Не удалось загрузить журнал.</p>;
  const rows = audit.data.pages.flatMap((p) => p.items);
  if (!rows.length) return <p className={styles.muted}>Записей пока нет.</p>;
  return (
    <>
      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>Когда</th>
              <th>Кто</th>
              <th>Действие</th>
              <th>Объект</th>
              <th>Причина</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((e) => (
              <tr key={e.id}>
                <td className={styles.nowrap} title={formatDate(e.created_at)}>
                  {timeAgo(e.created_at)}
                </td>
                <td>{e.actor ? `@${e.actor.handle}` : "—"}</td>
                <td>{describe(e)}</td>
                <td>
                  <Target entry={e} />
                </td>
                <td>{e.reason || <span className={styles.muted}>—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {audit.hasNextPage && (
        <button
          type="button"
          className={`${styles.action} ${styles.more}`}
          disabled={audit.isFetchingNextPage}
          onClick={() => void audit.fetchNextPage()}
        >
          Показать ещё
        </button>
      )}
    </>
  );
}

function describe(e: AuditEntry): string {
  const base = ACTIONS[e.action];
  const { from, to } = e.details as { from?: keyof typeof ROLES; to?: keyof typeof ROLES };
  if (e.action === "change_role" && from && to) return `${base}: ${ROLES[from]} → ${ROLES[to]}`;
  return base;
}

function Target({ entry }: { entry: AuditEntry }) {
  if (entry.target_type === "video") {
    return <Link to={watchUrl(entry.target_id)}>видео</Link>;
  }
  if (entry.target_channel) {
    return <Link to={`/@${entry.target_channel.handle}`}>@{entry.target_channel.handle}</Link>;
  }
  return <span className={styles.muted}>{entry.target_type}</span>;
}
