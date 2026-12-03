import type { ChannelBrief, Me, UserRole } from "./auth";
import { api } from "./client";
import type { Page, VideoCard } from "./social";

export type ReportReason = "spam" | "violence" | "sexual" | "hate" | "copyright" | "other";

export const REPORT_REASONS: Record<ReportReason, string> = {
  spam: "Спам или мошенничество",
  violence: "Насилие или жестокость",
  sexual: "Контент сексуального характера",
  hate: "Дискриминация или травля",
  copyright: "Нарушение авторских прав",
  other: "Другое",
};

export interface QueueItem {
  video: VideoCard;
  moderation_state: "ok" | "hidden";
  open_reports: number;
  reasons: Partial<Record<ReportReason, number>>;
  latest_details: string[];
  last_reported_at: string;
}

export interface ModUser {
  channel: ChannelBrief;
  role: UserRole;
  is_banned: boolean;
  can_ban: boolean;
  can_change_role: boolean;
}

export type AuditAction =
  | "hide_video"
  | "restore_video"
  | "ban_user"
  | "unban_user"
  | "change_role"
  | "resolve_report"
  | "reject_report"
  | "delete_comment"
  | "view_video";

export interface AuditEntry {
  id: string;
  action: AuditAction;
  actor: ChannelBrief | null;
  target_type: "video" | "user" | "comment";
  target_id: string;
  /** The account, for actions on a user. */
  target_channel: ChannelBrief | null;
  reason: string;
  details: Record<string, unknown>;
  created_at: string;
}

export const isStaff = (me: Me | null | undefined) =>
  me?.role === "moderator" || me?.role === "admin";

export const moderationKeys = {
  all: ["moderation"] as const,
  queue: ["moderation", "queue"] as const,
  hidden: ["moderation", "hidden"] as const,
  user: (handle: string) => ["moderation", "user", handle] as const,
  audit: ["moderation", "audit"] as const,
};

export const reportVideo = (id: string, reason: ReportReason, details: string) =>
  api<void>(`/videos/${id}/reports`, "POST", { reason, details });

export const getQueue = () => api<QueueItem[]>("/moderation/queue");
export const getHidden = () => api<VideoCard[]>("/moderation/hidden");
export const hideVideo = (id: string, reason: string) =>
  api<void>(`/moderation/videos/${id}/hide`, "POST", { reason });
export const restoreVideo = (id: string, reason: string) =>
  api<void>(`/moderation/videos/${id}/restore`, "POST", { reason });
export const rejectReports = (id: string, reason: string) =>
  api<{ rejected_reports: number }>(`/moderation/videos/${id}/reject-reports`, "POST", { reason });

export const getModUser = (handle: string) =>
  api<ModUser>(`/moderation/users/${encodeURIComponent(handle)}`);
export const setBanned = (handle: string, banned: boolean, reason: string) =>
  api<ModUser>(
    `/moderation/users/${encodeURIComponent(handle)}/${banned ? "ban" : "unban"}`,
    "POST",
    { reason },
  );
export const setRole = (handle: string, role: "user" | "moderator", reason: string) =>
  api<ModUser>(`/admin/users/${encodeURIComponent(handle)}/role`, "PUT", { role, reason });

export const getAudit = (cursor: string | null) =>
  api<Page<AuditEntry>>(`/admin/audit${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`);
