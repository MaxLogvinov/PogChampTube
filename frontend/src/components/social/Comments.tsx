import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useLocation } from "react-router";

import { addComment, type Comment, deleteComment, getComments, getReplies } from "../../api/social";
import { useMe } from "../../hooks/useAuth";
import { formatCount, plural, timeAgo } from "../../lib/format";
import { Avatar } from "../ui/Avatar";
import styles from "./Social.module.css";

const key = (videoId: string) => ["comments", videoId] as const;

export function Comments({ videoId, count }: { videoId: string; count: number }) {
  const query = useInfiniteQuery({
    queryKey: key(videoId),
    queryFn: ({ pageParam }) => getComments(videoId, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const comments = query.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <section className={styles.comments} aria-label="Комментарии">
      <h2 className={styles.commentsHeader}>
        {formatCount(count)} {plural(count, "комментарий", "комментария", "комментариев")}
      </h2>
      <CommentForm videoId={videoId} />
      {query.isPending && <p className={styles.muted}>Загрузка комментариев…</p>}
      {query.isError && <p className={styles.muted}>Не удалось загрузить комментарии.</p>}
      {comments.map((c) => (
        <CommentItem key={c.id} videoId={videoId} comment={c} />
      ))}
      {query.hasNextPage && (
        <button
          type="button"
          className={styles.linkButton}
          disabled={query.isFetchingNextPage}
          onClick={() => void query.fetchNextPage()}
        >
          Показать ещё комментарии
        </button>
      )}
    </section>
  );
}

function CommentForm({
  videoId,
  parentId,
  onDone,
  autoFocus = false,
}: {
  videoId: string;
  parentId?: string;
  onDone?: () => void;
  autoFocus?: boolean;
}) {
  const { data: me } = useMe();
  const location = useLocation();
  const qc = useQueryClient();
  const [body, setBody] = useState("");
  const [focused, setFocused] = useState(autoFocus);
  const post = useMutation({
    mutationFn: () => addComment(videoId, body.trim(), parentId),
    onSuccess: () => {
      setBody("");
      setFocused(false);
      onDone?.();
      void qc.invalidateQueries({ queryKey: key(videoId) });
      void qc.invalidateQueries({ queryKey: ["video", videoId] });
      if (parentId) void qc.invalidateQueries({ queryKey: ["replies", parentId] });
    },
  });

  if (!me) {
    return parentId ? null : (
      <p className={styles.muted}>
        <Link
          className={styles.inlineLink}
          to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`}
        >
          Войдите
        </Link>
        , чтобы оставить комментарий.
      </p>
    );
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (body.trim()) post.mutate();
  };

  return (
    <form className={styles.form} onSubmit={submit}>
      <Avatar
        title={me.channel.title}
        seed={me.channel.id}
        src={me.channel.avatar_url}
        size={parentId ? 24 : 40}
      />
      <div className={styles.formBody}>
        <textarea
          className={styles.textarea}
          placeholder={parentId ? "Введите ответ" : "Введите комментарий"}
          aria-label={parentId ? "Ответ" : "Комментарий"}
          maxLength={2000}
          rows={1}
          value={body}
          autoFocus={autoFocus}
          onFocus={() => setFocused(true)}
          onChange={(e) => setBody(e.target.value)}
        />
        {post.isError && <p className={styles.muted}>Не удалось отправить комментарий.</p>}
        {(focused || body) && (
          <div className={styles.formActions}>
            <button
              type="button"
              className={styles.ghost}
              onClick={() => {
                setBody("");
                setFocused(false);
                onDone?.();
              }}
            >
              Отмена
            </button>
            <button
              type="submit"
              className={styles.primary}
              disabled={!body.trim() || post.isPending}
            >
              {parentId ? "Ответить" : "Оставить комментарий"}
            </button>
          </div>
        )}
      </div>
    </form>
  );
}

function CommentItem({
  videoId,
  comment,
  isReply = false,
}: {
  videoId: string;
  comment: Comment;
  isReply?: boolean;
}) {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const [replying, setReplying] = useState(false);
  const [showReplies, setShowReplies] = useState(false);
  const remove = useMutation({
    mutationFn: () => deleteComment(comment.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: key(videoId) });
      void qc.invalidateQueries({ queryKey: ["video", videoId] });
      if (comment.parent_id)
        void qc.invalidateQueries({ queryKey: ["replies", comment.parent_id] });
    },
  });
  const author = comment.author;

  return (
    <div className={styles.comment}>
      {author ? (
        <Link to={`/@${author.handle}`} aria-label={author.title}>
          <Avatar
            title={author.title}
            seed={author.id}
            src={author.avatar_url}
            size={isReply ? 24 : 40}
          />
        </Link>
      ) : (
        <Avatar title="?" seed="deleted" size={isReply ? 24 : 40} />
      )}
      <div className={styles.commentBody}>
        <div className={styles.commentHead}>
          {author && <span className={styles.commentAuthor}>@{author.handle}</span>}
          <span className={styles.muted}>{timeAgo(comment.created_at)}</span>
        </div>
        {/* Plain text: React escapes it, nothing is interpreted as HTML (SEC-02). */}
        <p className={`${styles.commentText} ${comment.deleted ? styles.deleted : ""}`}>
          {comment.body}
        </p>
        <div>
          {!isReply && me && !comment.deleted && (
            <button type="button" className={styles.linkButton} onClick={() => setReplying(true)}>
              Ответить
            </button>
          )}
          {comment.can_delete && (
            <button
              type="button"
              className={styles.linkButton}
              disabled={remove.isPending}
              onClick={() => remove.mutate()}
            >
              Удалить
            </button>
          )}
        </div>
        {replying && (
          <CommentForm
            videoId={videoId}
            parentId={comment.id}
            autoFocus
            onDone={() => {
              setReplying(false);
              setShowReplies(true);
            }}
          />
        )}
        {!isReply && comment.replies_count > 0 && (
          <button
            type="button"
            className={styles.linkButton}
            onClick={() => setShowReplies(!showReplies)}
          >
            {showReplies
              ? "Скрыть ответы"
              : `${comment.replies_count} ${plural(comment.replies_count, "ответ", "ответа", "ответов")}`}
          </button>
        )}
        {showReplies && <Replies videoId={videoId} parentId={comment.id} />}
      </div>
    </div>
  );
}

function Replies({ videoId, parentId }: { videoId: string; parentId: string }) {
  const query = useInfiniteQuery({
    queryKey: ["replies", parentId],
    queryFn: ({ pageParam }) => getReplies(parentId, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
  const replies = query.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <div className={styles.replies}>
      {replies.map((r) => (
        <CommentItem key={r.id} videoId={videoId} comment={r} isReply />
      ))}
      {query.hasNextPage && (
        <button
          type="button"
          className={styles.linkButton}
          onClick={() => void query.fetchNextPage()}
        >
          Другие ответы
        </button>
      )}
    </div>
  );
}
