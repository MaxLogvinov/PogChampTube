import type { ChannelBrief } from "./auth";
import { api } from "./client";

export type Visibility = "public" | "unlisted" | "private";
export type VideoStatus = "uploading" | "queued" | "processing" | "ready" | "failed";

export interface Video {
  /** Present on the watch page only. */
  dislikes_count?: number | null;
  channel_subscribers: number;
  viewer_reaction: "like" | "dislike" | null;
  viewer_subscribed: boolean;
  id: string;
  title: string;
  description: string;
  visibility: Visibility;
  status: VideoStatus;
  failure_reason: string | null;
  moderation_state: "ok" | "hidden" | null;
  duration_s: number | null;
  width: number | null;
  height: number | null;
  views_count: number;
  likes_count: number;
  comments_count: number;
  published_at: string | null;
  created_at: string;
  channel: ChannelBrief;
  hls_url: string | null;
  thumbnail_url: string | null;
  can_edit: boolean;
  is_short: boolean;
}

/** TanStack Query keys for videos, shared by every page that reads them. */
export const videoKeys = {
  one: (id: string) => ["video", id] as const,
  access: (id: string) => ["video", id, "access"] as const,
};

export interface UploadTicket {
  url: string;
  fields: Record<string, string>;
  max_bytes: number;
  expires_in_s: number;
}

export interface VideoInput {
  title: string;
  description?: string;
  visibility?: Visibility;
}

export const createVideo = (input: VideoInput) =>
  api<{ video: Video; upload: UploadTicket }>("/videos", "POST", input);
export const completeUpload = (id: string) => api<Video>(`/videos/${id}/complete`, "POST");
export const getVideo = (id: string) => api<Video>(`/videos/${id}`);
export const updateVideo = (id: string, input: Partial<VideoInput>) =>
  api<Video>(`/videos/${id}`, "PATCH", input);
export const deleteVideo = (id: string) => api<void>(`/videos/${id}`, "DELETE");
export const recordView = (id: string) => api<void>(`/videos/${id}/view`, "POST");

export interface AccessEntry {
  channel: ChannelBrief;
}
export const listAccess = (id: string) => api<AccessEntry[]>(`/videos/${id}/access`);
export const grantAccess = (id: string, handle: string) =>
  api<AccessEntry>(`/videos/${id}/access/${encodeURIComponent(handle)}`, "PUT");
export const revokeAccess = (id: string, handle: string) =>
  api<void>(`/videos/${id}/access/${encodeURIComponent(handle)}`, "DELETE");

export class UploadError extends Error {}

/**
 * Upload the file straight to object storage with the presigned POST (ADR-0007).
 * XMLHttpRequest instead of fetch: only XHR reports upload progress.
 */
export function uploadToStorage(
  ticket: UploadTicket,
  file: File,
  onProgress: (fraction: number) => void,
  signal?: AbortSignal,
  kind: "video" | "image" = "video",
): Promise<void> {
  return new Promise((resolve, reject) => {
    if (file.size > ticket.max_bytes) {
      reject(new UploadError("Файл слишком большой"));
      return;
    }
    const form = new FormData();
    for (const [k, v] of Object.entries(ticket.fields)) form.append(k, v);
    // The policy requires video/* (or image/*); the worker checks the real format.
    form.append(
      "Content-Type",
      file.type.startsWith(`${kind}/`) ? file.type : `${kind}/octet-stream`,
    );
    form.append("file", file); // must be the last field

    const xhr = new XMLHttpRequest();
    xhr.open("POST", ticket.url);
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () =>
      xhr.status >= 200 && xhr.status < 300
        ? resolve()
        : reject(new UploadError("Хранилище отклонило файл"));
    xhr.onerror = () => reject(new UploadError("Сбой сети во время загрузки"));
    xhr.onabort = () => reject(new UploadError("Загрузка отменена"));
    signal?.addEventListener("abort", () => xhr.abort());
    xhr.send(form);
  });
}
